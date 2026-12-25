# Operating and Extending Approvals

Read this when configuring approver steps, delegation, notifications and the approval
screens, or when running day-two questions (who can act, who can see, what an edit in Flow
Builder does to the source). Parent: [advanced-approvals](../SKILL.md). Measured results come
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
  Unanimous results [Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build]: one parent item plus one child per member; the step holds until every child approves; one rejection rejects the step and withdraws the unreviewed siblings (a reject first or last behaves the same). Reassigning the parent or a child is refused ("You can't reassign work items for approval steps that require unanimous approval"). A Resource-type approver holding the group name works with unanimous. The flow input value must be the string "100"; a number is refused at deploy. Without unanimous, reassigning the group item works.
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
  may explain (see the [Delegation](#delegation) Open). A member of the assigned
  group does not need record access to the related record (`RelatedRecordId`): one with Read on both approval objects, no View
  All and no access to the quote saw the group's item in a query and approved it through
  `reviewApprovalWorkItem` [Measured: 2026-12-12, 264.15.3, ent-r0 harness build], and another approved from the
  work item page's Review button [Measured: 2026-12-24, 264, scratch, default Enterprise harness build]. A queue probably behaves the
  same [inferred]. For a rep who is not an approver, access did follow the quote
  ([actions-and-objects.md](actions-and-objects.md#preview-and-access-notes)). Object-level View All Records on `ApprovalWorkItem` bypasses sharing [inferred], so
  check profiles and permission sets for it. The release note links a knowledge article on backfilling work
  item permissions after the 264 upgrade (title only in the snapshot, so the article itself was not read)
  [Help: `release-notes.rn_adv_approvals_work_item_sharing`]; after an upgrade, check what the backfill
  granted, including any View All on `ApprovalWorkItem` [inferred]. The Help says an approver "must have
  access to the record's related object to perform actions"
  [Help: `ind.approvals_share_records_using_triggers`]. Neither review was stopped by missing record access to
  `RelatedRecordId`; the Review button user held object Read on Quote, so a check at object level isn't ruled out. Two ways to narrow it, both unmeasured: a before-save record-triggered flow on
  `ApprovalWorkItem` that checks `UserRecordAccess` for the running user and `RelatedRecordId` and raises an
  error, which may block the action while leaving the work item visible [inferred]; or routing steps to
  groups whose membership matches the related record's sharing [inferred].
  [Open: repeat with a queue, and as a user without object Read on Quote; measure whether a user outside the group with Read
  on the submission only can see the work item; confirm Get Records accepts `UserRecordAccess`
  (if not, use an invocable Apex check); then, once the automation check below shows a before-save flow fires
  on an approve, add the flow, repeat as a user holding View All, and repeat through Items to Approve, email
  and Slack to see whether every surface saves through the same path.]
- **Automation on work items:** Apex triggers are allowed on `ApprovalWorkItem` and `ApprovalSubmission`
  [Measured: 2026-11-26, 264 (USA796), ent-sb0 harness build]. The 264 Help describes Apex triggers that grant and revoke approver access, with a partial
  after-update `ApprovalWorkItem` trigger skeleton for the revoke side
  [Help: `ind.approvals_share_records_using_triggers`]. Standard fields on approval objects can't be written
  through the sObject APIs, and a trigger's create, update or delete on them fails, while custom fields can
  be updated through the APIs and triggers [Help: `ind.approvals_design_build_activation`] (the dev guide
  lists `update()` for the object [Dev guide: `adv-approvals-capture-fields-on-approvalworkitem`];
  see [limitations.md](limitations.md) → Open questions). Fill a custom field **before save only**: a
  before-save Apex trigger and a before-save record-triggered flow each filled one on submit and on reassign,
  and submission and approval still succeeded. An after-insert trigger that ran `update` on the work item made
  the submission fail, for a custom field too. Never set the standard `Comments` field before save: it is not
  refused, and it overwrote the reviewer's comment [Measured: 2026-12-11, 264.15.2, ent-r0 harness build].
  [Open: approve from the Review button with the before-save flow active and check the field and the review;
  repeat with an after-update Apex trigger that updates the work item itself.]
- **Showing the assignee's name:** a work item is assigned to a user, group or queue
  [Repo: `skills/revenue-cloud-data-model/references/domains/approvals.md`], so `AssignedToId` is probably
  polymorphic [inferred]. A formula probably cannot reach the name, and a screen flow or data table probably
  shows the 18-character id [inferred]. It is probably resolvable in the flow by branching on the id prefix
  (`005` a user, `00G` a group or queue) and running one Get Records on User or Group, or with
  `AssignedTo.Name` in SOQL or invocable Apex [inferred] [Open: describe `ApprovalWorkItem.AssignedToId`
  (`referenceTo`, `relationshipName`); run `SELECT AssignedTo.Name FROM ApprovalWorkItem`; in a screen flow,
  check whether a formula can traverse `AssignedTo`, and what a data table column bound to `AssignedToId`
  shows]. Stamping the resolved name into a custom field is the same before-save stamp as measured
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
  tied to an approval workflow [Help: `ind.approvals_lightning_components`].
- **Approval Trace (the product component) is fixed.** [Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build, browser run] On the Quote Approvals tab it shows Name (the work item auto-number), Status, Reviewed By, Assigned To, Approval Chain Name, Comments and Reviewed Date, with no builder properties, no condition column, no grouping by chain and no submission column; rounds mix in one flat table. Rows are 30 px and the Comments column is 175 px with `nowrap` and clip, so a long comment shows one line (the work item page shows it in full). Column widths are not persisted and could not be dragged in an automated run. The step label lands in `ApprovalConditionName`, which the trace omits; naming chains is the only naming that reaches it. Another component called "Approval Trace" exists in the ITSM area; check the AG Grid trace with the Chain Name column is the one on the page before diagnosing.
- **Custom replacement pattern** [Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build, browser run]: an LWC that runs the trace's own GraphQL query (`uiapi`, `ApprovalWorkItem` where `ApprovalSubmission.RelatedRecordId` equals the record id), no Apex, and renders a `lightning-datatable`. Set `wrapText` on long columns for full comments. To keep user-resized widths, save them from the resize event only when `isUserTriggered` is true: the load-time fit event fires with false and must not overwrite the saved width. A per-chain progress view groups by `ApprovalChainName` over the InProgress submission; steps not yet reached have no work item, so a future-step view needs Preview or a design-time step list. Related lists on Quote: [actions-and-objects.md](actions-and-objects.md) → Preview and access notes.

- **Alert templates:** a template is mapped to a notification reason through an approval alert content
  definition [Help: `ind.approvals_email_templates`]. The entity-match and one-template rules are in
  [limitations.md](limitations.md) → Email and alerts; a template with no step applies to every step that
  lacks its own [Help: `ind.approvals_email_notification_behavior`]. A custom template renders with the target
  record and the recipient only; the approval work item is not passed, so a custom email cannot merge a link
  to it [Platform behaviour, traced]. A lookup by quote alone cannot tell which of several open items
  triggered the email [inferred]. A recipient-keyed lookup may narrow it to the right item [Open: build one
  and send alerts from two parallel steps]. A template with an Apex controller is not applied unless the
  Automated Process user has access to the class [Help: `ind.approvals_email_notification_behavior`]. A custom
  template on a group or queue step may also fall back silently to the default email when the render fails for
  another reason [Open: with class access granted, send one alert with a deliberately broken template, and one
  from a non-unanimous group step with a custom template, and read the emails received]. With "Require
  unanimous approval" on, each member also gets a work item of their own, alongside the group item (see All
  must approve above), so the recipient is a user; whether the custom template then renders for a member's
  item is [Open: send the alert from a unanimous group step and read a member's email].
- **Comments:** comments are not marked required on the review action
  [Dev guide: `actions-obj-review-approval-work-item`] and are optional on the override action
  [Help: `ind.approvals_core_actions_override_approval_work_item`], so email, Slack and API decisions need
  none [inferred]; an email reply captures a comment only from its second line
  [Help: `ind.approvals_email_notification_behavior`]. The submit flow's
  Comments field and the reviewer flow's Decision Comments are `isRequired` false and can be set to true
  [Repo: `unpackaged/post_approvals/flows/RLM_Quote_Approval_Comments.flow-meta.xml`] [Repo:
  `unpackaged/post_approvals/flows/RLM_AA_Evaluate_Approval_Request.flow-meta.xml`]. A step's
  screen flow shows only in the Orchestration Work Guide: Review on the work item page, or in the Approvals app,
  opens the standard window, where an item was approved with no comment typed [Measured: 2026-12-14, 264.15.3, ent-r1 harness build]. So the
  reviewer flow's setting alone does not make comments mandatory. [Open: approve one item
  through `reviewApprovalWorkItem` with no `comments`, one by email reply with only the keyword line, and one
  from Slack with no comment, and confirm all three are accepted.]
- **Slack channel per step:** a step whose approver type is Group or Queue can post its notification to a
  Slack channel instead of to the group or queue members. Turn on Send Approval Notification to Slack Channel
  and give the channel ID. A private channel needs the Salesforce app added to it [Help:
  `ind.approvals_slack_channel_notifications`]. Channel notifications exist only in Advanced Approvals, and a
  group or queue with no active members sends none [Help: `ind.approvals_slack_considerations`]. Unanimous and
  percentage group steps ignore the channel setting [Platform behaviour, traced]; that they send direct
  messages instead is [inferred]. Whether the ID can come from a flow resource or a record field is [Open: set
  it from a record field and check the post]. Nothing creates a channel per chain, so create it yourself or
  from a flow [inferred].
- **Slack and email have org-wide switches; one submission-level flag turns both off:** the Slack toggles,
  Notify Approvers in Slack and Notify Submitters in Slack on a 264 org ([limitations.md](limitations.md)),
  "Notify Reviewers on Slack" and "Notify Submitters on Slack" in the Help, are in Setup > Approval Settings,
  not on a workflow [Help: `ind.approvals_turn_on_slack_notifs`], so they apply to every workflow. Email also
  needs the Advanced Approval settings Send Approval Work Item Assignment Emails and Send Approval Submission
  Status Email Notifications [Help: `ind.approvals_email_notification_behavior`]; for the rest see
  [limitations.md](limitations.md) → Email and alerts. At submission the flow-level `SendNoApproverEmails`
  value [Repo: `unpackaged/post_approvals/flows/RLM_Quote_Smart_Approval.flow-meta.xml`] is copied onto
  `ApprovalSubmission.DoesSendApprovalEmail` (the flag is its negation), and that one flag gates email and
  Slack together [Platform behaviour, traced], so a per-workflow Slack-only switch does not exist. How the
  step's "Don't send approver notifications" checkbox ([limitations.md](limitations.md) → Email and alerts)
  feeds that input is [Open: set the step checkbox both ways and read `DoesSendApprovalEmail` on the
  submission].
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
