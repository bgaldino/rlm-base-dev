---
name: apex-security-hardening
description: >-
  Harden Apex entry points with USER_MODE CRUD/FLS enforcement and self-sufficient
  permission sets. Use when reviewing SOQL or DML security, deriving least-privilege
  grants from code, or verifying deployed permission-set access.
metadata:
  area: builds
  title: "Apex Security Hardening"
  router: "Harden Apex CRUD/FLS (USER_MODE) + permission-set self-sufficiency"
  writes_org: "true"
  destructive: "true"
  min_door: "knowledge"
  full_doors: "workstation"
  org_needs: "none"
---

# Apex Security Hardening — USER_MODE / CRUD-FLS + Permission-Set Self-Sufficiency

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.
<!-- END GENERATED: needs -->

> Canonical workflow for making Apex (and the permission set that backs it)
> enforce the caller's CRUD/FLS, and for proving the feature's permission set
> grants **exactly** what the user-mode code needs — no more, no less. This is
> the single highest-value preparation for the Salesforce audit that `main`
> mirrors through.
>
> `apex-authoring` covers writing classes and tests in general; this skill is the
> canonical detailed procedure for access enforcement. For placement of new
> Apex, see `repo-integration/SKILL.md`.

## Quick Rules

1. **Every** SOQL reachable from an `@AuraEnabled`, `@InvocableMethod`, VF
   controller, or `webservice` entry uses `WITH USER_MODE`. **Every**
   record-mutating DML uses `as user` (or `Database.*(…, AccessLevel.USER_MODE)`).
2. Validate ids at entry: `Id oid = Id.valueOf(param);` (typed `Id`, not `String`);
   helper signatures take `Id`, not `String`.
3. The feature's permission set must be **self-sufficient**: it grants exactly the
   object CRUD + field FLS the user-mode code touches — least privilege, no over-grants.
4. Derive the grant set **from the code, not by guessing**: enumerate every
   user-mode object and every *permissionable* field selected/written, then grant
   precisely those.
5. After deploy, **read the perm set back from the org** and confirm file == org.
   Silent drops are real (see master-detail below).
6. System-mode SOQL is not a shortcut — an auditor flags any system-mode query in a
   user-facing controller. Convert it, or document a concrete reason it must stay system-mode.
7. Tests run as admin and do **not** exercise FLS — a green suite does not prove the
   perm set is sufficient. Confirm with `System.runAs` or a non-admin persona walk;
   `run_as_probe.py` runs a one-off `runAs` check against the org (below).

## DO NOT

- **DO NOT** run `run_as_probe.py` against production or an org whose Apex test history matters without
  the user's yes: it creates and deletes an Apex class in the org (`--preview` shows what it would send).
- **DO NOT** reference a feature-gated custom field/component in always-on metadata
  (base layouts, base flexipages, base profiles, the assembled `post_ux`). It deploys
  for flag-off builds and breaks when the field/component was never deployed. Put it in
  the feature's patch path (`templates/.../patches/<feature>/`). See
  `repo-integration/references/ux-assembly-retrieve.md`.
- **DO NOT** assume `describe.permissionable == true` means the field is FLS-settable in
  a permission set. Standard **compound-address components** (`BillingStreet`,
  `ShippingCountry`, …) report `permissionable=true` but **reject** perm-set
  `fieldPermissions` ("Invalid field permission field name") — object read covers them.
- **DO NOT** grant object permissions on **master-detail children** — their CRUD is
  controlled by the master and the platform **silently drops** the child object perms on
  deploy (deploy "succeeds" but the perms never persist). Grant the master instead
  (e.g. `Quote R/E` covers `QuoteLineItem`/`QuoteLineGroup` create/edit/delete; `OrderItem`
  follows `Order`, but on 264 a user also needs Read on `Product2` and `Pricebook2` before
  `OrderItem` is readable; its fields still need their own field grants).
- **DO NOT** trust `Schema.SObjectType.X.fields.getMap()` keys to preserve casing — they
  are **lowercase**. Compare with `apiName.toLowerCase()`.
- **DO NOT** leave a perm-set object/field grant that no user-mode code path needs — an
  audit's least-privilege lens flags over-grants too. (A field touched only in a
  *system-mode* query does not need FLS.)

## `without sharing` at API 68 needs an explicit system-mode read

At API 68 a plain query in a `without sharing` class returned none of a record that sharing hides from
the running user; the same query at API 66, or `WITH SYSTEM_MODE` (or `AccessLevel.SYSTEM_MODE` on
`Database.query`/`countQuery`) at API 68, returned it [Measured: 2026-11-24, 264, scratch org; BillingAccount,
default sharing Private]. So the class keyword alone no longer states the intent.

- Any `without sharing` class that exists to see records the user cannot must name the access level on every
  query: `WITH SYSTEM_MODE` on static SOQL, `AccessLevel.SYSTEM_MODE` on dynamic SOQL. Keep `USER_MODE` where the
  query is meant to enforce the caller (rule 1); do not convert those.
- Return only what the caller needs (a boolean, a count, ids for a delete), as the billing modal's existence check does.
- **Read [`without-sharing-api-68.md`](references/without-sharing-api-68.md)** for which of the repository's classes
  declare it and how each query is set, the command that finds them, and why the unit tests cannot pin this behavior.

## Admin and back-office raw diagnostics (owner decision, 2026-11-25)

Raw text is kept where the audience is admin or back-office: ExpressionSetManager errors (its banner shows
every failure's text) and `RLM_DFOTenantProvisioningCallout` failures (the DRO step's error: exception text, record
ids, and up to 255 characters of the tenant response body). This is acceptable **only while the permission set or
step stays admin or back-office** (never assigned to sales reps). Widen the audience and the raw text must become
a fixed sentence plus `System.debug` of the detail. UsageUploader is different: sales reps hold it, and a row
error is a fixed sentence except a validation rule's or `addError` text, which is passed through on purpose
because the org's own admins or developers wrote it for the person saving the record. `RLM_RebuildSearchIndex` already returns a fixed
sentence with the response body in the debug log (tested).

## User-facing error text: what may be echoed (owner decisions, 2026-11-25)

- **Echoing the user's own input is fine.** Sentences about, or repeating, what the user typed or chose
  ("Quote Id is required.", "Invalid quote Id: <the id they gave>") leak nothing; keep them.
- **Echoing admin-authored configuration is fine.** `RLM_UsageDataController` repeats App Builder config text
  (property values an admin typed); keep it.
- **Never echo** platform exception text, record data, or another user's data to a user who is not an admin.
  `RLM_AI_UpdateRecordFieldsService` shows the pattern for an invocable: its own sentences about the input are set
  on the output or thrown in a private `UserFacingException` and shown as written, any other exception becomes a
  fixed sentence, and a save error is shown only when its status is `FIELD_CUSTOM_VALIDATION_EXCEPTION`, with the
  detail in the debug log.
- **Add-line refusals stay a fixed sentence** (`RLM_AI_AddProductToQuoteService.refusalMessage`). The managed
  add-line action's `errorMessage` carries validation-rule text and platform text in one field with no marker to tell
  them apart, so a rule's wording cannot be passed through as provably user-authored.
- **Platform text from argument conversion** of an `Id`-typed (or other non-String) invocable input (a malformed id)
  is accepted: it is raised before the method body runs, so the method cannot catch or replace it. A `String` input
  parsed in the body is not covered; catch it there (the add-line service's `quoteId` and `productId` are Strings
  handled in the body).
- **No `outcomeUnknown` output** on the add-line action: the planner is told an add may not have happened through
  the Quoting Assistant's topic instructions (`RLM_Quoting_Assistant.agent`, Add_Product_To_Quote guidance) and
  `ADD_UNCERTAIN_MESSAGE`. Revisit only if live tests show the planner mishandling an
  uncertain add.

## Entry Conditions

| Situation | Use this skill? |
|-----------|-----------------|
| Hardening an existing Apex feature's CRUD/FLS for the audit | Yes |
| Adding a new `@AuraEnabled`/`@InvocableMethod` controller | Yes — bake USER_MODE + perm-set in from the start |
| Reviewing a PR that touches controllers/permission sets | Yes — pair with `audit-review/SKILL.md` |
| Placing new Apex / deciding force-app vs unpackaged | No — see `repo-integration/SKILL.md` |
| force-app profile rules (classAccesses-only) | See `AGENTS.md` "Profile/object rules" |

## The hardening pass (step by step)

**1. Convert the code.** Add `WITH USER_MODE` to every static `[SELECT …]` and to
dynamic query strings; change DML to `insert/update/delete as user`. Clause position:
`WITH USER_MODE` goes after the `WHERE` clause — or immediately after `FROM` when there
is no `WHERE` — and before any `GROUP BY`/`ORDER BY`/`LIMIT`
(e.g. `… FROM Account WHERE Id = :id WITH USER_MODE LIMIT 1`). Find what's still system-mode:

```python
import re
for f in ["path/to/Controller.cls"]:
    src = open(f).read()
    for m in re.finditer(r'\[\s*(SELECT\b.*?)\]', src, re.IGNORECASE|re.DOTALL):
        if not re.search(r'WITH\s+USER_MODE', m.group(1), re.I):
            ln = src[:m.start()].count('\n')+1
            fm = re.search(r'FROM\s+([A-Za-z_]+)', m.group(1), re.I)
            print(f"{f}:{ln} SYSTEM  FROM {fm.group(1) if fm else '?'}")
```

**2. Enumerate the user-mode surface.** For every user-mode query/DML, record the object
and the fields selected/written (own fields + relationship traversals like `Product2.Name`).

**3. Cross-check permissionability** — only *permissionable* fields need explicit FLS;
non-permissionable standard fields (Name, lookups, Quantity, address components) are
covered by object access:

```python
import json, subprocess
ORG = "<sf_alias>"  # SF CLI alias/username (not the CCI alias)
d = json.loads(subprocess.run(["sf","sobject","describe","-s","Quote","--target-org",ORG,"--json"],
                               capture_output=True, text=True, check=True).stdout)
perm = {fld['name'] for fld in d['result']['fields'] if fld.get('permissionable')}
```

**4. Build the perm set** — `objectPermissions` for each user-mode object (least CRUD it
needs) + `fieldPermissions` for each permissionable field. `editable=true` only where the
code writes the field; otherwise read-only.

**5. Resolve dependency chains** (deploy iteratively — the error tells you the next one):
`Read Quote depends on Read Opportunity`; `Delete <obj> depends on Edit <obj>`.

**6. Read back + verify self-sufficiency** — confirm the org persisted what the file
declares (catches silent master-detail/compound drops):

```bash
sf data query --target-org $ORG -q "SELECT SobjectType, PermissionsRead, PermissionsCreate, PermissionsEdit, PermissionsDelete FROM ObjectPermissions WHERE ParentId IN (SELECT Id FROM PermissionSet WHERE Name='<PermSet>')"
sf data query --target-org $ORG -q "SELECT Field, PermissionsRead, PermissionsEdit FROM FieldPermissions WHERE ParentId IN (SELECT Id FROM PermissionSet WHERE Name='<PermSet>')"
```

**7. Persona/runAs verification (the real proof).** Tests run as admin and bypass FLS.
Assign *only* the perm set (+ a minimal profile that carries the feature's Permission
Set License) to a user and walk the flows, or write a `System.runAs` test (for a one-off
check against org data, use the run-as probe below). Note: the
PSL/feature-license dimension is orthogonal to the perm set — a Minimum-Access user may
lack the license entirely, producing false negatives.

## Run-as probe: what one user can see or write (`run_as_probe.py`)

Anonymous Apex rejects `System.runAs`, so checking another user's access (sharing,
Restriction Rules, CRUD, FLS) against real org data needs a test class. The script
creates a throwaway `@isTest(SeeAllData=true)` class named `TmpRunAsProbe_<UTC timestamp>`
through the Tooling API, runs it with `sf apex run test --synchronous`, prints the result
as JSON and deletes the class (`--keep-class` leaves it). `<skill_dir>` is the absolute path of the folder
that holds this `SKILL.md`. `--preview` prints the class and the `sf` commands and calls nothing. The API version
is `--api-version`, else the clone's `sfdx-project.json`, else the org's own.

```bash
python3 "<skill_dir>/scripts/run_as_probe.py" --target-org <sf_alias> --username <user> \
    --query "SELECT Id FROM Contract"                       # rows visible to the user
python3 "<skill_dir>/scripts/run_as_probe.py" --target-org <sf_alias> --username <user> \
    --query "SELECT Id FROM Contract WHERE Status = 'Draft'" --dml update   # or --dml delete
python3 "<skill_dir>/scripts/run_as_probe.py" --target-org <sf_alias> --username <user> \
    --insert Contract --set AccountId=<id> --set Status=Draft --set StartDate=2026-12-01
```

- Output: `userModeRows` (the query through `Database.query(..., AccessLevel.USER_MODE)`
  inside `runAs`), `systemModeRows` (the same query in system mode, for comparison),
  `crud` (the object describe as the user), and `dml` / `insert` results with the first
  errors. A query the user cannot run is reported as `queryError`.
- **Test DML always rolls back** when the test ends: `--dml` and `--insert` change nothing
  in the org [Measured: 2026-11-30, 264 scratch org; a delete of two contracts succeeded
  in the probe and both were still there afterwards].
- The test ends on a deliberate failed assertion that carries the JSON, so the org's test
  history shows it as failed; that is expected. A probe that fails before reporting
  (unknown or inactive username, bad SOQL) prints its own error and exits 1.
- `--target-org` is an `sf` alias or username (never a CCI alias); no token is read or
  printed. Needs an org that accepts Apex classes through the Tooling API (scratch,
  sandbox, developer edition), not production.
- Measured on a fresh 264 scratch build with an active Contract Restriction Rule matching
  the test user's department: the test user saw 1 of 2 contracts it owned (`userModeRows`
  1, `systemModeRows` 2) and a System Administrator saw 2; before the rule existed the
  test user saw 2 [Measured: 2026-11-30, 264 scratch org]. Rule detail:
  `salesforce-contracts/references/sharing-and-access.md`.
- Offline test (in a clone): `python3 tests/skills/apex-security-hardening/test_run_as_probe.py` (generated Apex and the `sf` commands).

## The gotchas table (hard-won)

**Read [`gotchas.md`](references/gotchas.md) when** a permission-set deploy fails or drops a row (`Invalid field
permission field name`, `Permission Read X depends on permission(s): Read Y`, `Delete X depends on Edit X`, an
object permission missing from the read-back), when an audit reports no grant for `OrderAction`, `OrderItem`,
`OrderAction.Type` or `ProductSellingModel.SellingModelType` (grant `Order` and the reads that file names,
`ProductSellingModel` included, never an `OrderAction` or `OrderItem` object row), or when a
field-presence check or a "priced/ready" signal is wrong at run time.

## Sub-files

- [`gotchas.md`](references/gotchas.md): read when a deploy, an audit finding or a runtime check shows one of the symptoms above.
- [`without-sharing-api-68.md`](references/without-sharing-api-68.md): read before changing one of the repository's
  `without sharing` classes, or before writing a test for one.

## Examples

- `unpackaged/post_large_stx/permissionsets/RLM_LargeSalesTransaction.permissionset-meta.xml`
  — built by this exact pass: object CRUD for Order/Quote (R/E) + Opportunity (read
  dependency) + read-only refs (BillingTreatment, Product2, AsyncOperationTracker,
  RevenueTransactionErrorLog, Account, Contact); FLS only on
  permissionable user-mode fields; master-detail children (QuoteLineItem/QuoteLineGroup)
  omitted and covered by Quote; Account address components omitted (object read).
- `unpackaged/post_large_stx/classes/RLM_PreProcessOrderController.cls` /
  `RLM_SetUpQuoteInvocable.cls` — all entry-reachable SOQL in `WITH USER_MODE`, DML `as user`.

## Validation Checks

- Run the step-1 parser → **zero** system-mode static queries in the controllers.
- `sf project deploy start` the perm set → clean (dependencies resolved).
- Read-back query → org object/field perms == the perm-set file (no silent drops).
- `sf apex run test` → green (necessary, not sufficient — admin context).
- Persona walk, `System.runAs` or `run_as_probe.py` → the perm set is actually sufficient at runtime.

### Org read-back

- **Permission-set deploy** (`sf project deploy start` of a `.permissionset-meta.xml`). Wait for: none
  (synchronous). Run the two queries in step 6 with `--target-org <sf_alias_or_username>`
  (`ObjectPermissions` and `FieldPermissions` for `ParentId IN (SELECT Id FROM PermissionSet WHERE Name='<PermSet>')`).
  Compare with the file: one org row per `objectPermissions` and `fieldPermissions` entry, each
  `PermissionsRead`/`Create`/`Edit`/`Delete` equal to the file's flags (add `PermissionsViewAllRecords` and
  `PermissionsModifyAllRecords` to the `ObjectPermissions` query when the file sets `viewAllRecords` or `modifyAllRecords`), and no org row the file lacks.
  A missing row is a silent drop (a master-detail child's CRUD is parent-controlled; see [`gotchas.md`](references/gotchas.md)).
  A deploy that reports success is not the check.
- **Run-as probe** (`run_as_probe.py`). It creates a temporary Tooling API test class and rolls
  back its test DML. Wait for: the class delete, which the script does before it exits (not with
  `--keep-class`). Read back that nothing stayed:
  `sf data query --use-tooling-api -q "SELECT Name FROM ApexClass WHERE Name LIKE 'TmpRunAsProbe%'" --target-org <sf_alias_or_username>`
  returns no rows, and a `SELECT COUNT() FROM <object>` taken before and after a `--dml` or `--insert`
  run is equal. This does not prove the user's access; the probe's JSON output does.
