# Operating and Extending Approvals

Read this when configuring approver steps, delegation, notifications and the approval
screens, or when running day-two questions (who can act, who can see, what an edit in Flow
Builder does to the source). Parent: [advanced-approvals](SKILL.md). Measured results come
from fresh ent-sb0 harness builds on 264; the tag on each fact says which.

## Approver and step settings

- **Approver types** in the step editor: User, Group, Queue, Resource. The `FlowStageStepAssigneeType`
  enum accepts those four and rejected Manager, RoleHierarchy, Role, RelatedUser, UserManager and
  Hierarchy [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build].
- **Resource** takes "a resource containing the username of the approver, or the API name of a
  public group or queue. Any member of that group or queue can approve" [Measured: same; step editor
  help text]. A step whose Resource was a text constant holding a group's API name assigned its work
  item to that group, the same target as a Group-type step; stored as `<assigneeType>Resource</assigneeType>`
  with an `elementReference`. A Resource pointing at a user **Id** (a step output or input variable)
  faulted at submission with "Invalid Resource reference" [Measured: same].
- **Packaging:** Flow Builder warns on every step whose assignee type is User, Group or Queue that an
  orchestration with such a step can't be packaged. A Resource step has no warning [Measured: same].
  Use Resource when the flow ships in a package.
- **All must approve:** the checkbox "Require unanimous approval" in the step's approver section.
  Unchecked (default), the first response completes the step: one group item, approved by one member.
  Checked, it stores `requiresMultiMemberApproval` 100 and the input
  `ActionInput__RequiredMultiMemberApprovalPercentage` 100 (a percentage, not a Boolean). A group step
  then produced three items (one for the group, one per member); one member approving left the step
  holding, and the second member's approval approved all three [Measured: same].
- **Automated Process email:** on a fresh build Flow Builder warns that the Automated Process User has
  no valid email address, so the orchestration can't send step emails; set one under Process Automation
  Settings [Measured: same].
- **Builder saves rewrite XML.** Saving an approval flow in Flow Builder dropped `<conditionType>ExitCondition</conditionType>`
  lines and added `END_ELEMENT_*` connectors in the stored flow; saving a page in App Builder added
  `isAutoAdvanceToNextWorkItem=false` to the Work Guide component. Diff a builder save before committing
  it back to source [Measured: same].

## Who can act and who can see

- **Reviewer actions need no Approval Admin:** review from the Review button, `reviewApprovalWorkItem`, and
  recall by the submitter. A submitter without the admin permission started an approval from the quote and
  recalled it from the Approval Submission record (Recall, then comments; submission, work item and the quote's
  `RLM_Approval_Status__c` went Recalled; the dialog warns a recall can't be undone). The quote's Approvals tab
  showed that submitter no work items and offered no recall; the submission record did
  [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]. Details of the reviewer grants are in
  [matrix-modeling.md](matrix-modeling.md) §4.
- **Sharing:** `ApprovalWorkItem` and `ApprovalSubmission` default to Private for internal and external
  access, and both are Apex-triggerable [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]. The 264
  release note: "You can now set the sharing model to private to control who can view each work item,
  independent of approval submissions. By default, access to an approval submission extends to all its
  associated work items." Criteria-based sharing rules on the work item grant read to more users
  [Help: `release-notes.rn_adv_approvals_work_item_sharing`]. The note leaves open whether submission access
  still reaches a Private work item. With the work item Private, access probably comes from per-item signals
  such as admin permissions, ownership, or assignment to the user or their group or queue, and possibly from
  the submission [inferred]. Whether an Advanced Approval Delegation delegate is among them is open: a
  delegate with no object Read on `ApprovalWorkItem` read record access None on the item created during the
  delegation [Measured: 2026-11-29, 264, fresh ent-sb0 scratch org], which the missing object permission alone
  may explain (see the [Delegation](#delegation) Open). Access to the related record (`RelatedRecordId`) is
  probably not one of those signals, so a queue member who cannot read the quote would still see the queue's
  work items [inferred]. Object-level View All Records on `ApprovalWorkItem` bypasses sharing [inferred], so
  check profiles and permission sets for it. The release note links a knowledge article on backfilling work
  item permissions after the 264 upgrade (title only in the snapshot, so the article itself was not read)
  [Help: `release-notes.rn_adv_approvals_work_item_sharing`]; after an upgrade, check what the backfill
  granted, including any View All on `ApprovalWorkItem` [inferred]. The Help says an approver "must have
  access to the record's related object to perform actions"
  [Help: `ind.approvals_share_records_using_triggers`]. Whether a review checks access to `RelatedRecordId`,
  or only access to the work item, is open; if only the work item, View All on `ApprovalWorkItem` would let a
  user approve without Read on the quote [inferred] (the Open below asks whether the second member can
  approve). Two ways to narrow it, both unmeasured: a before-save record-triggered flow on
  `ApprovalWorkItem` that checks `UserRecordAccess` for the running user and `RelatedRecordId` and raises an
  error, which may block the action while leaving the work item visible [inferred]; or routing steps to
  groups whose membership matches the related record's sharing [inferred].
  [Open: a queue with two members, one without Read on the quote, work item Private and no View All; read the
  sharing provider class or measure whether the second member can see and approve the work item, and whether
  a third user with Read on the submission only can see it; confirm Get Records accepts `UserRecordAccess`
  (if not, use an invocable Apex check); then, once the automation check below shows a before-save flow fires
  on an approve, add the flow, repeat as a user holding View All, and repeat through Items to Approve, email
  and Slack to see whether every surface saves through the same path.]
- **Automation on work items:** Apex triggers are allowed on `ApprovalWorkItem` and `ApprovalSubmission`
  [Measured: same]. The 264 Help describes Apex triggers that grant and revoke approver access, with a partial
  after-update `ApprovalWorkItem` trigger skeleton for the revoke side
  [Help: `ind.approvals_share_records_using_triggers`]. Standard fields on approval objects can't be written
  through the sObject APIs, and a trigger's create, update or delete on them fails, while custom fields can
  be updated through the APIs and triggers [Help: `ind.approvals_design_build_activation`] (the dev guide
  lists `update()` for the object [Dev guide: `adv-approvals-capture-fields-on-approvalworkitem`];
  see [SKILL.md](SKILL.md) Quick Rule 5). Whether a record-triggered flow fires on `ApprovalWorkItem`, and
  whether a before-save flow can stamp a custom field on it, are [Open: add a custom text field and an
  active before-save flow on create and update that copies `Status` into it, submit a quote, and check the
  field holds the value; approve one item through `reviewApprovalWorkItem` and one through the Review button
  and check the field changed, and that submission and review both succeed with the flow active; control: the
  same submission with the flow inactive creates work items in Assigned status; repeat with an after-update
  Apex trigger that updates the work item itself].
- **Showing the assignee's name:** a work item is assigned to a user, group or queue
  [Repo: `.cursor/skills/revenue-cloud-data-model/domains/approvals.md`], so `AssignedToId` is probably
  polymorphic [inferred]. A formula probably cannot reach the name, and a screen flow or data table probably
  shows the 18-character id [inferred]. It is probably resolvable in the flow by branching on the id prefix
  (`005` a user, `00G` a group or queue) and running one Get Records on User or Group, or with
  `AssignedTo.Name` in SOQL or invocable Apex [inferred] [Open: describe `ApprovalWorkItem.AssignedToId`
  (`referenceTo`, `relationshipName`); run `SELECT AssignedTo.Name FROM ApprovalWorkItem`; in a screen flow,
  check whether a formula can traverse `AssignedTo`, and what a data table column bound to `AssignedToId`
  shows]. Stamping the resolved name into a custom field is the same before-save stamp as the open check
  above. For reporting only, a report type over quotes, approval
  submissions and work items may expose assigned-to user and group names
  [inferred] [Open: confirm the type and its fields in Reports on a 264 org].

## Delegation

Setup > Approval Settings lists "Advanced Approval Delegation" (Off on a fresh build): "Turning this on
overrides any prior delegation set on the user record." It has no Metadata API field, so turning it on is a
Setup step: a toast confirms, with no dialog, and the audit trail records `approvalsDelegationEnabledOffOn`.
Before, `ApprovalDelegation` was not describable; after, `ApprovalDelegation` and `ApprovalDelegationHistory`
appear, with `DelegatedFromUserId`, `DelegatedToId`, `StartDate`, `EndDate` and `Comments` (createable) and an
`AD-` autonumber name; an admin created one over the API. The toggle stays enabled after saving On, so Setup
offers Off (not exercised). [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build.]

During an active delegation the work item stays assigned to the delegator (`AssignedToId` unchanged, the
delegate's record access on the item created during the delegation reads None), but the delegate can approve
it through `reviewApprovalWorkItem`: run as the delegate, an approve went through, `ReviewedById` became the
delegate, and the chain moved on. That held for an item created during the delegation and one created before
it started. The same user was refused on another reviewer's item with no delegation ("Looks like you don't
have access to review the approval work item record."). The delegate held Run Flows and Read on Approval
Submission only, so the work item page and its Review button weren't tried
[Measured: 2026-11-29, 264, fresh ent-sb0 scratch org]. A delegation start a few minutes in the past was
refused (INVALID_INPUT "Select a start date that's on or after the current date.") and one a couple of
minutes ahead was accepted [Measured: 2026-11-29, 264, fresh ent-sb0 scratch org].
[Open: read the Delegated Approval Work Items list view and delegate emails, and the work item page and
Review button as a delegate who has Read on Approval Work Item; read `UserRecordAccess` for that delegate on
an item created during the delegation].

## Approval screens, notifications and extras

Each bullet carries its own source tag; an untagged-source bullet names the check that would settle it.

- **Request Approval component, comment prefill:** a copied submit screen flow can prefill the Comments box from
  a Text Template, and it goes through `RLM_AA_Submit_Approval`; the template must be plain text, since a rich-text
  template leaks HTML [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]. The standard Request Approval
  component's own properties: [Open: not run].
- **Approval Trace, Work Guide and related lists:** Approval Trace shows a record's work items, Orchestration Work Guide
  shows pending items to assigned users, and Approval Workflow previews the process, each placeable on any record page
  tied to an approval workflow [Help: `ind.approvals_lightning_components`]. The trace's limits and filtered
  work-item related lists on Quote are [Open: open the Quote record page in App Builder on the target org].
- **Alert templates:** a template is mapped to a notification reason through an approval alert content definition
  [Help: `ind.approvals_email_templates`]. What a template renders against and what a failed render sends are
  [Open: unsourced; send one alert with a deliberately broken template and read the email received]. Where to require
  comments is [Open: unsourced; check the step screen flow].
- **First submissions:** Smart and Rule-Based auto-approval never fire on a first submission. For a policy that
  must skip a step on the first pass, stamp a role or flag on the quote in the submit screen flow (it runs as the
  submitter), skip the step with an entry condition, and give the stage an exit that treats "not triggered" as done.
  Inside the orchestration `$User` is Automated Process and `$UserRole` is blank, so a quote formula on the submitter
  fails silently. Submitters, and any test user who stamps the quote, need the RLM user permission set license, or
  the flow faults with "can't edit quotes with the Revenue Lifecycle Management ... application usage assignment"
  [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build].
- **Approval accelerators** (follow-up, auto-escalation) and **mass approval:** [Open: neither is in the 264 Help
  snapshot; search the target org's flow templates and Approval Help for each before promising it].
- **Recall:** the dev guide says recall accepts In Progress and Suspended submissions
  [Dev guide: `actions-obj-recall-approval-submission`]; the measured recall is in Who can act above.

## Design patterns (not run)

- **One-click recall:** a quick action calling `recallApprovalSubmission` [Open: quick action not built].
- **Charge-type dimension:** to approve by one-time versus recurring value, compute a level per charge type in the
  approval data flow and treat it as its own chain ([matrix-modeling.md](matrix-modeling.md) §2) [Open: pattern, not run].
