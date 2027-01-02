# Auto-Renew Template: What It Passes and What Happened

Sub-file of [SKILL.md](../SKILL.md), step 4. Read it before you enable, copy or demo the auto-renew flow template, when a
renewal must cover less than a full term (a one-month extension), and when an auto-renewed order stays Draft.

## What the auto-renew template passes

It sends `initiateRenewal` only the asset ids and the output type
[Platform behaviour, traced], so it renews for a full term: a copy renewed a 12-month asset for 12 more months. For a one-month
extension, pass both `renewStartDate` (the day after the asset's end) and `renewEndDate`; an end date alone was refused
("Enter a renewal term start date"). A copy that did so created a one-month order; once the bill-to contact and addresses were set on it
by hand and it was activated (next section), the asset ran one month longer. In a flow
formula `DATETIMEVALUE(TEXT(date))` gave null, and with null dates the action renewed for the full term;
`DATETIMEVALUE(TEXT(date) & " 00:00:00")` worked [Measured: 2026-12-11, 264.15.2, ent-r0 harness build].

## Before you enable auto-renew

**Auto-renew template.** It renews for a full term [Platform behaviour, traced]. In a billing org its renewal order does
not activate without the account's billing and shipping address and a bill-to contact, and the template's own activation
step still faulted [Measured: 2026-12-15, 264.15.3, ent-r1 harness build]. Before enabling
auto-renew, verify the configured default workflow user and its InitiateRenewal API permission set [Help].

## Auto-renew template, measured

Scheduled copies of the auto-renew template selected only assets whose quote line
carried the auto-renew flag and created one Draft renewal order each (an unflagged control got none). In a billing org
that order does not activate on its own: activation is refused without the account's billing and shipping address and a
bill-to contact, so the flow needs a step that stamps them after the renewal action, and in the measured org the
template's own activation step still faulted, so a separate pass set the order Activated. Activation then produced the
renewed state period and a "Change / Renewals" action. In this run the scheduled copy ran as the user who deployed it, so
it did not exercise the auto-renew prerequisite that the default workflow user has the InitiateRenewal API permission set
[Help: `ind.qocal_flow_templates_automate_renewal_opportunity_creation_and_asset_renewal`]. Before enabling auto-renew,
verify the configured default workflow user and that permission set [Measured: 2026-12-15, 264.15.3, ent-r1 harness build].
