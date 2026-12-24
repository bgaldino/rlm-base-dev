# Rate Management — Setup, Permissions, Limits and Arithmetic

Read this when enabling Rate Management, assigning its permissions, sizing a design against the limits, checking a
simulated rate by hand, or choosing between base and negotiated rates. Moved from [SKILL.md](../SKILL.md) unchanged.
Labels are those of [SKILL.md](../SKILL.md): `[Help: ind.<id>]`, `[Repo: path]`, `[Measured: ...]`, `[inferred]`.

Rate Management is one of five Usage Management capabilities (usage modeling, rate management,
usage selling, consumption management, wallets) [Help: ind.um_usage_management].

## Setup

Order [Help: ind.rm_rate_management_setup]:

1. Enable Usage Management, then Rate Management (Setup, Usage Management Settings;
   needs Customize Application) [Help: ind.rm_enable_rate_management,
   ind.um_enable_usage_management].
2. Enable Rating Waterfall; optionally enable waterfall persistence (Rate Management
   Admin) [Help: ind.rm_enable_rating_waterfall_persistence].
3. Create price book rate cards, rate cards and entries.
4. Clone a rating procedure; simulate; activate.
5. Clone and configure a rating discovery procedure.
6. Set up record sharing so runtime users can read the designers' data
   [Help: ind.rm_rate_management_setup].

Permissions [Help: ind.rm_rate_management_psls, ind.rm_key_roles_in_rate_management]:

| Permission set license | Gives | Personas |
|------------------------|-------|----------|
| Rate Management Design Time | CRUD on design-time objects | Admin, Design Time User |
| Rate Management Run Time | Read runtime data, call the APIs | Manager, Run Time User |

Building rating procedures also needs context definition and decision table access, and
cloning a discovery procedure needs Pricing Discovery as well
[Help: ind.rm_prereqs_to_build_rating_procedures,
ind.rm_clone_the_default_rating_discovery_procedure]. Rate Management is not supported
on mobile, and Rate Management objects can't create records in Data Cloud
[Help: ind.rm_rate_mngmnt_limits]. Repo permission sets:
`docs/references/revenue-cloud-permissions.md`.

## Limits worth knowing [Help: ind.rm_rate_mngmnt_limits]

| Item | Default |
|------|---------|
| Rate card entries | 1,200 |
| Adjustment records on tier entries | 3,000 |
| Rating elements per procedure | 70 (max 100) |
| Active decision tables, rating procedures | 50 |
| Active decision tables, rating discovery | 40 |
| Procedure / element run time | 10,000 ms / 5,000 ms |

Quotes and orders cap at 200 lines, 200 line item rate card entries and 800 line item
rate adjustments [Help: ind.um_usage_management_limits].

## Worked tier and volume arithmetic

Tier arithmetic per Help [Help: ind.rm_element_tier_based_rate_discount]: at a unit
rate of 0.50, no discount for the first 10 units, 10% for the next 50 and 20% for the
last 40 gives 5.00 + 22.50 + 16.00 = 43.50. Volume: a 25% discount on 150 units once
100 or more are consumed over the grant [Help: ind.rm_element_volume_based_rate_discount].

## Base rate or negotiated rate card

Base rate vs negotiated rate card: Help's Negotiable procedure uses asset-level lookup
tables to check whether a rate was negotiated, and falls back to the base rate when not
[Help: ind.rm_element_negotiated_base_rate]. Choose Negotiable only when per-asset or
per-binding-target rates are a requirement; the Negotiable procedure needs more lookup
tables and Transaction Management
[Help: ind.rm_prereqs_to_build_rating_procedures]. How the negotiated rate
is captured at quote time is not measured here.
