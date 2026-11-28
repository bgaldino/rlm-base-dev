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
sf data query -o <sf_alias> -q "SELECT ApiName, ProcessType, TriggerType, IsActive FROM FlowDefinitionView WHERE ApiName LIKE '%Billing%'"
sf data query -o <sf_alias> -q "SELECT COUNT(Id) FROM BillingSchedule WHERE ReferenceEntityId = '<order id>'"
```

Expect one active Order to Billing Schedule flow and at least one schedule per billable order item after activation.
A count of zero with an Activated order means read the flow's start criteria first, then the Flow interviews in the
paused or failed list in Setup.

[Open: that a false entry condition on a cloned flow leaves an activated order with no schedules and no error is read
from the flow design, not measured. Settle on a fresh 264 org: clone the flow, add an entry condition an order will
fail, activate an order, and query BillingSchedule and the flow interview list.]

The API alternative, Create Billing Schedules for Orders, does not depend on the flow's entry conditions and is the repair
route for orders that were gated out [Help: ind.billing_setup_clone_order_to_schedule_flow].
