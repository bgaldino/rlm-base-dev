# Billing Treatment Selection

Read this when an order product gets a treatment you did not expect, before changing `RLM_BillingScheduleGroupService`, when the Create Billing Schedule Group modal refuses a
charge or picks a treatment you did not expect, or to keep some order items out of billing. Moved from [SKILL.md](../SKILL.md#billing-policies-and-treatments)
unchanged; "this model" is the policy and treatment model described there.

## How an order product gets its treatment

How an order product gets its treatment, when it doesn't have one
already [Help: `ind.billing_treatment_resolution`]:

| Policy's Billing Treatment Selection | Treatment assigned |
|---|---|
| Default or Manual | The policy's default treatment |
| Legal Entity | The treatment whose legal entity matches the order product's (or the org default legal entity); otherwise the policy's default |
| (product has no policy) | The org's default billing treatment; with none, the billing calculation fails |

## The Create Billing Schedule Group modal

The Billing UI's Create Billing Schedule Group modal picks its treatment from this model
[Repo: `unpackaged/post_billing_ui/classes/RLM_BillingScheduleGroupService.cls`]; it
considers the active, non-milestone, billable treatments of the chosen legal entity in the
charge's currency, oldest first, counting only their active items typed Advance or Arrears
(a None-type item is ignored; several items of one timing are fine). A recurring charge
takes the first treatment whose items all bill in the chosen timing; one with items in both
timings is ambiguous and skipped (when it is the only match, the refusal says it has items
in both timings and must be split). A one-time charge offers no timing (one sent is
ignored), so ambiguity does not apply, but a treatment is still sent (with none sent the
platform picked a treatment of the legal entity in another currency, a JPY one for a EUR
charge [Measured: 2026-11-26, 264, scratch]): the first Advance-only treatment, else the
first Arrears-only one, else (last, since what the platform bills for it on a one-time
charge is unmeasured) the first with both timings. A legal entity with no such treatment,
including one whose treatments are all in another currency, is refused before the action
with a message naming the currency and entity (and the timing, for a recurring charge); a
charge currency that is not an active `CurrencyType` of the org, or a legal entity that is
not active and visible to the user, is refused first, before any treatment lookup. The read
filters on the charge currency and is capped at 1000 items, oldest first; a read that runs
past the cap drops the last treatment when it may be cut short, and if nothing then fits the
refusal says the lookup was cut off rather than that no treatment exists (a one-time charge
also refuses a cut-off read whose choice is not Advance-only, since an Advance-only
treatment may lie past the cap). Sharing cannot hide a treatment (its organization-wide
default is public, its items controlled by it [Measured: 2026-11-26, 264, scratch]), so
"none" means none exists.

## Several items on one treatment

Help describes a non-milestone treatment with one **treatment
item**, which holds the Billing Type (Advance, Arrears, None) [Help:
`ind.billing_policies_and_treatments_create`]; the platform also accepts several items on
one: a Percentage item and a Remainder item activate together (in
`RLM_BillingScheduleGroupServiceTest`) [Measured: 2026-11-26, 264, scratch].

## Excluding order items from billing

**Exclude From Billing = Yes** on a treatment skips billing schedules and invoices for the
order items that carry it, without holding up the rest of the order. Switch it back, or give
the item a billable treatment, and reprocess the order when they are ready
[Help: `ind.billing_policies_and_treatments`].
