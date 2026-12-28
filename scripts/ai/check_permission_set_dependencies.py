#!/usr/bin/env python3
"""Fail a permission set that has no label, or that grants an object without what that object needs.

A permission set with no `<label>` (or an empty one) fails the deploy with "Required field is
missing: label"; RLM_CollectionsUI was written that way until a live deploy caught it.

Salesforce also rejects the deploy ("Permission Read Account depends on permission(s): Read
Contact") when a set grants read on an object but not on the objects it depends on. The repo has
patched that after a failed deploy in RLM_RenewalQuotes and RLM_BillingUI (Account without Contact)
and in RLM_MFG_RCA (Entitlement without Account). This lint moves the failure to the PR.

Account needs Contact because of the person accounts in the TSO orgs; an org without them accepts
the set. Every other pair in the tables below was read from the platform: Tooling API
`PermissionDependency`, object permission to object permission, for each object a permission set
here names [Measured: 2026-12-24, Release 264 scratch org]. Apart from Entitlement read without
Account read, those pairs were not each proven with a failing deploy.

The platform lists more pairs than it enforces. Left out are those that exist only through a
required lookup with several possible parents (BillingBatchScheduler to PaymentBatchRunCriteria,
UsageEntitlementAccount to Contract): permission sets here deploy without them. Leave out any
further pair of that kind. An object that no set granted on that date is not checked, so add its
pairs when a set first grants it.

BindingObjectRateCardEntry was added that way, from the same query and a check-only deploy of two
small test sets [Measured: 2026-12-25, Release 264 scratch org]. The platform lists RateCardEntry,
Account, Contract and BindingObjectCustomExt. Without RateCardEntry the deploy fails. The other
three are the possible parents of its target lookup, and the deploy asks for read on at least one
of them. The tables can't say "at least one", so all three are left out.

The platform lists no dependency on Account for Contact, Opportunity, Order or Quote, and it
enforces none: a set that grants read on one of them without Account deploys, and so does view all
beside plain read on Account (Quote with the Opportunity access its own pair needs). Don't add
those pairs. [Measured: 2026-12-27, check-only deploys of one probe set per case, two Release 264
scratch orgs, one of them with person accounts. That one refused Account without Contact; the
other accepted it]

Scope: every tracked or untracked-not-ignored `*.permissionset-meta.xml` (the gate selects on a
new, unstaged one), except the generated `unpackaged/post_ux/`.
`allowRead`, `allowEdit`, `viewAllRecords` and `modifyAllRecords` all count as read, on either side
of a pair; `viewAllRecords` and `modifyAllRecords` count as view all.

Usage: python scripts/ai/check_permission_set_dependencies.py [path ...]
With no paths it checks every permission set git lists. Stdlib only.
"""
import os
import subprocess
import sys
import xml.etree.ElementTree as ET

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NS = "{http://soap.sforce.com/2006/04/metadata}"
SKIP_PREFIXES = ("unpackaged/post_ux/",)
SUFFIX = ".permissionset-meta.xml"

VIEW_ALL_FLAGS = ("viewAllRecords", "modifyAllRecords")
READ_FLAGS = ("allowRead", "allowEdit") + VIEW_ALL_FLAGS

# What a grant on each object also needs, as `child: (parents)`. To add a pair, add its line here;
# the module docstring says where the pairs come from and which ones to leave out.
# Read on the child needs read on each parent, and view all on the child needs view all on each.
REQUIRES = {
    "AccountBillingAccount": ("Account", "BillingAccount"),
    "Asset": ("Account",),
    "AssetContractRelationship": ("Asset", "Contract"),
    "AssetRateCardEntry": ("Asset",),
    "AssetStatePeriod": ("Asset",),
    "AttrPicklistExcludedValue": ("AttributePicklistValue",),
    "AttributeAdjustmentCondition": ("AttributeBasedAdjRule", "AttributeDefinition"),
    "AttributeBasedAdjustment": ("AttributeBasedAdjRule", "PriceAdjustmentSchedule"),
    "AttributeCategoryAttribute": ("AttributeCategory", "AttributeDefinition"),
    "AttributePicklistValue": ("AttributePicklist",),
    "BillingArrangementLine": ("Account", "BillingAccount", "BillingArrangement"),
    "BillingMilestonePlan": ("BillingTreatment",),
    "BillingMilestonePlanItem": ("BillingMilestonePlan",),
    "BillingScheduleGroup": ("Account",),
    "BindingObjectRateCardEntry": ("RateCardEntry",),
    "BundleBasedAdjustment": ("PriceAdjustmentSchedule",),
    "CalcMatrixColumnRange": ("CalculationMatrixColumn",),
    "CalcProcStepRelationship": ("CalculationProcedureStep",),
    "CalculationMatrixColumn": ("CalculationMatrix",),
    "CalculationMatrixRow": ("CalculationMatrixVersion",),
    "CalculationMatrixVersion": ("CalculationMatrix",),
    "CalculationProcedureStep": ("CalculationProcedureVersion",),
    "CalculationProcedureVariable": ("CalculationProcedureVersion",),
    "CalculationProcedureVersion": ("CalculationProcedure",),
    "CollectionPlanItem": ("CollectionPlan",),
    "Contract": ("Account",),
    "ContractLineItem": ("ServiceContract",),
    "CreditMemo": ("Account",),
    "DebitMemo": ("Account",),
    "Entitlement": ("Account",),
    "ExpressionSetVersion": ("ExpressionSet",),
    "Invoice": ("Account",),
    "InvoiceBatchRun": ("BillingBatchScheduler",),
    "PaymentLineInvoice": ("Invoice", "Payment"),
    "PaymentLineInvoiceLine": ("Payment",),
    "PaymentScheduleItem": ("PaymentSchedule",),
    "PriceAdjustmentTier": ("PriceAdjustmentSchedule",),
    "PriceBookEntryDerivedPrice": ("ProductSellingModel",),
    "PriceBookRateCard": ("RateCard",),
    # The one Product2 pair here: the platform lists it for view all too, unlike the others.
    "Pricebook2": ("Product2",),
    "ProductAttributeDefinition": ("AttributeDefinition", "ProductClassificationAttr"),
    "ProductCategory": ("ProductCatalog",),
    "ProductCategoryDisqual": ("ProductCategory",),
    "ProductCategoryProduct": ("ProductCatalog", "ProductCategory"),
    "ProductCategoryQualification": ("ProductCategory",),
    "ProductClassificationAttr": ("AttributeDefinition", "ProductClassification"),
    "ProductComponentGrpOverride": ("ProductComponentGroup",),
    "ProductRampSegment": ("ProductSellingModel",),
    "ProductUsageGrant": ("ProductUsageResource", "UnitOfMeasureClass"),
    "ProductUsageResource": ("UsageResource",),
    "ProductUsageResourcePolicy": ("ProductUsageResource",),
    "Quote": ("Opportunity",),
    "RateAdjustmentByAttribute": ("RateCardEntry",),
    "RateAdjustmentByTier": ("RateCardEntry",),
    "RateCardEntry": ("RateCard", "UnitOfMeasure"),
    "TransactionUsageEntitlement": ("Account", "UnitOfMeasure", "UsageResource"),
    "UsageBillingPeriodItem": ("Account", "UnitOfMeasure", "UsageEntitlementBucket"),
    "UsageEntitlementAccount": ("Account",),
    "UsageEntitlementBucket": ("UnitOfMeasure", "UsageResource"),
    "UsageSummary": ("Account", "UnitOfMeasure", "UsageEntitlementBucket"),
}
# Read on the child needs read on each parent; view all on the child asks for no more than that.
REQUIRES_READ_ONLY = {
    # Not in PermissionDependency: a person account is stored as an Account plus a Contact.
    "Account": ("Contact",),
    "AttributeAdjustmentCondition": ("Product2",),
    "AttributeBasedAdjustment": ("Product2",),
    "BundleBasedAdjustment": ("Product2",),
    "PriceBookEntryDerivedPrice": ("Product2",),
    "PriceBookRateCard": ("Pricebook2",),
    "ProductAttributeDefinition": ("Product2",),
    "ProductCategoryProduct": ("Product2",),
    "ProductComponentGroup": ("Product2",),
    "ProductDisqualification": ("Product2",),
    "ProductQualification": ("Product2",),
    "ProductRampSegment": ("Product2",),
    "ProductUsageResource": ("Product2",),
}
LISTED = "The platform lists this dependency, and a deploy can fail without it"
# The reason to print for a pair that is not in the platform's list.
REASONS = {("Account", "Contact"): "The deploy fails in an org with person accounts, such as a TSO"}


def objects_with(root, flags):
    """The objects on which the set grants any of `flags`; a block that names no object is skipped."""
    return {perm.findtext(NS + "object") for perm in root.iter(NS + "objectPermissions")
            if perm.findtext(NS + "object")
            and any(perm.findtext(NS + flag) == "true" for flag in flags)}


def violations(path):
    """Messages for one permission set file; empty when it is fine."""
    root = ET.parse(path).getroot()
    problems = []
    if not (root.findtext(NS + "label") or "").strip():
        problems.append(f"{path}: has no <label>. The deploy fails with 'Required field is missing: "
                        "label'; add one, as the sibling RLM_* permission sets do.")
    for level, flags, fix, tables in (
            ("read", READ_FLAGS, "allowRead", (REQUIRES, REQUIRES_READ_ONLY)),
            ("view all", VIEW_ALL_FLAGS, "viewAllRecords", (REQUIRES,))):
        granted = objects_with(root, flags)
        for child in sorted(granted):
            for parent in (p for table in tables for p in table.get(child, ())):
                if parent not in granted:
                    problems.append(f"{path}: grants {child} {level} without {parent} {level}. "
                                    f"{REASONS.get((child, parent), LISTED)}; set {fix} true in an "
                                    f"objectPermissions block for {parent}.")
    return problems


def tracked_permission_sets():
    out = subprocess.check_output(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard",
                                   f"*{SUFFIX}"],
                                  cwd=REPO_ROOT, text=True)
    paths = (os.path.join(REPO_ROOT, p) for p in out.split("\0")
             if p and not p.startswith(SKIP_PREFIXES))
    # `--cached` still names a file deleted or renamed in the worktree before staging.
    return [p for p in paths if os.path.isfile(p)]


def main(argv):
    paths = argv or tracked_permission_sets()
    problems = [m for p in paths for m in violations(p)]
    for message in problems:
        print(message)
    print(f"checked {len(paths)} permission sets, {len(problems)} violation(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
