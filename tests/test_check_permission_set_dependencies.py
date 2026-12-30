"""Offline fixtures for scripts/ai/check_permission_set_dependencies.py.

Stdlib only. Run with: python tests/test_check_permission_set_dependencies.py
"""
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "ai"))
import check_permission_set_dependencies as cpd  # noqa: E402

# Run as if outside any git hook. A hook exports GIT_DIR and friends, which would aim every fixture
# and every script under test at this repository instead of a throwaway one. This suite's fixture
# did exactly that when GIT_DIR was inherited: it wrote `user.*` and `core.bare=true` into the real
# .git/config and committed onto the session branch.
# GIT_CONFIG* would inject config into every fixture, past GIT_CONFIG_GLOBAL/SYSTEM; the ceiling
# and discovery variables only narrow where git looks, so they stay.
for _var in [v for v in os.environ
             if v in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
                      "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_PREFIX",
                      "GIT_NAMESPACE", "GIT_CONFIG", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT")
             or v.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))]:
    os.environ.pop(_var)


def perm(obj, **flags):
    body = "".join(f"<{k}>{str(v).lower()}</{k}>" for k, v in flags.items())
    return f"<objectPermissions>{body}<object>{obj}</object></objectPermissions>"


def check(*blocks, no_label=False):
    xml = ('<?xml version="1.0" encoding="UTF-8"?>'
           '<PermissionSet xmlns="http://soap.sforce.com/2006/04/metadata">'
           + "".join(blocks) + ("" if no_label else "<label>Fixture</label>") + "</PermissionSet>")
    with tempfile.NamedTemporaryFile("w", suffix=cpd.SUFFIX, delete=False) as fh:
        fh.write(xml)
    try:
        return cpd.violations(fh.name)
    finally:
        os.unlink(fh.name)


class PermissionSetDependencies(unittest.TestCase):
    def test_account_read_without_contact_fails(self):
        found = check(perm("Account", allowRead=True))
        self.assertEqual(len(found), 1)
        self.assertIn("person accounts", found[0])

    def test_account_read_with_contact_read_passes(self):
        self.assertEqual(check(perm("Account", allowRead=True), perm("Contact", allowRead=True)), [])

    def test_contact_present_but_not_readable_fails(self):
        self.assertEqual(len(check(perm("Account", allowRead=True),
                                   perm("Contact", allowRead=False))), 1)

    def test_account_edit_implies_read(self):
        self.assertEqual(len(check(perm("Account", allowRead=False, allowEdit=True))), 1)

    def test_contact_view_all_satisfies(self):
        self.assertEqual(check(perm("Account", allowRead=True),
                               perm("Contact", allowRead=False, viewAllRecords=True)), [])

    def test_missing_label_fails(self):
        self.assertEqual(len(check(perm("Opportunity", allowRead=True), no_label=True)), 1)

    def test_blank_label_fails(self):
        self.assertEqual(len(check("<label> </label>", no_label=True)), 1)

    def test_no_account_passes(self):
        self.assertEqual(check(perm("Opportunity", allowRead=True)), [])

    def test_the_pairs_the_platform_accepts_without_account_pass(self):
        # Each was deployed check-only on 264, with and without person accounts.
        read, view_all = {"allowRead": True}, {"allowRead": True, "viewAllRecords": True}
        for obj, also in (("Contact", ()), ("Opportunity", ()), ("Order", ()), ("Quote", ("Opportunity",))):
            with self.subTest(obj=obj):
                self.assertEqual(check(*(perm(o, **read) for o in (obj, *also))), [])
                parents = [perm(o, **read) for o in ("Account", "Contact") if o != obj]
                self.assertEqual(check(*(perm(o, **view_all) for o in (obj, *also)), *parents), [])

    def test_entitlement_read_needs_account_read(self):
        found = check(perm("Entitlement", allowRead=True))
        self.assertEqual(len(found), 1)
        self.assertIn("grants Entitlement read without Account read", found[0])
        self.assertEqual(check(perm("Entitlement", allowRead=True), perm("Account", allowRead=True),
                               perm("Contact", allowRead=True)), [])

    def test_entitlement_view_all_needs_account_view_all(self):
        contact = perm("Contact", allowRead=True)
        entitlement = perm("Entitlement", allowRead=True, viewAllRecords=True)
        found = check(entitlement, perm("Account", allowRead=True), contact)
        self.assertEqual(len(found), 1)
        self.assertIn("grants Entitlement view all without Account view all", found[0])
        self.assertEqual(check(entitlement, contact,
                               perm("Account", allowRead=True, viewAllRecords=True)), [])

    def test_contract_line_item_read_needs_service_contract_read(self):
        found = check(perm("ContractLineItem", allowRead=True))
        self.assertEqual(len(found), 1)
        self.assertIn("grants ContractLineItem read without ServiceContract read", found[0])
        self.assertEqual(check(perm("ContractLineItem", allowRead=True),
                               perm("ServiceContract", allowRead=True)), [])

    def test_contract_line_item_view_all_needs_service_contract_view_all(self):
        line = perm("ContractLineItem", allowRead=True, viewAllRecords=True)
        found = check(line, perm("ServiceContract", allowRead=True))
        self.assertEqual(len(found), 1)
        self.assertIn("grants ContractLineItem view all without ServiceContract view all", found[0])
        self.assertEqual(check(line, perm("ServiceContract", allowRead=True, viewAllRecords=True)), [])

    def test_modify_all_counts_as_view_all(self):
        line = perm("ContractLineItem", allowRead=True, modifyAllRecords=True)
        self.assertEqual(len(check(line, perm("ServiceContract", allowRead=True))), 1)
        self.assertEqual(check(line, perm("ServiceContract", allowRead=True, modifyAllRecords=True)), [])

    def test_invoice_needs_account_at_both_levels(self):
        found = check(perm("Invoice", allowRead=True, viewAllRecords=True))
        self.assertEqual(len(found), 2)
        self.assertIn("grants Invoice read without Account read", found[0])
        self.assertIn("grants Invoice view all without Account view all", found[1])

    def test_product_component_group_read_needs_product_read(self):
        found = check(perm("ProductComponentGroup", allowRead=True))
        self.assertEqual(len(found), 1)
        self.assertIn("grants ProductComponentGroup read without Product2 read", found[0])

    def test_pricebook_view_all_needs_product_view_all(self):
        found = check(perm("Pricebook2", allowRead=True, viewAllRecords=True),
                      perm("Product2", allowRead=True))
        self.assertEqual(len(found), 1)
        self.assertIn("grants Pricebook2 view all without Product2 view all", found[0])

    def test_block_without_an_object_is_skipped(self):
        nameless = "<objectPermissions><allowRead>true</allowRead></objectPermissions>"
        self.assertEqual(check(nameless, perm("Opportunity", allowRead=True)), [])

    def test_number_of_pairs(self):
        """The test below reads the tables, so a deleted or moved row would pass it. Update with them."""
        self.assertEqual(sum(map(len, cpd.REQUIRES.values())), 80)
        self.assertEqual(sum(map(len, cpd.REQUIRES_READ_ONLY.values())), 13)

    def test_every_pair_in_the_tables(self):
        """Each pair fails with its one parent short of the level, and passes with it granted."""
        read, view_all = {"allowRead": True}, {"allowRead": True, "viewAllRecords": True}
        cases = [(c, p, "read", read, {}) for t in (cpd.REQUIRES, cpd.REQUIRES_READ_ONLY)
                 for c, parents in t.items() for p in parents]
        cases += [(c, p, "view all", view_all, read) for c, parents in cpd.REQUIRES.items()
                  for p in parents]
        for child, parent, level, enough, short in cases:
            with self.subTest(child=child, parent=parent, level=level):
                message = f"grants {child} {level} without {parent} {level}."
                failing = check(perm(child, **enough), perm(parent, **short))
                passing = check(perm(child, **enough), perm(parent, **enough))
                self.assertEqual(sum(message in m for m in failing), 1)
                self.assertEqual(sum(message in m for m in passing), 0)

    def test_read_only_pair_does_not_ask_for_view_all(self):
        self.assertEqual(check(perm("ProductComponentGroup", allowRead=True, viewAllRecords=True),
                               perm("Product2", allowRead=True)), [])

    def test_parent_reached_only_through_a_multi_parent_lookup_is_not_required(self):
        self.assertEqual(check(perm("BillingBatchScheduler", allowRead=True, viewAllRecords=True)), [])
        found = check(perm("UsageEntitlementAccount", allowRead=True))
        self.assertEqual([m for m in found if "Contract" in m], [])
        # The platform wants one of Account, Contract and BindingObjectCustomExt; the tables can't say that.
        self.assertEqual(cpd.REQUIRES["BindingObjectRateCardEntry"], ("RateCardEntry",))
        self.assertEqual(len(check(perm("BindingObjectRateCardEntry", allowRead=True))), 1)

    def test_deleted_and_untracked_files_are_handled(self):
        ps = "p.permissionset-meta.xml"
        with tempfile.TemporaryDirectory() as d:
            for cmd in (["init", "-q"], ["config", "user.email", "t@example.com"],
                        ["config", "user.name", "t"], ["config", "commit.gpgsign", "false"]):
                subprocess.run(["git", *cmd], cwd=d, check=True)
            for name in ("gone", "kept"):
                with open(os.path.join(d, name + "." + ps), "w") as fh:
                    fh.write('<PermissionSet xmlns="http://soap.sforce.com/2006/04/metadata">'
                             "<label>Fixture</label></PermissionSet>")
            subprocess.run(["git", "add", "."], cwd=d, check=True)
            subprocess.run(["git", "-c", "maintenance.auto=false", "-c", "gc.auto=0",
                            "commit", "-qm", "x"], cwd=d, check=True)
            os.remove(os.path.join(d, "gone." + ps))
            with open(os.path.join(d, "new." + ps), "w") as fh:
                fh.write('<PermissionSet xmlns="http://soap.sforce.com/2006/04/metadata">'
                             "<label>Fixture</label></PermissionSet>")
            saved, cpd.REPO_ROOT = cpd.REPO_ROOT, d
            try:
                names = sorted(os.path.basename(p) for p in cpd.tracked_permission_sets())
                self.assertEqual(cpd.main([]), 0)
            finally:
                cpd.REPO_ROOT = saved
        self.assertEqual(names, ["kept." + ps, "new." + ps])

    def test_repo_is_clean(self):
        self.assertEqual(cpd.main([]), 0)


if __name__ == "__main__":
    unittest.main()
