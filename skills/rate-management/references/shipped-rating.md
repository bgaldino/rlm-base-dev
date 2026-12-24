# Rate Management — What This Repo Ships and Refreshes

Read this before loading or reusing the repo's rate data, procedures or contexts, or to see what a build or an order
activation refreshes. Moved from [SKILL.md](../SKILL.md) unchanged. Labels are those of [SKILL.md](../SKILL.md): `[Help: ind.<id>]`, `[Repo: path]`, `[Measured: ...]`, `[inferred]`.

## What this repo ships

Snapshot; discover with `rg -n -i "rate.?card|rating" cumulusci.yml` and `ls datasets/sfdmu`.

| Piece | Where |
|-------|-------|
| Rate card, entry, tier, price book rate card data | `datasets/sfdmu/qb/en-US/qb-rates`, `datasets/sfdmu/q3/en-US/q3-rates` (`insert_qb_rates_data`, `insert_q3_rates_data`) |
| Attribute rate card | `qb-rates` also loads an Attribute-type card with no price book rate card [Repo: datasets/sfdmu/qb/en-US/qb-rates/RateCard.csv, PriceBookRateCard.csv]. Help says Usage Selling and Consumption Management does not support attribute-based rate cards (Quick Rule 8); do not build on it |
| Usage resources and PURs, policies and grants | `qb-rating`, `qb-rating-entitlements` (and `q3-` equivalents) |
| Flow | `prepare_rating`: load, `activate_rating_records`, `activate_rates` (REST; the Apex DML path failed on Release 262 [Repo: tasks/rlm_activate_rates.py]). Every step needs `rating`; the rates load and both activations also need `rates`; loads need `refresh` off and `qb` on; the q3 loads need `q3` too and run after the qb ones [Repo: cumulusci.yml] |
| Procedures | `RLM_DefaultRatingProcedure`, `Negotiable_Rating_Procedure`, `RLM_DefaultRatingDiscoveryProcedure` (see `expression-sets`) |
| Revenue Settings | `configure_revenue_settings` sets the usage rating discovery procedure |
| Extended context | `extend_context_rate_management` and `extend_context_rating_discovery`, both only when `rating` is on |

## Decision table refresh in this repo

In this repo the lists are `dt_rating_decision_tables` and
`dt_rating_discovery_decision_tables` in `cumulusci.yml`. Edits to rate card setup data
(cards, entries, tiers) have no runtime refresh. Order activation queues a refresh of only
the tables named in `RLM_Platform_Event_CreateAssetOrderEvent_Stamp_Asset_Renewal_Info`: the
asset and binding-object tables and `Commitment_based_Rate_Adjustment` (see
[usage-consumption](../../usage-consumption/references/orchestration-and-reset.md#a-commitment-rate-that-is-not-live)). The flow's start element sets
`flowRunAsUser` TriggeringUser [Repo]. It ran as the activating user, and its refreshes ran for a
non-admin [Measured: 2026-11-18, 264, scratch, one org] ([decision-tables](../../decision-tables/SKILL.md) rule 1). At build
time the `refresh_all_decision_tables` flow (run by
`prepare_rlm_org`) refreshes the listed tables via `refresh_dt_rating` and
`refresh_dt_rating_discovery` when the `rating` flag is on (the flow runs
`refresh_dt_asset` first, but all eight of that task's tables are also in the rating list);
`prepare_rating` itself does not. After that, use the
Decision Table Manager's stale-only refresh, and confirm it as in **Org read-back** in SKILL.md. See
[`decision-tables`](../../decision-tables/SKILL.md) (`RateCardEntry` feeds
several tables; refresh after adding a rate).

## Attribute-based rate cards

Help's create article lists only Base and Tier; its limits article says attribute-based cards are not supported in Usage
Selling and Consumption Management; this repo loads one (see the table above) [Help: ind.rm_create_a_rate_card,
ind.rm_rate_mngmnt_limits], [Repo: datasets/sfdmu/qb/en-US/qb-rates/RateCard.csv].
