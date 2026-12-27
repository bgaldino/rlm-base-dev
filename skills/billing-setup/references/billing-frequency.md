# Billing Frequency — Rules in Full

Read this before placing lines whose billing frequency differs from the pricing term, before billing a one-time charge
periodically or by milestone, when a line is refused for its frequency, or when
a source requires notice before an until-cancelled line stops. Moved from [SKILL.md](../SKILL.md)
unchanged (its body keeps these rules in short form); "item" and "Quick Rule" numbers are that file's Quick Rules. `Mn` tags are rows in
[measured-264.md](measured-264.md).

## Quick Rule 2 in full

**Set the frequency on every Term Defined and Evergreen line you place through the API.**
Place Sales Transaction with configuration Skip refused a Term Defined line without one rather than default it
from the selling model [Measured: M1]; with Force or System configuration it derived Annual from an Annual
selling model [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]
(`../../rlm-business-apis/references/measured-api-recipes.md`). The configurator's pricing step fills
the frequency only for a Months (Monthly) or Annual (Annual) term unit; other units get
no automatic value, so set it explicitly [Platform behaviour, traced]. Whether Skip skips that
step is not traced. A frequency that matches the pricing term (Monthly on a Months model, Annual on an
Annual model) needed no billing treatment on the line, in an org where every treatment had
Change Billing Frequency selected [Measured: M2]; item 3 gives the traced rule for when a
treatment is required. The repo's data-plan README reports that with the flag off on the
product's treatments a Term Defined line whose frequency differs from the pricing term
can't be created by any route [Repo: `datasets/sfdmu/qb/en-US/qb-billing/README.md`].

## Quick Rule 3 in full

**A frequency that differs from the pricing term needs a billing treatment on the line.**
Changing a Term Defined Annual line to Monthly was refused until the line had one
[Measured: M3]. Help also requires that treatment to have Change Billing Frequency
(`CanChangeBillingFrequency`) selected [Help: `ind.billing_change_billing_pricing_frequencies`]. The flag
defaults to false [Dev guide: `sforce-api-objects-billingtreatment`].
The complete rule: a treatment on the quote or order line is required only when the
line's frequency differs from the pricing term unit of its selling model (Annual on a Months
model); a frequency equal to the term unit, or a milestone plan, needs none for this check
(milestone billing still needs a milestone treatment, item 4). When one is required it
must be Active and have Change Billing Frequency selected, or the line is refused; the
check reads the line's own treatment and does not fall back to the billing
policy. The check is skipped when Billing is not enabled in the org [Platform behaviour,
traced]. Item 2's caveat (a matching frequency needed no treatment) is the equal-frequency half
of this rule. Other docs link to [SKILL.md](../SKILL.md#quick-rules) item 3 instead of restating it.

## Quick Rule 4 in full

**One-time lines take no frequency, or Milestone Plan (API value `MilestonePlan`).**
Monthly on a one-time line was refused, Milestone Plan with a milestone treatment was
accepted, and Milestone Plan on a Term Defined line was refused [Measured: M4–M6]. Bill services in milestones on a one-time selling model.
A source that bills a one-time charge periodically is an owner decision, not a field
fix. Options: Milestone Plan with a milestone treatment (accepted on a one-time line, above) and
one date-based milestone per instalment [Help: `ind.billing_milestone_treatment_and_item_create`],
periodic invoicing that way unmeasured;
or sell it on a recurring selling model with a term equal to the number of instalments
[inferred, not measured]. Don't force a recurring frequency onto the one-time line.
On bundle components placed with configuration method Force and configuration rules on, Place stored the
frequency blank and kept the treatment, with success; read the frequency back [Measured: M11].
The save check explains the refusals, not the drop: Milestone Plan is legal only on One-Time
lines, and a treatment with a blank frequency is accepted. Why Place blanked the frequency on a
component is not established [Platform behaviour, traced in part]. Skip kept it on a standalone line (M5). To keep it on
components, place first, then send a second Place PATCH of the component lines with
configuration Skip, `BillingFrequency` `MilestonePlan` and the milestone `BillingTreatmentId`:
both were kept, no price moved, the frequency and the milestone treatment were on the order
products after `createOrdersFromQuote` (`OrderItem.BillingFrequency2` `MilestonePlan`,
`OrderItem.BillingTreatmentId`) and activation built one plan per line
[Measured: 2026-11-12, 264, scratch]. One org and one bundle; the cause of the
drop stays open. Read the frequency back after each Place.

## Billing frequency

A line's frequency is one of Weekly, Monthly, Quarterly, Semi-Annual, Annual or Milestone
Plan; the API values match the labels except `MilestonePlan` [Measured: M9]. On a new sale it is chosen on the quote line or the order product
[Help: `ind.billing_change_billing_pricing_frequencies`].

| Selling model | Frequency the API accepted | Billing treatment on the line |
|---|---|---|
| Term Defined, Evergreen | Required under configuration Skip (the refusal names both; run on Term Defined, M1); under Force or System the API derives it on a Term Defined Annual line [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]; the pricing term's own cadence (two models run) | Not needed, with the flag on every treatment [Measured: M2] |
| Term Defined, Evergreen | A different cadence | Needed (run on Term Defined, M3), with Change Billing Frequency (Help) |
| One Time | Blank, or `MilestonePlan` with a milestone treatment on the line (not kept in M11: bundle components placed with configuration Force, rules on) | Optional with a blank frequency [Measured: M2, M5] |

`MilestonePlan` on an Evergreen line wasn't tested (the save check refuses it on Term Defined and Evergreen lines).

The save check, as read, skips a blank frequency on insert and refuses a blank only when a
saved line's frequency is changed and the result is blank; it applies only when billing is enabled. M1 refused a new Term
Defined line with a blank frequency anyway; that is measured and the source read doesn't explain it.
A save error on a line can hide the rule message. On the synchronous path, a refused line save is
what comes back, and configuration messages from that call aren't written as error logs (traced in
part; the asynchronous path wasn't traced), so read the response rather than the error log
[Platform behaviour, traced in part]. Amend, renew and cancel lines have further rules not read.

- **Combining periods:** `BillingTerm` bills several frequency units as one period, for
  example Monthly with a term of 3. It defaults to 1 [Help: `ind.billing_multiple_term_billing`]
  [Measured: M7]. That article calls the field Billing Term Unit; its API name is
  `BillingTerm` [Measured: M9].
- **Period alignment:** `PeriodBoundary`, `PeriodBoundaryDay` and `PeriodBoundaryStartMonth`
  anchor the periods (anniversary, calendar, a fixed day or start month). Not every
  combination is valid for every frequency [Help: `ind.billing_field_combination_requirements`].
  A Term Defined line placed without `PeriodBoundary` was refused [Measured: M1].
- **Rounding:** an Evergreen line priced yearly and billed monthly can bill a few cents
  less over the year ($100 a year billed as 12 × $8.33) [Help: `ind.billing_frequency_change_flow_impact`].
- **Later changes:** on an active subscription, only a zero-quantity field amendment changes
  the frequency, never a renewal or cancellation, and Weekly can't change to or from another
  frequency [Help: `ind.billing_frequency_change_flow_impact`]. The API steps are in
  `rlm-business-apis` → `backdated-asset-lifecycle.md`.

## Notice periods on until-cancelled lines

**Notice periods on until-cancelled lines.** The 264 Help snapshot names no notice-period
setting for billing or cancellation: its only notice terms are collections reminders and
contract-document key terms, neither of which gates a cancellation. A source that requires
notice before an until-cancelled line stops needs a decision, not a setting. Options:
a validation on cancellation quotes comparing the cancellation date with the notice
window, or a process rule outside the product. Record which, and the window's start
(request date or quote date) [inferred, not measured].
