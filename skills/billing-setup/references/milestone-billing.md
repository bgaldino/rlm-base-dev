# Milestone Billing for Services

Moved from `SKILL.md`; text unchanged. Milestone billing, including what to decide when a source names no milestones.
An `Mn` tag is a row in [measured-264.md](measured-264.md).

## Milestone billing for services

A milestone treatment has Enable milestone billing (`IsMilestoneBilling`) selected and one
treatment item per milestone; Configure Milestones creates up to 20 at once. Each item is date-based (an offset from the
billing schedule start) or event-based (someone marks it accomplished), and carries a
percentage or a flat amount [Help: `ind.billing_milestone_treatment_and_item_create`]
[Help: `ind.billing_milestone_create`]. Order activation creates a billing milestone plan
from the treatment and links it to the order product's billing schedule. To edit that plan,
set it back to Draft [Help: `ind.billing_milestone_usecase`]. A schedule whose billing term unit is Milestone
Plan, with no plan attached, of category Original (or Amendment with the amend setting on), on a
milestone treatment, gets its plan created at activation from the treatment's items, one for one,
and activated; if a plan with the same reference item exists it is updated rather than duplicated;
you don't author the plan [Platform behaviour, traced]. Activating an order whose service lines carried
`MilestonePlan` and a milestone treatment built one active plan per order item, its reference
amount the line total, with the treatment's items plus a platform remainder item for the
unassigned share; each schedule's billing term unit was Milestone Plan, starting on the order's
start date, with the next billing date at the first date-based item's offset
[Measured: 2026-11-12, 264, scratch]. One org and one treatment. Whether a
one-time line with a milestone treatment and no frequency produces such a schedule is unread.

**Marking an event milestone done.** An event-based plan item waits in Waiting for Milestone
Accomplishment until someone selects Milestone accomplished on it
(`BillingMilestonePlanItem.IsMilestoneAccomplished`, updateable); saving moves it to Ready for
Invoicing, and after activation that field is the only one you can edit on event items [Help:
`ind.billing_milestone_usecase`, `ind.billing_milestone_create`,
`ind.billing_milestone_treatment_and_item_create`] [Dev guide:
`sforce-api-objects-billingmilestoneplanitem`]. The invoice run's target date then decides which
accomplished milestones are invoiced [Help:
`ind.billing_understand_target_date_and_billing_period_count`]. Help names no link from
fulfillment steps to billing milestones [inferred from Help's silence], so a source milestone tied
to a delivery step needs a decided way to be marked: a billing user, or automation such as a
fulfillment AutoTask that sets the field (measured, below). Without one the item stays
waiting (measured, below) and is not invoiced [inferred from Help]. **You can't mark an item
before its billing schedule starts:** the save was refused with "You can accomplish a
milestone only after the billing schedule starts." [Measured: 2026-11-16 and 2026-11-17,
264, scratch, two orgs; future-dated orders]. So on a future-dated order, a mark made when
the delivery step finishes fails, and the item needs another marking point on or after the
start date. A DRO Milestone step completed by
itself with nobody acting [Measured: 2026-11-13, 264, scratch, one org], and Help names no
action it takes [inferred from Help's silence], so don't count on a Milestone step to mark a
billing milestone; each event item needs its own marking point after the step it names
[inferred]. DRO step behavior: [dro-plans](../../dro-plans/references/examples-and-grounding.md). Where an
amendment makes a new milestone plan (dro-plans measured a full new plan on amendment), a marking
flow scoped to the original order may not reach its event items; select plan items by asset or
contract, or have the amendment's own fulfillment mark them [inferred]. Decide who marks an event
already past when the amendment activates [inferred, unmeasured].

**Marking from a fulfillment AutoTask (measured route).** An AutoTask step after the delivery
step, whose autolaunched flow calls an Apex invocable action, marked the step's lines'
milestone items:
- On an order dated today, it marked the next event item of each line the step came from,
  and each moved to Ready for Invoicing [Measured: 2026-11-17, 264, scratch, two orgs].
- From the step to the item: `FulfillmentStepSource` (`StepId` → `SourceLineItemId`, the
  fulfillment line) → `FulfillmentLineSourceRel` (`FulfilmentOrderLineId` →
  `SourceLineItemId`) → `BillingSchedule` (`ReferenceEntityItemId` = the order product,
  `BillingMilestonePlanId` set) → `BillingMilestonePlanItem` (`MilestoneType` Event,
  `IsMilestoneAccomplished` false). Set `IsMilestoneAccomplished` true.
- `FulfillmentLineSourceRel.SourceLineItemId` and `BillingSchedule.ReferenceEntityItemId`
  are polymorphic: keep only `OrderItem` Ids, and read the order product in its own query.
- The action picked the first unaccomplished event item by name, and skipped by name an item
  meant for a later step. Name items so their order is the event order, or map step to item
  in the action [inferred].
- Before the schedule starts the platform refuses the mark (above), so the action compared
  `BillingScheduleStartDate` with today and returned success with "deferred". The step
  completed instead of falling out.
- On a future-dated order nothing was marked, and after the whole plan completed every item
  still read Waiting for Milestone Accomplishment [Measured: 2026-11-18, 264, scratch, one
  org]. A deferred mark needs a later run on or after the start date, by a scheduled job or
  a billing user [inferred].
- Date a test order by the org's local date. An order dated by the UTC date during the org's
  evening started a day later, and every mark deferred [Measured: 2026-11-17, 264, scratch,
  one org].
- An item tied to a **manual** step was left for a person. The build found no automation
  that runs when a `FulfillmentStep` completes, because the object takes no record trigger.
  After every step completed, those items were still waiting [Measured: 2026-11-18, 264,
  scratch, one org]; a describe of `FulfillmentStep` returns `triggerable` false [Measured:
  2026-11-18, 264, scratch]. An AutoTask step that depends on the manual step
  could mark it instead [inferred, not built].
- On an amendment order the action reaches the amendment's own plan, because it starts from
  the order product the step fulfils [inferred from the query; not measured, as the measured
  amendment was future-dated].

**When a source names no milestones,** Revenue Cloud still needs, for each milestone:
- a name;
- date-based or event-based, and for a date, the offset and its unit;
- a percentage or a flat amount;
- for an event milestone, who or what marks it accomplished (above).

Any share left after the items is a remainder item that the platform adds, invoiced with the
final milestone [Help: `ind.billing_milestone_usecase`]. Ask the source's owner for these;
until they answer, list them as open decisions in the plan. Meanwhile build the milestone
route with a placeholder treatment (the repo's example below), assert only that activation creates
the plans, and don't assert amounts or names; don't fall back to one-time billing. The repo's milestone treatment
(four items, 10/20/50/10 percent) is an example, not a default for services
([shipped-billing.md](shipped-billing.md)).

Amendments, renewals and cancellations of milestone-billed assets have their own rules:
by default no new milestone plan is made for amend or renew orders. Turning on *Support
Milestone Plans for Amended Billing Schedules* makes or links one for amendment schedules
(Help says nothing about renewals with it on), and a cancellation cancels the date-based milestones
due on or after the cancellation date (event-based ones once the original order's event
milestone is invoiced and posted). Billing then issues a credit memo for the part not
invoiced [Help: `ind.billing_milestone_amended_renewed_canceled_assets`].
A plan is created from treatment for an amendment schedule only when that setting is on and
the amendment's treatment (or, without one, the original group's) is a milestone treatment; a
preconfigured plan carried on the amendment, which Help says is linked, wasn't traced. A
non-milestone amend treatment gives an ordinary schedule. With the setting off, no plan is made for the
amendment schedule; original schedules aren't gated by it [Platform behaviour, traced].
The repo turns that setting on (`enableMilestoneBillingForAmend`)
[Repo: `unpackaged/post_billing/settings/Billing.settings-meta.xml`].

For amending an asset that has a milestone plan, the same article lists four cases, keyed on
what the amendment carries. It doesn't say which of them hold with the setting off.

| The amendment has | Result |
|---|---|
| A milestone treatment | A new plan based on the amendment, linked to the amendment billing schedule; dates and amounts recalculated from the amendment start date. A quantity increase on a milestone-billed service, with the amendment line carrying the milestone treatment and the setting on, got a new active plan on a Category Amendment schedule from the amendment date [Measured: 2026-11-12, 264, scratch; one org] |
| A non-milestone treatment | A one-time billing schedule and no plan |
| A preconfigured or negotiated milestone plan | That plan, linked to the amendment billing schedule |
| No billing treatment | A new plan from the original billing schedule group's treatment; the original plan isn't reused |

**A service that an amendment adds** (a new product on the amendment, not a change to a
milestone-billed asset) is none of those cases. The amend rule above was read for amendment
schedules; the source read doesn't separate an added product. Whether activating the amendment
order gives such a line a milestone plan, with the setting on or off, hasn't been measured
([measured-264.md](measured-264.md) → Open). Help also documents creating a plan by hand for an
order product or quote line item [Help: `ind.billing_milestone_create`]; whether one made for the
added line links to its billing schedule is part of the same open item. Until it is measured,
record milestone billing for amendment-added services as an open decision in the plan.

## Example: services billed in milestones, none named

**"Services billed in milestones" with no milestones named.** Sell the service on a
one-time selling model and place the line with `BillingFrequency` `MilestonePlan` and the
milestone treatment in `BillingTreatmentId` [Measured: M5]. Leaving the treatment to the
product's policy wasn't placed. Put the milestone names,
types, offsets and shares in the plan as open decisions, and test the plan's milestones
after order activation.
