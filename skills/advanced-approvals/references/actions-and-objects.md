# Actions, Objects and a Headless Test

Read this when submitting, acting on or inspecting approvals, or testing them without
the UI. Parent: [advanced-approvals](../SKILL.md). The object fields are in
`revenue-cloud-data-model` → `references/domains/approvals.md`.

## Objects

| Object | Holds |
|---|---|
| `ApprovalSubmission` | The request: `RelatedRecordId`, `Status` (Approved, Canceled, Errored, InProgress, Recalled, Rejected, Suspended), `SubmittedById`, `FlowOrchestrationInstanceId`. Query only: no create or update [Dev guide: `sforce-api-objects-approvalsubmission`] |
| `ApprovalWorkItem` | One assigned step: `Status` (Assigned, Approved, Rejected, Recalled, Canceled, Withdrawn, ...), `AssignedToId` (user, group or queue), `ApprovalChainName`, `ApprovalConditionName`, `ReviewedById`, Smart Approval fields |
| `ApprovalSubmissionDetail` | Audit trail of every action |
| `ApprovalWorkItemCriteria`, `ApprovalWorkItemCondition` | The entry and exit logic evaluated for a work item, condition by condition: criteria keyed by `ApprovalWorkItemId`, conditions by `ApprovalWorkItemCriteriaId`. Read these to see why a started step's logic evaluated as it did; whether a row exists for a step that never started is unverified. The Help names approval admins as having access to them [Help: `ind.approvals_personas`] |

The Withdrawn, Recalled and Canceled work-item statuses and the field lists were measured on a live
org [Measured: 2026-11-10, 264]. `ApprovalDelegation` wasn't present there; it appears once Advanced Approval Delegation is turned on ([approval-operations.md](approval-operations.md) → Delegation).

## Actions

| Operation | How | Who, precondition |
|---|---|---|
| Submit | Start the approval flow. Repo: `POST /services/data/v68.0/actions/custom/apex/RLM_AA_Submit_Approval` with `{"inputs":[{"flowName":"RLM_Quote_Smart_Approval","recordId":"<quote>","comments":"..."}]}`. Starting the flow directly (`/actions/custom/flow/<flow>`) also works. The Apex bridge passes the running user as `submitter`. In one REST run that started the flow with another user's ID in `submitter`, `SubmittedById` was still the running user [Measured: 2026-11-10, 264] | Run Flows; for the Apex route, access to the `RLM_AA_Submit_Approval` class (granted by `RLM_Approvals`) |
| Approve or reject | `POST /actions/standard/reviewApprovalWorkItem` with `approvalWorkItemId`, `approvalDecision` (`Approve`/`Reject`), `comments` [Dev guide: `actions-obj-review-approval-work-item`] | The assignee, a group or queue member, a delegate, or a user above in the role hierarchy [Dev guide], or an approval administrator, who can review any work item [Help: `ind.approvals_personas`]; the item must be `Assigned`. An admin holding Approval Admin (through its profile and `RLM_CLM`) reviewed an empty group's item [Measured: 2026-11-10, 264]. A group member without Approval Admin approved from the work item's Review button with the reviewer persona and no record access to the quote ([matrix-modeling.md](matrix-modeling.md) §4) [Measured: 2026-12-24, 264, scratch, default Enterprise harness build]; this action was run as a group member without Approval Admin and approved the item with only Run Flows plus Read on Approval Submission [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build] |
| Override | `overrideApprovalWorkItem`, same inputs [Dev guide: `actions-obj-override-approval-work-item`] | Approval Admin; item `Assigned` |
| Reassign | `reassignApprovalWorkItem` with `approvalWorkItemId`, `assigneeId`, `comments` | Approval Admin; item `Assigned`. Makes a later resubmission ineligible for Smart Approvals |
| Recall | `recallApprovalSubmission` with `approvalSubmissionId`, `comments` [Dev guide: `actions-obj-recall-approval-submission`] | Submission InProgress or Suspended. The dev guide says Approval Admin and submitter [Dev guide: `actions-obj-recall-approval-submission`]; the Help personas table gives submitters recall with Run Flows plus Read [Help: `ind.approvals_personas`]. A submitter without Approval Admin recalled from the Approval Submission record [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build] ([approval-operations.md](approval-operations.md) → Who can act and who can see) |
| Cancel | `cancelApprovalSubmission` with `approvalSubmissionId`, `comments` [Dev guide: `actions-obj-cancel-approval-submission`] | Approval Admin; submission InProgress or Suspended |
| Preview | `POST /connect/advanced-approvals/approval-submission/preview` with `flowApiName`, `objectApiName`, `recordId`, `inputParameters` [Dev guide: `connect-resources-preview-approvals`]; v65+, `inputParameters` v67+ | Creates nothing |
| Prior submission data | `getPreviousRelaRecDetails` (v66+) | For rule-based auto-approval. A step's inputs `ActionInput__CanUseRuleBasedAutoApprovals` (`true`) and `ActionInput__ApprovalOverrideDecision` (a Boolean resource) switch it on: [rule-based-auto-approvals.md](rule-based-auto-approvals.md) |
| Read the approval data | Run the approval data flow on its own: `POST /services/data/v68.0/actions/custom/flow/<data flow API name>` with `{"inputs":[{"QuoteId":"<quote>"}]}` (the shipped `RLM_Quote_Approval_Data` takes `QuoteId`). The response's `outputValues` holds every output the background step would pass, so each dimension's level can be read without submitting. Measured on a modified copy of the shipped data flow that returns one level per dimension [Measured: 2026-11-12, 264] | Run Flows; a data flow that only reads records submits nothing |

## Headless test

For each path, create a quote, reprice it, submit, act, and read state after every step.
Before submitting, read each dimension's level from the data flow (Actions → Read the
approval data), so a wrong result can be traced to the level or to the routing.

```sql
SELECT Id, Status, SubmittedBy.Name FROM ApprovalSubmission WHERE RelatedRecordId = '<quote>' ORDER BY CreatedDate
SELECT Id, Status, ApprovalChainName, AssignedToId, IsEligibleForSmartApproval
  FROM ApprovalWorkItem WHERE RelatedRecordId = '<quote>' ORDER BY CreatedDate
SELECT RLM_Approval_Level__c, RLM_Approval_Status__c FROM Quote WHERE Id = '<quote>'
```

Wait a few seconds between an action and the read: the orchestration runs
asynchronously. Expected results on the shipped flow [Measured: 2026-11-10, 264]:

| Path | Setup | Expected |
|---|---|---|
| No approval | level 0, Net 30 | Submission Approved immediately; quote Approved |
| Cumulative chain | level 2, Net 30 | Manager item; after approval, a Director item; after approval, submission and quote Approved |
| Parallel chains, rejection | level 2, Net 60 | Discount and Finance items; rejecting Discount sets Finance to Withdrawn, submission and quote to Rejected |
| Recall and resubmit | level 1 | Recall sets the submission and item to Recalled, and the quote to Recalled (`RLM_AA_Reset_Quote_Status`); resubmit creates a new InProgress submission and sets the quote back to Pending; approving it sets both to Approved |
| Cancel | level 1, submitted | Cancel sets the submission and item to Canceled, and clears the quote's status |

Test with a sales user as well as an admin before relying on permissions: the measured
runs used an admin.

## Run as another user, headlessly

To test what a reviewer without Approval Admin can do, the action must run as that user, not as the admin driving the CLI. A pattern that was measured [Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build]: publish a platform event, with one trigger per test user and a `PlatformEventSubscriberConfig` that sets the trigger's running user; the trigger runs the action (user-mode DML or the approval invocable) and writes the running user's name to a log object. Log rows prove the run-as. Grant the test users FLS on the log object. In the measured runs a trigger was toggled by deactivating its config. Every trigger still active on the event runs on each publish, so one publish can run the action under the wrong user when several test triggers subscribe: leave only the intended subscriber active, and check that exactly one log row records the intended user. Mode matters: a user-mode `Database.delete` and a system-mode one gave different results (see Deleting approval records).

## Deleting approval records

Deleting `ApprovalSubmission` (children cascade: work items, details and criteria) is allowed on 264, with these measured rules [Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build]:
- Terminal state only (Approved, Rejected, Recalled, Canceled). An in-progress submission is refused with "We couldn't delete this approval submission because it's active. Cancel the submission or wait until it reaches a completed status". Recall or cancel first, then delete. The same rule holds over REST and in user-mode Apex.
- In a user context the user needs Approval Admin and object Edit and Delete on `ApprovalSubmission` (Delete requires Edit). Approval Admin alone, or object Delete without Approval Admin, is refused (`DELETE_FAILED`, "DML operation DELETE not allowed"). `UserRecordAccess.HasDeleteAccess` can read true while the delete is still refused, so test the delete.
- System-context automation (Apex in system mode, a schedule-triggered flow with Get Records then Delete Records) deletes terminal submissions whatever the running user holds. A schedule-triggered flow ran as the deploying admin and swept an Approved submission at its scheduled minute.
- After a delete, the work item, detail and criteria rows are gone, but the `FlowOrchestrationInstance` remains (`IsDeleted` false).
- The record page and list view offer Delete only on completed submissions (the in-progress row offers Recall, Cancel, Debug and Suspend). `[Open: UI Delete as a non-admin; ApprovalWorkItemCondition cascade (the test rows had none).]`
- The developer guide's supported-calls list and the Help design page omit delete; they lag the platform.

## Preview and access notes

- Preview request details (Content-Type, defaults ignored, typed `inputParameters`): [limitations.md](limitations.md) → Preview.
- Access depends on who asks. **A rep who is not an approver** followed the related record: a user-context component over `ApprovalSubmission` or `ApprovalWorkItem` (the object default is Private) showed full data to a rep who owned or could read the quote, and was empty on a quote the rep could not open. Object Read on both approval objects is needed; system context is not [Measured: 2026-12-16, 264.15.x (USA1016), ent-r1 harness build]. **A member of the assigned group** needed no record access to the quote: one with Run Flows and Read on both approval objects opened the item's page and approved from its Review button [Measured: 2026-12-24, 264, scratch, default Enterprise harness build], and another saw the item in a query and approved it through `reviewApprovalWorkItem` [Measured: 2026-12-12, 264.15.3, ent-r0 harness build]. So quote sharing alone does not keep a group member out. What is still open: [matrix-modeling.md](matrix-modeling.md) §4.
- The Lightning page related-list component refuses `ApprovalSubmissions` and `ApprovalWorkItems` on Quote (`related-list-info` returns INVALID_TYPE although `related-list-records` returns the rows), and no report type links a quote to its work items: `ApprovalWorkItem` as primary refused `RelatedRecordId`, and `Quote` with an `ApprovalWorkItems` child was refused ("No such relationship"). Read work items through GraphQL (`uiapi`, `ApprovalWorkItem` filtered on `ApprovalSubmission.RelatedRecordId`) or SOQL; to scope to the current round filter `ApprovalSubmission.Status = InProgress` [Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build].
