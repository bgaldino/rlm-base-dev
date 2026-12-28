# Limitations and Open Questions

Read this before relying on Smart Approvals, Preview, email, delegation or Slack, and
before telling anyone how approvals behave where the docs are unclear. Parent:
[advanced-approvals](../SKILL.md). Rule-Based Auto-Approvals:
[rule-based-auto-approvals.md](rule-based-auto-approvals.md).

## Setup

- **Settings:** Setup → Approval Settings: Use Flow Approval Process, Use Advanced
  Approvals, the email options, Use Advanced Approval Delegation, Use Dynamic Approval
  Notifications [Help: `ind.approvals_set_up_advanced_approvals`], and the Slack toggles
  [Help: `ind.approvals_turn_on_slack_notifs`]. Email replies are a separate setting, under
  Process Automation Settings [Help: `ind.approvals_set_up_advanced_approvals`].
- **Repo coverage:** the repo ships no settings metadata for these toggles, and the Metadata
  API has none to ship: no Settings type carries an approval or Smart Approval setting, and the
  only approval metadata type is the classic approval process [Measured: 2026-11-18, 264,
  scratch, one org]. On a QuantumBit build the shipped approval ran end to end with whatever the
  scratch org defaults to [Measured: 2026-11-10, 264]. On a built org the page's labels and
  states were: Use Flow Approval Processes on; Use Advanced Approvals on; Advanced Approval
  Delegation off; Send Approval Work Item Assignment Emails to Approvers and Send Approval
  Submission Status Email Notifications to Submitters both Send; Use Dynamic Approval
  Notifications off; Notify Approvers in Slack and Notify Submitters in Slack both Don't Send;
  Send approval work item emails only to queue members off. Its setup audit trail's only
  approval-setting entry was Use Advanced Approvals switched on at org creation, before any build
  step [Measured: 2026-11-18, 264, scratch, one org]. The same nine states were read on a bare,
  never-built ent-sb0 org, read-only, and its audit trail's only approval row was likewise
  `advancedApprovalsEnabledOffOn` seconds after creation, so Flow Approval Processes and the two email
  settings are org defaults, not build changes [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build].
  The page is `/lightning/setup/ApprovalSetup/home`. No Metadata API Settings type held any of them
  (219 Settings retrieved), and `FlowSettings.enableFlowDeployAsActiveEnabled` read false on a fresh org
  [Measured: same].
- **Personas:**
    - Designer: Manage Flow, Approval Designer, Read on Approval Submission.
    - Submitter, reviewer, delegate: Run Flows plus Read on Approval Submission.
    - Administrator: also Approval Admin.

  [Help: `ind.approvals_personas`]. One quote walkthrough says approving needs Approval
  Admin [Help: `ind.approvals_use_advanced_approvals_in_a_quote`]; the personas table says
  otherwise. A Standard User without Approval Admin approved their group's work item from its
  Review button holding Run Flows and Read on Approval Submission and Approval Work Item, with or
  without record access to the quote
  [Measured: 2026-12-24, 264, scratch, default Enterprise harness build]. So approving in the UI doesn't need Approval Admin. The setup is in
  [matrix-modeling.md](matrix-modeling.md) §4.
- **Supported objects:** the docs publish no list of supported objects
  [Help: `ind.approvals_objects_considerations`]. Quotes, orders and custom objects are named
  [Help: `ind.approvals_advanced_approvals`], and contracts have their own setup
  [Help: `ind.sf_contracts_aa_configure`].
- **Sandboxes:** run Match Production License after a release
  [Help: `ind.approvals_environment_setup`].

## Smart Approvals (auto-approval on resubmission)

A step is eligible only if all of these hold [Help: `ind.approvals_smart_approval_limitations`,
`ind.approvals_smart_approvals`, `ind.approvals_smart_or_rule_based_approvals`]:
- conditions are Number or Text, with at most 30 per step and no NOT operator (the
  traced allow-list is wider, see below);
- no evaluation-flow entry or exit condition (that makes the whole flow ineligible)
  [Platform behaviour, traced];
- no Decision before a stage whose steps start "when the stage starts"; a Decision path leading
  to an approval step without entry conditions makes the whole flow ineligible [Platform
  behaviour, traced];
- the earlier submission was Rejected or Recalled, reached at least 2 steps, and had at
  least 1 approved;
- the active flow version hasn't changed since;
- no work item was reassigned during the original submission.

After a full approval, the next submission is a new request, not a resubmission. Smart Approvals
never fire on a first submission [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build].

Smart Approval is switched on per approval step by its Use Smart Approval checkbox, which writes
`ActionInput__CanUseSmartApproval`; Flow Builder shows a Smart Approval Skip Conditions field once it
is ticked. Setup > Approval Settings has no organization-wide Smart Approvals control
[Measured: 2026-11-18, 264, scratch, one org]; Help's "Turn On Smart Approvals" is that checkbox
[Help: `ind.approvals_turn_on_smart_approvals`]. With
the input `false` on every step, a resubmission after a rejection at the second step (the first
approved) opened a new first-step work item, `Assigned`, `IsEligibleForSmartApproval` false
[Measured: 2026-11-12, 264]. With it `true` (as the shipped steps set it), resubmissions
auto-approved a step that was approved in the earlier submission and whose range still held, and the
step rejected there went to review again [Measured: 2026-11-12, 264, scratch]. With it ticked on the
first step only, a quote was fully approved at one level, then revised to need two; submitted
again, it was approved at the first step and rejected at the second. On resubmission its first
step's work item was created Approved (Eligible for Smart Approval true) and the second's Assigned
(false) [Measured: 2026-11-18, 264,
scratch, one org].

The Help limitations article says Number or Text only. The allow-list traced in the
platform source is wider (datatypes and operators below); treat Number and Text as the
documented-safe types and the rest as source-derived (roll-up summary, percent formula and
picklist were measured for `>` and not-equal on 2026-11-29; see Questions settled by a measured run). The 30-condition limit
and the "at least 2 steps reached" and "no reassigned work item" rules are Help-sourced and
were not seen in the traced code.

How it decides [Platform behaviour, traced]:
- A step runs Smart Approval only if its Use Smart Approval input is true and the
  submission is eligible. The earlier submission for the same record and the same flow
  version is the basis only if it was Recalled or Rejected; a new flow version means no basis.
- The basis item is the newest Approved item for that step in the basis submission. If its
  reviewer is inactive, the step goes to manual review. The current assignee is not
  examined: if Smart Approval approves the step, the new item is created already reviewed (`IsAutoReviewed` true), under the
  earlier reviewer, with a system comment.
- Only a step whose flow resolves a condition object is
  evaluated; what makes a step have one was not verified (likely, but not shown, a step
  with entry conditions). Each condition is compared by position
  with its earlier-run counterpart, using the single value the flow resolved for it (no
  totals or per-line comparison); results combine through the step's criteria logic.
- Datatypes: Boolean, Currency, Date, Date/Time, Time, Number, Picklist, Multi-select
  picklist, Text. Operators: less than, greater than, their or-equal forms, equals, not
  equal, starts with, ends with, contains, is null, is blank. Any other operator or type
  (for example In, Not In, Is Empty, Was Set, Is Changed), a NOT in the logic, or an
  evaluation error sends the step to manual review. There is no separate Percent or
  roll-up type.
- Range test as coded: each condition becomes a lower and upper bound from its left and
  right sides (for less than, less or equal, equals, not equal and the text operators lower = left,
  upper = right; for greater than and greater or equal, lower = right, upper = left; is null and is blank use the left side for
  both). A condition passes only when the earlier approved range contains the new one and its
  evaluation succeeded; for Text, Picklist and Multi-select picklist both bounds must match,
  ignoring case. The step's criteria logic combines the results [Platform behaviour,
  traced]. The results match the left side being the evaluated value, so the new range must sit inside the
  earlier approved one [Measured: 2026-11-12, 264, scratch]. With "value > threshold", a
  resubmission auto-approves when the new value is lower than or equal to the approved value
  and goes to review when it is higher; with "value < limit", it auto-approves when the new
  value is higher or equal and goes to review when it is lower. Equal auto-approved in both runs.
  Limits of the measurement: the 2026-11-12 runs used Number conditions only; the 2026-11-29 runs added
  roll-up summary, percent formula (greater than) and picklist (not equal) conditions
  [Measured: 2026-11-29, 264, fresh ent-sb0 scratch org]. An admin acted on every item, and Smart
  Approval was on through the step input. Other types and operators are unmeasured.
- A step Smart Approval auto-approves completes as Approved, so a later step reading its
  outcome sees Approved: the auto-reviewed item posts an Approve decision [Platform behaviour, traced]. A later step whose entry
  condition reads the earlier step's decision = Approve started after the earlier step was
  auto-approved [Measured: 2026-11-12, 264, scratch]. Conditions listed in the step's Smart Approval Skip Conditions are left out of the
  Smart Approval comparison [Help: `ind.approvals_turn_on_smart_approvals`]: each counts as
  passing under AND logic and as failing under OR logic [Platform behaviour, traced]. The
  Help FAQ (`ind.sf_contracts_aa_faq`) says listing a condition there forces a review; the
  trace contradicts that for AND logic, where a skipped condition can only help the step
  auto-approve. Under OR the step auto-approves only if a condition that is not skipped
  passes, so skipping turns an auto-approval into a review only when every condition that
  would have passed is skipped; with every condition skipped the step always goes to
  review. Custom
  criteria logic is not covered by the trace. To force a review, turn Use Smart Approval
  off for the step.

## Preview

- Works only with the Autolaunched Flow Approval Process (No Trigger) type.
- Skips steps whose entry conditions depend on asynchronous evaluations, such as subflows
  in background steps.
- Treats every referenced step as a required dependency, without telling AND from OR.
- Doesn't show dependencies across chains, and fails on approvers of type Resource.

[Help: `ind.approvals_preview_feature_limitations`]. A real submission is the test.

Measured on the preview API [Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build]:
- The request needs `Content-Type: application/json`. It does not submit anything for approval, but it is not side-effect-free: a failed Preview can leave Error orchestration instances (see below).
- It ignores an input variable's default: with no `inputParameters` a Number variable defaulting to 2 previewed as if unset, while a real submission used 2. Pass typed `inputParameters` (v67+) for every variable the chain reads; a string for a Number variable returns status Failure with no error text. Background data subflows (the shipped quote approval's) are evaluated: Net 60 listed the Finance step and Net 30 did not, both matching real submissions.
- A subflow inside a background-step flow makes Preview fail ("the step must be run as a simulated step"), while a real submission works. Inline the logic or use an invocable Apex action and Preview returns the real chain. A conditional step needs a stage exit that tolerates a skipped step, and a conditional step that was entered shows no item in Preview. Failed previews leave Error orchestration instances.
- `approvalConditionName` is the step's Label (entry conditions have no name); renaming the label changes it, and the work item's `ApprovalConditionName` takes the same value at runtime.
- Cross-chain dependencies inside a stage are returned (`dependencies`), and levels stagger dependent steps later. An OR entry condition is treated as AND, so its step previews later than it starts at runtime.
- Chains are ordered by their minimum level, not by name; chains with the same minimum level come back in hash order of the chain name, so do not rely on their order.
- Preview does not merge with a live run: after a real submission the same call still lists every step as Not Submitted (join to work items on the preview's `stepApiName` = `ApprovalWorkItemCriteria.ApprovalStepApiName`; do not join on the label `approvalConditionName` / `ApprovalConditionName`, which two steps can share). Steps not yet reached have no work item.

To see the values a background data flow passes, run that flow on its own
([actions-and-objects.md](actions-and-objects.md) → Read the approval data)
[Measured: 2026-11-12, 264], rather than the Help's workaround of mock output values, which
edits the flow [Repo: `docs/features/composable-quote-approvals.md`].

## Email and alerts

- Eight notification reasons. One template per flow, step and reason
  [Help: `ind.approvals_email_templates`, `ind.approvals_email_notification_behavior`].
- The template must be Available for Use, and its entity must match the record.
- Deselect "Don't send approver notifications" on the step to get emails.
- Queue emails go to at most 1,000 recipients.
- The repo's alert rows go in `datasets/sfdmu/qb/en-US/qb-approvals` (`sfdmu-data-plans`).

## Delegation, Slack, execution

- **Delegation:** one active delegation per reviewer; delegations can't overlap and
  can't be deleted (end them instead); delegates get no Slack notifications
  [Help: `ind.approvals_delegation_considerations`].
- **Errored runs:** usually two steps locking the same record, or a work-item screen that
  failed to render. Check Paused and Failed Interviews
  [Help: `ind.approvals_approval_process_execution`].
- **Concurrent reviews:** when two group members review at once, the first wins and the
  second is rejected.

## Questions settled by a measured run

- Where "First Response" vs "All Must Approve" is configured: settled, a per-step "Require unanimous
  approval" checkbox ([approval-operations.md](approval-operations.md) → Approver and step settings)
  [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build].
- Whether recalling or approving needs Approval Admin: settled for both. A reviewer without it rejected
  and approved (Review button and `reviewApprovalWorkItem`), and a submitter without it recalled from the
  Approval Submission record. `reviewApprovalWorkItem` needs only the personas grant; the work item page
  also needs Read on Approval Work Item [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]
  ([matrix-modeling.md](matrix-modeling.md) §4).
- Which Approval Settings a fresh scratch org has on: settled (see *Setup*).
- Whether a Resource-type approver works at runtime: settled, see
  [approval-operations.md](approval-operations.md) → Approver and step settings. A manager approver works: a
  background step that returns the manager's **username** as a Text output, used as the Resource, assigned the
  work item to that user. Measured both for the submitter's manager (the step reads the record's InProgress
  Approval Submission, its `SubmittedById`, that user's `ManagerId`, then the manager's `Username`) and for the
  opportunity owner's manager [Measured: 2026-11-29, 264, fresh ent-sb0 scratch org].
- Whether a roll-up summary, picklist or Percent-formula condition passes the Smart Approvals type
  check: on resubmission after a Director rejection, steps whose condition read a roll-up summary
  (Number), a picklist and a percent formula auto-approved like a Text control, with values equal
  across submissions [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]. The range test holds
  for roll-up and percent as for Number: with a "greater than" condition, a roll-up or percent value lower than the approved one
  auto-approved and a larger value went to review; a picklist condition (not equal to a constant) went to
  review when the value changed and auto-approved when it did not [Measured: 2026-11-29, 264, fresh ent-sb0 scratch org].
- Whether an external (Partner Community) user can set a quote's approval status: no. The shipped partner permission
  set grants `Quote.RLM_Approval_Status__c` read-only, and the status-setting flow ends without updating when its
  caller is an external user type, so a partner's own update is refused and the flow leaves the status unchanged.
  An internal rep's submission still sets Pending (the flow runs as Automated Process). The partner page's Submit for
  Approval is the standard action and, for a partner quote at approval level 1, finds no applicable approval
  process; the repo's `RLM_Submit_for_Approval` action is not on the partner page
  [Measured: 2026-11-30, 264, TSO-shaped scratch build]
  [Repo: `docs/features/composable-quote-approvals.md`, `unpackaged/post_prm/README.md`].
- Smart Approval condition types and the 30-condition cap: Number and Date conditions auto-approve a resubmission when the new value is inside the approved range and re-ask when outside, in both directions. A Currency condition resubmitted unchanged faulted (`APEX_FAILED`, recoverable error, no new submission kept) on a multi-currency org, and the whole Smart stage errored with it [Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build]. The stored Currency values carry the ISO code and the Number/Currency range check parses them as plain decimals [Platform behaviour, traced; the parse failure is inferred]. Put the amount in a Number-typed output and test that instead, only where the currency stays fixed: a Number output drops the ISO code, so an unchanged amount in a different currency could reuse an earlier approval. Otherwise require a fresh approval on a currency change and test that path. The 11th, 15th and 30th conditions of one entry condition were all evaluated, and 31 was refused at deploy: `Specify no more than 30 requirements for the "<step>" entry condition` [Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build; Metadata API deploy only]. [Open: Currency on a single-currency org; the Flow Builder UI's own limit.]
- A Smart Approval step auto-approves an unchanged step on resubmission after a recall as well as after a rejection: the earlier round's Approved item stays Approved, and the new round's item is created auto-approved [Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build].
- Whether `ApprovalDelegation` appears once delegation is turned on: it does
  ([approval-operations.md](approval-operations.md) → Delegation) [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build].
  A delegate can approve the delegator's items through `reviewApprovalWorkItem` while they stay
  assigned to the delegator [Measured: 2026-11-29, 264, fresh ent-sb0 scratch org].

## Open questions (not settled by the docs or a measured run)

- Whether a line's margin values reflect a header discount that `DiscountDistributionService`
  spreads to lines; the shipped procedure computes margin before the header discount steps.
- `ApprovalWorkItem` standard fields and sObject `update()`: the Help says they can't be
  updated [Help: `ind.approvals_design_build_activation`]; the dev guide lists `update()` and
  marks `ApprovalChainName` and the Smart Approval fields updatable
  [Dev guide: `adv-approvals-capture-fields-on-approvalworkitem`]. A user or Apex update of
  the standard fields (status, assignee, reviewer, comments, chain name, Smart Approval fields
  and the rest) is refused with an insufficient-access or read-only error [Platform behaviour, traced].
  Run live: an API update of `Comments` was refused and one of a custom field worked; a before-save
  trigger's write to `Comments` was accepted and overwrote the reviewer's comment; an after-insert trigger
  that ran `update` on the work item, custom field included, failed the submission
  [Measured: 2026-12-11, 264.15.2, ent-r0 harness build]. So in a trigger or flow, fill custom fields before save only
  ([approval-operations.md](approval-operations.md)), and approve, reject and reassign through the approval
  actions. [Open: an API update of the other standard fields; an after-update trigger that updates the work item.]
- How to tell a round's bulk line discount from an individual line override. No documented
  field or flag records which edit set a line's discount, and the repo ships none. A mapped line
  field written with the discount by an API applier survived a deep clone, and a header custom
  field reset on it [Measured: 2026-11-12, 264, scratch, one org]
  ([matrix-modeling.md](matrix-modeling.md)); whether such a marker stays
  accurate after a rep's later edit, or when set by a bulk edit or a flow, is unmeasured. A discount entered on a group row at creation was copied into each line's `Discount` through the Place API, and an STLE edit of an existing group's Discount copied it into every line of the group, bundle root and children included, under the conditions stated in `transaction-line-editor/references/ui-checks.md` item 6 [Measured: 2026-11-29, 264, fresh scratch]; the approval-level effect is unmeasured.
- On an amendment quote: which other records could give the contract value after the change, for a
  threshold that must read it (the quote's own totals carry the change). A contract value summed from prior activated orders by the quote's account
  worked [Measured: 2026-11-12, 264, scratch, one org] ([matrix-modeling.md](matrix-modeling.md));
  other sources are untried.
- **Settled: the shipped discount level does fire on an amendment line, on a discount the price ignores.**
  A 30% discount typed on a +1 amendment line gave line and quote level 2, and the submission opened a
  work item, while the line kept its undiscounted price after Reprice All [Measured: 2026-12-27, 264, Enterprise scratch, one org].
  The level reads the line's `Discount`; the shipped manual-discount steps skip lines whose
  `ItemPricingSource` is `LastTransaction` [Repo: `RLM_DefaultPricingProcedure`], so check the net price
  before treating the approval as a price change.
