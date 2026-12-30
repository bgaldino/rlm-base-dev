# Order to Billing Schedule flow: entry conditions can gate billing

Read this when an activated order has no billing schedules, when billing must be skipped for some orders, or before
cloning the flow. Setup of policies and treatments is in `SKILL.md`; how schedules are created at activation is in
[`billing-operations`](../../billing-operations/SKILL.md). Source tags are defined in
`skills/skill-authoring/SKILL.md`.

## What the flow does

- Activating an order starts two flows, Order to Asset and Order to Billing Schedule; the second creates a billing
  schedule group and billing schedules from the order items [Help: ind.billing_setup_clone_order_to_schedule_flow].
- The shipped flow is a record-triggered after-save flow on Order, run on update. Its start filters are
  `StatusCode` equal to Activated and `OrchestrationSbmsStatus` equal to Submitted, and it requires the record to
  have changed to meet them [Repo: unpackaged/post_billing/flows/RLM_Order_to_Billing_Schedule_Flow.flow-meta.xml].
- After the start, an asynchronous path (after commit) looks up the order's `AppUsageAssignment`. The flow continues
  only when its `AppUsageType` is `RevenueLifecycleManagement`, and then calls the action that creates billing
  schedules from the billing transaction; otherwise it does nothing
  [Repo: unpackaged/post_billing/flows/RLM_Order_to_Billing_Schedule_Flow.flow-meta.xml]. The assignment check is that
  Decision, not an entry condition.
- Save a copy to customise, name it with Custom in the name, activate it, and keep **one** active flow: two active
  flows create duplicate schedules for the same order [Help: ind.billing_setup_clone_order_to_schedule_flow].

## Why this matters

Any entry condition you add to the flow is a billing gate. An order that fails the condition activates, creates assets,
and is expected never to get a billing schedule, with no error (not measured; see the [Open] below). Typical gates a project adds: an order type, a custom checkbox, an account segment, or a status
value that differs from the shipped one. A renamed status or an order that reaches Activated through a path that leaves
the orchestration status empty would have the same effect [inferred].

## Check it

```bash
sf data query -o <sf_alias> -q "SELECT ApiName, Label, ProcessType, TriggerType, TriggerObjectOrEventLabel, IsActive FROM FlowDefinitionView WHERE IsActive = true AND TriggerType = 'RecordAfterSave'"
sf data query -o <sf_alias> -q "SELECT Status, COUNT(Id) FROM BillingSchedule WHERE ReferenceEntityId = '<order id>' GROUP BY Status"
```

The first query lists every active record-after-save flow, with no label filter because a clone may be renamed with only "Custom"; read the rows whose `TriggerObjectOrEventLabel` is Order and that are billing-schedule flows: one row is expected, and a cloned Custom flow shows here too, so two rows mean duplicate schedules. The `FlowDefinitionView` fields are named in [Help: ind.billing_invoice_run_sync_process].
The second returns the order's schedules by status (`BillingSchedule.ReferenceEntityId` points at the order
[Repo: skills/revenue-cloud-data-model/references/cross-domain-relationships.md]), so an invoiced or milestone-waiting order still shows rows. The schedules appear once the flow's asynchronous
after-commit path has finished, so a read right after activation can show nothing on a healthy order: wait and query again
[Repo: unpackaged/post_billing/flows/RLM_Order_to_Billing_Schedule_Flow.flow-meta.xml]. No rows at all is the signal.
No rows with an Activated order: check the order's `AppUsageAssignment` and its assets first (the measured
cause below), then the flow's start criteria, then the Flow interviews in the paused or failed list in Setup.

Measured: an order placed directly (no quote) and then activated by setting its status, with no
`AppUsageAssignment` on the order, ended Activated with no billing schedule and no asset source, and no error; the
same product through the quote path (the order gets its assignment) produced one schedule
[Measured: 2026-11-28, 264, scratch]. The harness contract attributes the no-op to the missing assignment row
[Repo: skills/txn-data-harness/references/contracts-sales-txn-order.md]. By that contract the missing assignment stops the
whole activation pipeline (assets and billing schedules alike). The flow's Decision is a second, billing-only check on
the same assignment row
[Repo: unpackaged/post_billing/flows/RLM_Order_to_Billing_Schedule_Flow.flow-meta.xml].

[Open: a custom entry condition on a cloned flow was not tried. Settle on a 264 org: clone the flow with a start
condition the order fails, activate an order and confirm that no billing schedule is created and no error is raised.]

Create Billing Schedules for Orders generates schedules from orders through the API, so using it to repair orders the
flow skipped is [inferred]. Its prerequisite is the context definition and context mapping chosen on the Billing
settings page, or a custom procedure plan definition with process type Billing
[Help: ind.billing_setup_clone_order_to_schedule_flow].
