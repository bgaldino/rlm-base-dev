# Order to Billing Schedule flow: entry conditions can gate billing

Read this when an activated order has no billing schedules, when billing must be skipped for some orders, or before
cloning the flow. Setup of policies and treatments is in `SKILL.md`; how schedules are created at activation is in
[`billing-operations`](../billing-operations/SKILL.md). Source tags are defined in
`.cursor/skills/skill-authoring/SKILL.md`.

## What the flow does

- Activating an order starts two flows, Order to Asset and Order to Billing Schedule; the second creates a billing
  schedule group and billing schedules from the order items [Help: ind.billing_setup_clone_order_to_schedule_flow].
- The shipped flow is a record-triggered after-save flow on Order. It enters only when the order status is Activated and
  the orchestration status is Submitted, then checks that the billing app is assigned (an `AppUsageAssignment` for
  Revenue Lifecycle Management) and calls the action that creates billing schedules from the billing transaction
  [Measured: 2026-11-28, 264, fresh scratch org; read from the deployed flow definition].
- Save a copy to customise, name it with Custom in the name, activate it, and keep **one** active flow: two active
  flows create duplicate schedules for the same order [Help: ind.billing_setup_clone_order_to_schedule_flow].

## Why this matters

Any entry condition you add to the flow is a billing gate. An order that fails the condition activates, creates assets,
and never gets a billing schedule, with no error [inferred: record-triggered flows skip silently when their entry
criteria are false]. Typical gates a project adds: an order type, a custom checkbox, an account segment, or a status
value that differs from the shipped one. A renamed status or an order that reaches Activated through a path that leaves
the orchestration status empty has the same effect.

## Check it

```bash
sf data query -o <sf_alias> -q "SELECT ApiName, ProcessType, TriggerType, IsActive FROM FlowDefinitionView WHERE ApiName = 'RLM_Order_to_Billing_Schedule_Flow'"
sf data query -o <sf_alias> -q "SELECT COUNT(Id) FROM BillingSchedule WHERE ReferenceEntityId = '<order id>'"
```

Expect one active Order to Billing Schedule flow and at least one schedule per billable order item after activation.
A count of zero with an Activated order means read the flow's start criteria first, then the Flow interviews in the
paused or failed list in Setup.

Measured: an order placed directly (no quote) and then activated by setting its status, with no
`AppUsageAssignment` on the order, ended Activated with no billing schedule and no asset source, and no error; the
same product through the quote path (the order gets its assignment) produced one schedule
[Measured: 2026-11-28, 264, scratch]. The harness contract records the same silent no-op
[Repo: scripts/txn_data_harness/docs/contracts-sales-txn-order.md]. The org's shipped flow is
`RLM_Order_to_Billing_Schedule_Flow`, active, record-triggered after save.

[Open: which entry condition caused it (the missing assignment or the orchestration status) was not isolated, and a
custom entry condition on a cloned flow was not tried. Settle on a 264 org: place a direct order, create its
`RevenueLifecycleManagement` assignment before activating, and compare; then clone the flow with a condition the order
fails.]

The API alternative, Create Billing Schedules for Orders, does not depend on the flow's entry conditions and is the repair
route for orders that were gated out [Help: ind.billing_setup_clone_order_to_schedule_flow].
