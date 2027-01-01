---
name: apex-authoring
description: >-
  Author and review Apex classes, tests and anonymous scripts in Revenue Cloud Foundations: sharing keywords,
  Id validation, bulk-safe SOQL and DML, partial-success DML, error handling and test patterns. Use when adding
  or editing a .cls file under force-app or unpackaged, or a scripts/apex/*.apex script; use
  apex-security-hardening for USER_MODE and permission sets, and troubleshooting to find out why a script failed.
metadata:
  area: builds
  title: "Apex Authoring"
  router: "Write or review Apex classes and tests (sharing, Id validation, bulk safety), or an anonymous `scripts/apex/` script (`apex-authoring/references/anonymous-scripts.md`)"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "workstation"
  org_needs: "none"
---

# Apex Authoring — Classes, Tests and Anonymous Scripts

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.
<!-- END GENERATED: needs -->

Parent skill for `.cursor/rules/apex-classes.mdc`, the Cursor-only reminder that injects on
`unpackaged/**/*.cls` and `force-app/**/*.cls`. The rule stays the short trigger surface; this skill is
the long form any agent can read. [Repo: .cursor/rules/apex-classes.mdc]

## Quick Rules

1. **Declare a sharing keyword on every class.** Entry points (LWC, Flow, invocable) use `with sharing`;
   a utility called from several contexts uses `inherited sharing`; `without sharing` needs a comment that
   says why (see `RLM_DFOTenantProvisioningCallout.cls` in `force-app/main/default/classes/`).
   [Repo: .cursor/rules/apex-classes.mdc]
2. **Validate a client-supplied `String` Id with `Id.valueOf` in a try/catch** before it is bound to SOQL or
   assigned to `Id` in DML. Binding a non-Id string throws `QueryException`.
3. **Scope client-supplied Id lists to the parent** (`WHERE Id IN :ids AND QuoteId = :qId`) before delete or
   update, so a caller cannot act on another record's children.
4. **Keep SOQL and DML out of loops.** Query once with `IN :set`, mutate with list DML, use `GROUP BY`
   aggregates for counts and sums, and a frontier-based walk for hierarchies.
5. **Don't rely on a semi-join on a polymorphic lookup** (`BindingObjectId`, `RelatedObjectId`, `WhatId`): it can
   fail to resolve, and then it matches nothing and reports success. Not every such lookup does
   ([measured](../troubleshooting/references/usage-and-billing-errors.md#a-soql-semi-join-silently-matches-nothing)).
   Materialise the Ids and bind the set, or test the semi-join on a record you know.
6. **Read partial-success results.** `Database.update(rows, false)` and `Database.delete(rows, false)` return
   per-row results; surface failures at a level the default log shows (not `LoggingLevel.FINE`).
7. **Return a structured error or throw `AuraHandledException`** for `@AuraEnabled` methods; do not swallow
   with an empty `catch`. Controllers in `unpackaged/post_billing_ui/classes/` pin this in their tests.
8. **Ship tests with every new `@InvocableMethod`, `@AuraEnabled` or public static method:** null/empty
   input, the happy path, the modify path and the error path ([the cases by kind](#test-cases-by-kind-of-method)).
   Prefer `Assert.*` in new tests.

## DO NOT

- **DO NOT** leave a class without a sharing keyword, or write `without sharing` without a reason.
- **DO NOT** bind a raw `String` to an Id field or do DML with `Id = someString`.
- **DO NOT** write `catch (Exception e) { }` or return a success-shaped value from a failed path.
- **DO NOT** commit `System.debug` or `TEMP DEBUG` blocks.
- **DO NOT** hardcode org-specific record Ids (Pricebook2, PricebookEntry); query by a stable key.
- **DO NOT** query `QuoteLineGroup` or `QuoteLineItem` without `QuoteId` when a quote Id is in hand.
- **DO NOT** insert a `Quote` in a test without `Account`, `Opportunity` (`OpportunityId`) and
  `Status = 'Draft'`.
- **DO NOT** treat a green test run as proof of access: tests run as admin. FLS and permission-set
  sufficiency belong to `apex-security-hardening`.

## Entry Conditions

| Task | Use |
|------|-----|
| Add or change a `.cls` under `force-app/` or `unpackaged/` | This skill |
| Add `WITH USER_MODE` / `as user`, derive permission-set grants | `apex-security-hardening` |
| Decide whether a class goes in `force-app/` or an `unpackaged/post_*` bundle | `repo-integration` |
| Write or change an anonymous `scripts/apex/*.apex` script | [`anonymous-scripts.md`](references/anonymous-scripts.md) |
| Find out why an anonymous script or its build step failed | `troubleshooting` |
| Call Apex from a Python CCI task | `cci-orchestration/references/custom-task-authoring.md` |
| Write the LWC that calls the controller | `lwc-authoring` |

## Conventions seen in this repo

[Repo: force-app/main/default/classes, unpackaged/*/classes] A snapshot that will age; re-run the commands
under Validation Checks to refresh it.

- Most classes declare a sharing keyword. About nine do not, with no comment explaining why: wire models
  (`RLM_PlaceQuoteModel`, `RLM_PlaceOrderModel`), tax adapters, test-data helpers and a few others. Add a
  keyword when you touch one; don't copy the omission.
- Controllers read with `WITH USER_MODE` (for example `RLM_RefundController`) and wrap failures for the UI.
- `@TestVisible private static` seams stand in for platform calls tests cannot make
  (`RLM_RefundController.mockRefundResponse`).
- Most classes have a sibling `*Test.cls`; non-admin behaviour is covered with `System.runAs`.
- `@AuraEnabled(cacheable=true)` is for read-only wire methods only (`RLM_CollectionsDashboardController`).

## Patterns

### Id validation

```apex
Id qId;
try {
    qId = Id.valueOf(quoteIdStr);
} catch (Exception e) {
    return buildErrorResponse('Invalid quote Id');
}
List<QuoteLineGroup> groups = [SELECT Id FROM QuoteLineGroup WHERE QuoteId = :qId];
```

### Polymorphic lookup

```apex
Set<Id> assetIds = new Map<Id, Asset>([SELECT Id FROM Asset WHERE AccountId = :acctId]).keySet();
List<UsageResourcePolicy> rows = [SELECT Id FROM UsageResourcePolicy WHERE BindingObjectId IN :assetIds];
```

### Hierarchy walk and aggregates

Walk with a frontier set (`WHERE ParentQuoteLineGroupId IN :frontier`, then `frontier = next`); never
re-query the whole accumulated set each pass. Count per group with
`SELECT QuoteLineGroupId g, COUNT(Id) n ... GROUP BY QuoteLineGroupId`, not by fetching every row.

### Test cases by kind of method

| Method | Cases |
|---|---|
| `@InvocableMethod` | Null or empty input gives a failed output; the create path; the modify path; the error path |
| `@AuraEnabled` | An invalid Id; valid input; boundary conditions |
| A hierarchy walk | An empty set; one node; a parent with a child; a chain of several levels |

### Minimum Quote test fixture

```apex
Account acct = new Account(Name = 'Test Account');
insert acct;
Opportunity opp = new Opportunity(Name = 'Test Opp', AccountId = acct.Id,
    StageName = 'Prospecting', CloseDate = Date.today().addDays(30));
insert opp;
Quote q = new Quote(Name = 'Test Quote', Pricebook2Id = pbId, OpportunityId = opp.Id, Status = 'Draft');
insert q;
```

## Examples

- "Add an `@AuraEnabled` method that renames quote groups": validate `quoteId` with `Id.valueOf`, query the
  requested groups with `AND QuoteId = :qId`, update with one list DML, return or throw on error, and add
  invalid-Id, valid and wrong-quote tests. Then read `apex-security-hardening` for `WITH USER_MODE`.
- "Delete usage policies for an account's assets": materialise the Asset Id set; do not semi-join.
- "Bulk update with `Database.update(rows, false)`": loop the `SaveResult` list and report each failure.

## Validation Checks

```bash
# each hit is a known omission (see "Conventions seen in this repo"; add a keyword if you touch it)
# or a new class that needs one
rg --files-without-match "(with|without|inherited) sharing" -g '*.cls' -g '!*Test.cls' force-app unpackaged
rg -n "System\.debug|TEMP DEBUG" -g '*.cls' -g '!*Test.cls' force-app unpackaged   # review list, not zero-hit
rg -n "catch \(Exception \w+\) *\{ *\}" -g '*.cls' force-app unpackaged
python scripts/ai/analyze_agent_tooling.py check
```

The first command lists classes with no sharing keyword; the known kinds are listed under "Conventions seen in
this repo", so read each hit rather than counting it. Apex tests run in an org (`sf apex run test --target-org
<sf_alias>`); do not claim coverage from a read of the code.

### Org read-back

- **An anonymous script you ran** (`sf apex run --file <script> --target-org <sf_alias_or_username>`, or its CCI
  task). A successful run says nothing about rows that partial-success DML refused, so query what the script set.
  - Wait for: none, only when the script does DML and starts nothing. When it starts asynchronous work (a queued job, a
    batch chain, a flow that its DML triggers), wait as the skill that owns that work says. A consume script that starts
    rating, for example, returns before any result exists: use the terminal and failed-job checks in
    [`usage-consumption` → Org read-back](../usage-consumption/SKILL.md#org-read-back).
  - Activation: query every object the script activates. After `activateRatingRecords.apex` that is four: run
    `sf data query -q "SELECT Status, COUNT(Id) FROM UnitOfMeasureClass GROUP BY Status" --target-org <sf_alias_or_username>`
    and the same query on `UsageResource`, `ProductUsageResource` and `ProductUsageGrant`. Expect only `Active` rows in
    the first two, and in the last two no `Draft` row, or a known reason for each.
  - Deletion: query the set the script selects, with its own filter and exclusions, not the whole object, and expect no
    row. A run that stopped on its row budget is not complete. The Reset item of
    [the same read-back](../usage-consumption/SKILL.md#org-read-back) is a worked, scoped comparison.
  - When the script sets known values on records you can name, use `scripts/verify_org_state.py` (`AGENTS.md` →
    **Writes to an Org**).

## Sub-files

- [`anonymous-scripts.md`](references/anonymous-scripts.md): read before you write or change a script under
  `scripts/apex/`. Activation and deletion order, errors that scripts here run into, file names.

## Related

`apex-security-hardening`, `repo-integration`, `lwc-authoring`, `troubleshooting`, `cci-orchestration`.
