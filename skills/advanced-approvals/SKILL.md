---
name: advanced-approvals
description: >-
  Model, build, run and verify Revenue Cloud Advanced Approvals: approval
  workflows on Flow Orchestration, serial and parallel chains, an approval matrix
  with cumulative levels, conditions on quote and line values, submission,
  review, recall, rejection and resubmission, Smart Approvals, notifications, and
  the repo's shipped quote approval (RLM_Quote_Smart_Approval, the approval-flags
  pricing overlay, qb-approvals). Use when adding an approval dimension, mapping
  a customer's sign-off matrix, debugging a submission, or testing approvals
  headlessly. Pricing-side level calculation: pricing-procedures and
  expression-sets.
metadata:
  area: transactions
  title: "Advanced Approvals"
  router: "Model, build, run or verify **Advanced Approvals**: sign-off matrices, cumulative levels, chains, submit/review/recall, the shipped quote approval"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "build"
---

# Advanced Approvals — Modeling, Building and Verifying Approvals

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

Use this skill to turn a sign-off policy ("over 15% needs a Director; below 50% margin
needs a Director; over $8M needs the VP") into Revenue Cloud Advanced Approvals. It also
covers running and checking a submission, and extending the approval workflow this repo
already ships. Claims are tagged: `[Help: <article>]` and `[Dev guide: <article>]` from
`docs/salesforce/264/`, `[Repo: <path>]`, and `[Measured: <date>, 264]` for a live run on a
scratch org built by this repo.

## Quick Rules

1. **Advanced Approvals runs on Flow Orchestration**, so Flow Orchestration's limits apply
   [Help: `ind.approvals_advanced_approvals`]. An approval workflow is an orchestration flow
   of stages and steps: background steps run flows, and approval steps assign work items
   [Help: `ind.approvals_example_configure_an_approval_workflow`].
2. **Reduce every condition to a single flow-resolved value of a supported type (Number or
   Text is the documented-supported type) before the approval stage.**
   - Conditions can test a background step's outputs, another step's outputs (the shipped
     Director step reads `Manager_Approver.Outputs.approvalDecision`) and flow formulas. Line
     values aren't one of those, so aggregate them (a maximum level, a count of lines breaking
     a guard) into quote-level numbers in a background step or a roll-up first.
   - Smart Approvals: the Help says Number or Text only and no NOT operator
     [Help: `ind.approvals_smart_approval_limitations`]. The traced allow-list is wider
     (datatypes and operators in [limitations.md](references/limitations.md) → Smart Approvals);
     treat Number and Text as the documented-safe types. Roll-up, picklist and percent-formula
     conditions passed with equal values; roll-up and percent then follow the range rule, a changed picklist goes to
     review (same file → Questions settled by a measured run).
3. **Model "each level also needs the levels below" as one serial chain.** Step N starts
   when the level is at least N and step N−1 was approved. Give each independent
   dimension its own chain name so it runs in parallel. The repo ships this
   [Repo: `docs/features/composable-quote-approvals.md`].
4. **Give every stage with conditional steps a custom exit condition:** "(completed OR not
   triggered)" per step, plus a rejection shortcut. Otherwise the stage waits forever for
   steps that never started [Help: `ind.approvals_use_the_stage_exit_condition`].
5. **Submit by starting the approval flow.** The approval invocable actions are cancel,
   override, reassign, recall, review and `getPreviousRelaRecDetails`; none submits
   [Dev guide: `advanced-approvals-invocable-actions-parent`].
    - The repo uses the invocable Apex `RLM_AA_Submit_Approval`.
    - Review, override, reassign, recall and cancel have standard actions
      ([actions-and-objects.md](references/actions-and-objects.md)).
    - Don't write the standard fields on approval objects; use the actions. In automation, fill custom fields **before save**
      [Measured: 2026-12-11, 264.15.2, ent-r0 harness build]
      ([how](references/approval-operations.md)).
6. **Extend the shipped workflow rather than adding a second one.** Follow the nine-step
   recipe in `docs/features/composable-quote-approvals.md` → Adding A New Approval Dimension;
   it is the one list to keep current. The two steps most often missed:
    - the `Requires_Approval` decision must test the new step's trigger, or a quote that
      triggers only the new dimension skips approval and goes straight to Approved;
    - the stage's `exitConditionLogic` needs a `(completed OR not triggered)` clause for
      the new step, or the stage can exit before it runs.
7. **Reprice before you submit.** Line levels are written by the pricing procedure on each
   reprice; there is no staleness guard [Repo: `datasets/expression_set_overlays/README.md`].
8. **Verify with a real submission, not only Preview.** Preview doesn't show steps whose entry
   conditions depend on asynchronous evaluations, such as a background step's subflow, and
   doesn't tell AND from OR [Help: `ind.approvals_preview_feature_limitations`].
   Check work items, statuses and the quote status after each action
   ([actions-and-objects.md](references/actions-and-objects.md) → headless test).

## DO NOT

- **DO NOT** let reps edit a stored approval level. The repo makes
  `RLM_Approval_Level_Calc__c` read-only, because a rep who could edit it could lower it
  before submitting [Repo: `docs/references/revenue-cloud-permissions.md`].
- **DO NOT** put a Decision before a stage whose steps start "when the stage starts" if you
  want Smart Approvals. Use explicit entry conditions instead. Avoid evaluation-flow
  conditions too; both make the flow ineligible [Help: `ind.approvals_smart_approval_limitations`].
- **DO NOT** hard-code user, group or queue IDs in an orchestration you package or deploy
  between orgs [Help: `ind.approvals_add_an_approval_button_for_sales_reps`]. Assign by group
  name, as the repo does. Flow Builder warns "can't be packaged" on User, Group and Queue steps, so use a Resource-type
  approver in a packaged flow [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build].
- **DO NOT** expect to choose the submitter. In one run that started the flow over REST with
  another user's ID in the `submitter` input, `SubmittedById` was still the running user
  [Measured: 2026-11-10, 264]; the repo's Apex bridge always passes the running user.
  `submitter` is a predefined variable of the Autolaunched Flow Approval Process type
  [Help: `ind.approvals_example_configure_an_approval_workflow`]; the shipped flow doesn't
  read it. (In an *autolaunched* flow started by a quick action,
  `$User` is the Automated Process User [Help: `ind.approvals_add_an_approval_button_for_sales_reps`];
  the repo's quick action launches a screen flow, which runs as the user.)
- **DO NOT** confuse "dynamic approvals" with dynamic routing. In the docs it means
  AI-written notification summaries [Help: `ind.approvals_turn_on_dynamic_approvals`].
- **DO NOT** confuse this feature with the legacy Salesforce CPQ "Advanced Approvals"
  managed package.

## Entry Conditions

| Situation | Use |
|---|---|
| Add an approval dimension to the shipped quote approval (margin, deal size, quote validity) | This skill → [matrix-modeling.md](references/matrix-modeling.md), then `docs/features/composable-quote-approvals.md` |
| Map a customer's sign-off matrix onto approvals | This skill → [matrix-modeling.md](references/matrix-modeling.md) |
| Approvals across negotiation rounds (each round a cloned quote) | `quote-negotiation-rounds` |
| Submit, approve, reject, recall or inspect a submission; test headlessly | This skill → [actions-and-objects.md](references/actions-and-objects.md) |
| Smart Approvals, preview, email, delegation limits; what's still unknown | This skill → [limitations.md](references/limitations.md) |
| Rule-Based Auto-Approvals (Auto-Approve Step) | This skill → [rule-based-auto-approvals.md](references/rule-based-auto-approvals.md) |
| Approver types, unanimous approval, delegation, who can act or see | This skill → [approval-operations.md](references/approval-operations.md) |
| Change how the line approval level is computed | `pricing-procedures` and `expression-sets` (the `approval_flags.json` overlay) |
| Map a field into the pricing context | `context-service` (`datasets/context_plans/Approvals`) |
| Load or change alert definitions | `sfdmu-data-plans` (`datasets/sfdmu/qb/en-US/qb-approvals`) |
| Approval objects and fields | `revenue-cloud-data-model` → `references/domains/approvals.md` |

## What the repo ships

With the `approvals` flag on, `prepare_rlm_org` builds a working quote
approval, with or without `quantumbit` (the alert definitions also need `qb` or `mfg`; `approvals` and `qb` default to true) [Repo: `cumulusci.yml`, `docs/features/composable-quote-approvals.md`]:

- **Level.** The approval-flags overlay sets each line's level from its discount on every reprice: 15% to under 25% → 1
  Manager, 25% to under 35% → 2 Director, 35% to under 100% → 3 VP. `Quote.RLM_Approval_Level__c` is the maximum.
- **Chains.** `RLM_Quote_Smart_Approval` runs a cumulative Discount chain (Manager → Director → VP) and a Finance chain
  (payment terms other than Net 30). Level 0 with Net 30 skips approval.
- **Approvers.** The steps assign to the `Manager`, `Director` and `VP` public groups, shipped with no members; the
  opt-in `assign_approver_group_members` adds the running user, and [inferred] named usernames. Nothing ships the reviewer persona (Run Flows, Read on
  the approval objects) or shares the quotes with the groups; a member with the persona approved unshared quotes (`matrix-modeling.md` §4).
- **Status.** `RLM_AA_Reset_Quote_Status` sets `RLM_Approval_Status__c` to `Recalled` on recall and clears it to blank on
  cancel, by design.

The bands are fixed in the overlay, so a source banded differently can't use `Quote.RLM_Approval_Level__c` as its discount
level. Band the source's own thresholds in the approval data flow ([matrix-modeling.md](references/matrix-modeling.md) §2), or
change the overlay's bands for every build. Files, tasks, commands that list what ships now, and
measured runs: [shipped-quote-approval.md](references/shipped-quote-approval.md).

## Sub-files

- [matrix-modeling.md](references/matrix-modeling.md): read when mapping a sign-off matrix: levels, dimensions,
  line conditions, margin and deal size, where to compute each value.
- [actions-and-objects.md](references/actions-and-objects.md): read when submitting or acting on
  approvals, querying them, or testing headlessly. Objects, actions,
  permissions, measured behaviour.
- [limitations.md](references/limitations.md): read before relying on Smart Approvals, Preview, email,
  delegation or Slack. Also lists open questions.
- [rule-based-auto-approvals.md](references/rule-based-auto-approvals.md): read when a step should
  auto-approve on a flow-computed Boolean, or a "true" flag still goes to review.
- [approval-operations.md](references/approval-operations.md): read when setting approver types, unanimous
  approval or delegation, deciding who can act and see, or diagnosing screens, notifications and
  Flow Builder saves.
- [shipped-quote-approval.md](references/shipped-quote-approval.md): read when you need the file or task behind a shipped
  piece, or before changing the bands or approver groups.
- [flow-redeploy-versions.md](references/flow-redeploy-versions.md): read when a redeploy adds a flow version, or before
  deploying an approval flow as Active to production.

## Examples

**Add a margin dimension to the shipped approval.** The policy: blended margin below 55%
needs a Manager, below 50% a Director, below 45% the VP.
- First: margin is a third dimension beyond Discount and Finance, and the design doc makes
  externalizing threshold policy a prerequisite for that
  [Repo: `docs/features/composable-quote-approvals.md`]. Do it first, or agree and record the
  exception; the steps below don't show it.
- Compute the quote margin in the pricing procedure, or in the approval data flow, and
  convert it to a level 0–3 number (`MarginApprovalLevel`) in `RLM_Quote_Approval_Data`.
- Take the overall level as the maximum of the discount and margin levels
  (`ApprovalLevel`), returned by `RLM_Quote_Approval_Data` and declared as an output on the
  `QueryApprovalData` step (`outputConfigParams`, like the shipped outputs), and drive the
  one serial chain from it. Everything that reads
  `DiscountApprovalLevel` must switch to `ApprovalLevel`: the three step entry conditions,
  the `Requires_Approval` decision, and the stage's "not triggered" exit conditions (2, 4
  and 6). Otherwise a margin-only quote skips approval, or the stage exits before anyone
  approves.
- Or give margin its own chain if it needs its own sign-off, following Quick Rule 6.
- Reprice before testing.
- [matrix-modeling.md](references/matrix-modeling.md) walks through the choices.

**Find out why a quote is stuck at Pending.** Query its `ApprovalSubmission` and work
items:
- An `InProgress` submission with no `Assigned` item, after allowing a few seconds for the
  asynchronous orchestration, usually means the stage's exit logic waits on a step that
  never started: it requires that step to be completed, with no "not triggered"
  alternative (Quick Rule 4). Check the stage exit logic against the flow, and Paused and Failed
  Interviews [Help: `ind.approvals_approval_process_execution`].
- A `Recalled` or `Canceled` submission with the quote still at Pending means
  `RLM_AA_Reset_Quote_Status` didn't run: check that it's active and deployed
  (`deploy_post_approvals`).

## Validation Checks

- `cci flow run prepare_approvals --org <cci_alias>` succeeds, and a rerun is idempotent
  [Repo: `docs/features/composable-quote-approvals.md` → Verification Checklist].
- A rerun is idempotent only if no flow gets a new version. Compare
  `SELECT VersionNumber, Status FROM Flow WHERE Definition.DeveloperName = '<flow>'`
  (Tooling API) before and after. A new version of the approval orchestration flow
  also ends Smart Approvals eligibility for resubmissions
  [Help: `ind.approvals_smart_approval_limitations`]. A file whose strings, or the order of whose
  named lists, differ from the stored form counts as changed [Platform behaviour, traced], so for a new or generated flow, deploy, retrieve and commit the retrieved form.
  Deploying an approval flow as Active in a production org needs the org setting that lets flows deploy as active;
  without it, deploy as Draft and activate separately [Platform behaviour, traced; production gating is not measured].
  A redeploy with only the status changed to Draft does not deactivate an Active flow [Measured: 2026-11-12, 264, scratch;
  non-production]. Detail: [flow-redeploy-versions.md](references/flow-redeploy-versions.md).
- The approval-flags overlay and the approvals context plan are not applied by
  `prepare_approvals`. A fresh build applies them in `prepare_rlm_org` steps 18 and 19; on an org
  built without them, turn the `approvals` flag on, then run `prepare_approvals` (the fields) and
  `prepare_approvals_pricing`.
  Changing thresholds on an org that already has the overlay takes a separate one-off
  overlay, not a rerun; follow the design doc's Verification Checklist for where each change
  goes [Repo: `docs/features/composable-quote-approvals.md`].
- Run the headless test in [actions-and-objects.md](references/actions-and-objects.md) for these paths:
    - no-approval
    - each single dimension
    - multi-dimension
    - rejection
    - recall and resubmit
    - cancel

  Each must end with the expected work-item statuses and quote status.
- After dataset changes:
    - `python scripts/ai/check_plan_readme_consistency.py --strict datasets/sfdmu/qb/en-US/qb-approvals`
    - `python scripts/validate_sfdmu_v5_datasets.py`
- After skill edits, run `python scripts/ai/analyze_agent_tooling.py check`.

### Org read-back

- **Approval build or flow deploy** (`prepare_approvals`, `deploy_post_approvals`, a redeployed
  approval or data flow). Wait for: none (synchronous). Read each flow's versions before and after:
  `sf data query --use-tooling-api -q "SELECT VersionNumber, Status FROM Flow WHERE Definition.DeveloperName = '<flow>' ORDER BY VersionNumber" --target-org <sf_alias_or_username>`.
  Repeat per flow. Expect one Active version, and no new version for an unchanged
  file (a rerun that adds a version is not idempotent). The overlay and context plan are written by
  `prepare_rlm_org` steps 18 and 19, or by `prepare_approvals_pricing`; read those back under `expression-sets` and `context-service`.
  `prepare_approvals` also writes email templates, a permission set and the `qb-approvals` plan; read them back:
  `SELECT Name, DeveloperName, Subject, UiType FROM EmailTemplate WHERE Name IN ('RLM Quote Discount Approval Template','RLM Quote Payment Terms Approval Template')` (two rows; compare
  `EmailTemplate.csv`), `SELECT Name, ApprovalFlowApiName, ApprovalStepApiName, NotificationReason, EmailTemplate.Name FROM ApprovalAlertContentDef WHERE Name IN ('RLM Quote Discount Approval Alert','RLM Quote Payment Term Approval Alert')`
  (two rows; compare `ApprovalAlertContentDef.csv`, each linked to its template), and
  `SELECT PermissionSet.Name FROM PermissionSetAssignment WHERE PermissionSet.Name IN ('RLM_Approvals','RLM_ApprovalStatusEdit') AND Assignee.Username = '<build_user_username>'`
  (the username `sf org display --target-org <sf_alias_or_username>` prints; expect `RLM_Approvals`, and both on a `tso` build). A rerun must leave the same counts (no duplicates).
- **Submit, review, recall or cancel** (the actions in [actions-and-objects.md](references/actions-and-objects.md),
  including a headless test run). The orchestration is asynchronous: wait a few seconds, then poll the
  queries under *Headless test* until the `ApprovalSubmission` is terminal (Approved, Rejected,
  Recalled, Canceled; Errored is a failure; Suspended is not terminal) or sits `InProgress` with the `Assigned` item you
  expect. If none of these within about two minutes, treat it as a failure and read the flow orchestration error.
  Compare the submission `Status`, each `ApprovalWorkItem` `Status` and `ApprovalChainName`, and the
  quote's `RLM_Approval_Status__c` with that section's expected-results table: no item missing, no
  extra item, no second submission you did not make. The action's own response is not the check.
