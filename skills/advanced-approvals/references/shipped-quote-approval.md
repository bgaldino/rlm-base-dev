# The Shipped Quote Approval, Piece by Piece

Read this when you need to know which file or task ships a piece of the quote approval, before changing the discount
bands or the approver groups, or when comparing an org's behaviour with the measured runs. Parent:
[advanced-approvals](../SKILL.md).

## What ships

With the `approvals` flag on, `prepare_rlm_org` builds a working quote
approval, with or without `quantumbit` (the alert definitions also need `qb` or `mfg`; `approvals` and `qb` default to true) [Repo: `cumulusci.yml`, `docs/features/composable-quote-approvals.md`].
This table is a snapshot as of 264 and will age. To see what ships now, run
`grep -n -i approv cumulusci.yml` for the tasks, flows and flags, and
`grep -rl "<processType>ApprovalWorkflow" unpackaged` for the approval orchestrations:

| Piece | What it does |
|---|---|
| `unpackaged/post_approvals` (`deploy_post_approvals`) | Fields (`Quote.RLM_Approval_Level__c`, a MAX roll-up of `QuoteLineItem.RLM_Approval_Level_Calc__c`; `RLM_Approval__c` flag; `RLM_Approval_Status__c`; `RLM_Payment_Terms__c`), the flows, the `RLM_Submit_for_Approval` quick action, the Apex bridge, the `RLM_Approvals` permission set, and `RLM_ApprovalStatusEdit` (edit on the status field; assigned only on `tso` builds, to the running user) |
| `datasets/expression_set_overlays/approval_flags.json` (`activate_and_deploy_expression_sets` in the build; `apply_approval_flags_overlay` on a built org) | Sets each line's level from its discount on every reprice: 15% to under 25% → 1 Manager, 25% to under 35% → 2 Director, 35% to under 100% → 3 VP |
| `datasets/context_plans/Approvals` (`apply_context_approvals`) | Maps the two line fields into `RLM_SalesTransactionContext` so pricing can write them |
| `RLM_Quote_Smart_Approval` (orchestration) | Background data step → approval stage with a Discount chain (Manager → Director → VP, cumulative) and a Finance chain (payment terms other than Net 30) → Approved or Rejected stage. Level 0 with Net 30 skips approval |
| `force-app/main/default/groups/` | The `Manager`, `Director` and `VP` public groups the steps assign to, shipped with no members. The main build adds none; the opt-in `assign_approver_group_members` (run by `prepare_partner_workshop`, `scripts/apex/assignApproverGroupMembers.apex`) adds the running user [Measured: 2026-12-19, 264, scratch, one org: added the running user, a rerun added nothing, an unknown username failed with no member added] and any named usernames [Inferred: adding a second valid user not run live]. Nothing ships the reviewer persona (Run Flows, Read on the approval objects) or shares the quotes with the groups. A member with the persona, and object Read on Quote from the profile, approved from the Review button with no record access to the quote; sharing it changed only whether the quote page opens [Measured: 2026-12-24, 264, scratch, default Enterprise harness build] ([matrix-modeling.md](matrix-modeling.md) §4) |
| `RLM_AA_Reset_Quote_Status` (record-triggered on `ApprovalSubmission`) | Sets the quote's `RLM_Approval_Status__c` (a custom field, not the standard `Quote.Status`) to `Recalled` on recall and clears it to blank on cancel (`Set_Quote_Status_Recalled`, `Clear_Quote_Status`). Clearing on cancel is deliberate: a canceled submission leaves the quote with no approval state, not a `Canceled` value. The shipped orchestration has no recall path and nothing that runs on cancel |
| `datasets/sfdmu/qb/en-US/qb-approvals` + `create_approval_email_templates` | Lightning email templates and the alert definitions that link them to steps |

## The discount bands are fixed

The approval-flags bands are fixed in the overlay, so a source banded differently can't use
`Quote.RLM_Approval_Level__c` as its discount level: against one such policy it put two
quotes one level below the policy [Measured: 2026-11-12, 264]. Band the source's own
thresholds in the approval data flow, from each line's `Discount` in a line loop
([matrix-modeling.md](matrix-modeling.md) §2), or change the overlay's bands for every
build (the design doc's Verification Checklist).

## Measured end to end

Measured end to end on a QuantumBit build [Measured: 2026-11-10, 264]:
- A 30% line discount priced to level 2 ("Director"), 20% to level 1, and 5% to level 0.
- Submitting a level-2 quote created one Discount work item (Manager). The Director item
  appeared only after the Manager approved. After the Director approved, the submission
  and the quote were both Approved.
- Rejecting the Discount item while a Finance item was open set the Finance item to
  Withdrawn, and the submission and the quote to Rejected.
- A level-0 quote with Net 30 was Approved at once.
- Recall set the submission and its work item to Recalled, and the quote to Recalled.
  Resubmitting created a new submission, and approving it set the quote to Approved.
  Cancel set the submission and work item to Canceled and cleared the quote's status
  [Measured: 2026-11-10, 264, with `RLM_AA_Reset_Quote_Status`]. Before that flow
  shipped, recall left the quote at Pending.
