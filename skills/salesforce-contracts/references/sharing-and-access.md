# Contract Sharing, Restriction Rules and Access

Read this when someone asks to give contract managers different rights from account
team members, to hide some contracts from some users, or to make a contract read-only
while its account stays editable. Parent: [salesforce-contracts](../SKILL.md).

## How Contract sharing behaves on 264

- **Default access follows Account.** `Contract` reads ReadWrite internal and Private external when
  Account does. A Contract-only org-wide-default deploy (`sharingModel` Private, then Read, with Account
  untouched) returned Succeeded and changed nothing; deploying Account `sharingModel` Read moved Contract to
  Read with it, and restoring Account moved it back [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build].
- **Contract-only sharing rules are refused.** A criteria rule and an owner rule on Contract each failed to
  deploy with "Not available for deploy for this organization." [Measured: same]. The metadata type list
  shows `sharingModel` and `SharingRules` for Contract, but that is schema, not capability: do not treat either
  as proof Contract can be shared on its own.
- **Controls that do work:**
    1. **A permission set with Contract Read-only.** A user with Account Read and Edit and Contract Read-only:
       Account updates succeeded, Contract updates were refused ("DML operation UPDATE not allowed on Contract"),
       Contract was not updateable; a control user with Contract Edit did both. It applies to all contracts, not
       per record. Measured through Apex run as the user with user-mode DML, not the UI [Measured: same].
    2. **A Restriction Rule on Contract** (below).

## Restriction Rules on Contract

A Restriction Rule is an allow-list: a user the rule's user criteria match sees only the records its record
criteria match, while the account stays visible. A user the rule does not match is unaffected.
[Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]

| Part | What was accepted or refused |
|---|---|
| User criteria | A `$User` field expression, for example `$User.Department = '<value>'`. `Username = ...` was refused |
| Record criteria | A plain text field on Contract (for example `ContractType`) was accepted. A picklist field compared with `=` (`Status`) was refused, with or without `TEXT()`; `ISPICKVAL(Status,'Draft')` was accepted and enforced when active (see below). A compound field (`BillingCity`) was refused |
| Active cap | Enterprise: 2 active rules per object. A third active Contract rule failed with `LIMIT_EXCEEDED` ("Maximum limit for active ABAC rules reached") [Open: reported by an earlier run whose activation method was not recorded; the Tooling API PATCH to `active` true fails (below), so repeat it by creating three rules and activating each in the UI, or by deploying each through the Metadata API with `active` true (below). Whether a POST with `active` true is also refused was not tested] |

Working rule, created through the Tooling API (`POST /services/data/v68.0/tooling/sobjects/RestrictionRule`) and read back unchanged:

```json
{"FullName": "Contract_East_Only",
 "Metadata": {"active": false, "enforcementType": "Restrict", "masterLabel": "Contract East Only",
              "targetEntity": "Contract", "recordFilter": "ContractType = 'East'",
              "userCriteria": "$User.Department = 'Contracts-East'", "version": 1,
              "description": "Contracts-East users see only East contracts"}}
```

This JSON (`active` false, record filter on the text field `ContractType`) is a create-inactive starting point; activate it in the UI, not by a Tooling API PATCH (below). A rule can also be deployed already active through the Metadata API (below); switching an existing inactive rule that way was not tried. Refusals reproduced on this build: a picklist filter (`Status = 'Draft'`) failed with
"Field Status is a picklist field. Picklist fields are only supported in certain functions." and `Username = '...'` as user criteria
failed with "You can't create restriction rules with this user criterion" [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build].
A matching user saw the one contract of two whose type matched; a user outside the department saw both
[Open: how this rule was activated for that run was not recorded; enforcement with a UI-activated rule is measured below].
[Help: `ind.sf_contracts_known_limitation_for_salesforce_contracts` says picklist values can be selected in Restriction and
Scoping Rule record criteria, a single value only.] Resolved: `Status = 'Draft'` is refused, but `ISPICKVAL(Status,'Draft')`,
the picklist function the error text points to, is accepted [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build, created
inactive] and enforced when active.

A second rule, a different one from the `ContractType` rule above, had `recordFilter` `ISPICKVAL(Status,'Draft')` and user
criteria `$User.Department = 'Contracts-East'`. It was activated in the UI and tried as two users on two contracts, one Draft and
one Activated [Measured: 2026-11-27, 264, QuantumBit scratch build]. A Sales Representative with that department saw only the
Draft contract in All Contracts; a System Administrator with no department saw both. The PATCH that sets `active` to true on the
Tooling API returned `UNKNOWN_EXCEPTION` with an error id and left the rule inactive; activating from the UI worked. A new rule can instead be deployed already active (next paragraph). Find it under Setup, Object Manager, Contract, Restriction Rules (it is not a top-level Setup page).
[Open: the active-rule cap on Performance and Unlimited editions (not testable on an Enterprise org); behavior with
two rules matching one user.]

A Metadata API deploy can also create a rule already active: a `RestrictionRule` (`restrictionRules/<Name>.rule`) deployed with
`<active>true</active>`, record filter `CustomerSignedTitle = '<value>'` (a plain text field) and user criteria on
`$User.Department` succeeded, read back `IsActive` true from the Tooling API, and was enforced: a Standard User in that
department saw 1 of the 2 contracts it owned, a System Administrator saw both, and before the rule existed the same user saw
both [Measured: 2026-11-30, 264 scratch org, fresh default build; counts from `scripts/run_as_probe.py`]. Deleting the active
rule through the Tooling API also worked. On that build `ContractType` had no field access for the System Administrator (an
insert setting it was refused with `INVALID_FIELD_FOR_INSERT_UPDATE`), so loading contracts for the `ContractType` rule above
needs that field's access first; a plain text field such as `CustomerSignedTitle` needed nothing extra.

To check what one user sees or can edit (a rule, a permission set, sharing) without logging in as them, run
`scripts/run_as_probe.py` as that user; see `apex-security-hardening` → **Run-as probe**.

### Asset as a restriction-rule target

Creating a restriction rule on Asset is refused ("You can't create restriction rules with this target entity");
a rule on Contract deployed (inactive). Asset sharing in the org was ReadWrite. [Measured: 2026-12-15 to 2026-12-16, 264.15.3, ent-r1 harness build]
Restriction rules support custom objects, external objects, Contract, Event, Quote, Task, TimeSheet and TimeSheetEntry
[Dev guide: Metadata API `RestrictionRule`, live page read 2026-12-13, not in the snapshot].
So a restriction rule can't narrow who sees assets. Asset has its own org-wide default, so a Private default with
sharing rules may do it, though managers above the owner in the role hierarchy would still see the asset [inferred] [Open: set the Asset default to Private, add a sharing rule, and check what the
Managed Assets viewer and an amendment show a user without access].

## When none of these fits

- Confidential contract data that must be private per user: either enforce a Restriction Rule on Contract (above), or keep
  the data on a separate custom object with its own Private default, related to Account. A record type is not a control:
  it has no sharing default of its own, so those contracts would still follow Account access [Measured: 2026-11-26, 264
  (USA796), ent-sb0 harness build, Contract access follows Account]. The custom-object cost is losing standard Contract features
  and the order and asset linkage [Open: design guidance, not built].
- Blocking edits by profile or status with a validation rule or trigger is not a sharing control: reads stay open [inferred: a validation rule runs on write only].
- Independent Contract default and rules are a platform sharing change, not a repo setting [Open: no platform setting was found in the Help snapshot].
