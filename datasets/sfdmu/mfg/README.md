# Manufacturing (mfg) SFDMU data plans

Eleven SFDMU v5 plans under `en-US/` for a manufacturing demo catalog, "Badger Equipment". The set has to load
**without** the qb plans, so it carries its own currencies, price book rows, legal entity, tax, billing and accounts.

> **Not wired into `cumulusci.yml` yet.** No CCI task, flow or feature flag loads these plans. They have to be
> loaded by hand, in the order below, after what each one needs. Plans 1 to 5 were loaded this way into 264 scratch
> orgs without qb data on 2026-12-24, and the loaded fields were read back. Plans 6 to 10 have not been loaded.
>
> To load one, give a qb load task this plan's folder, for example
> `cci task run insert_quantumbit_pcm_data -o pathtoexportjson datasets/sfdmu/mfg/en-US/mfg-pcm --org <cci_alias>`.

**Do not load these plans into an org that holds the qb or q3 data yet.** One org is meant to be able to hold both, but
the shared records are not reconciled. Both sides write some of the same records with
different values (currency rates, tax and accounting records, fulfillment steps), so the later load changes the
earlier one's data, or fails: the platform rejects a second ledger account with the same code.
`python scripts/ai/check_sfdmu_layering.py --list` prints every conflict.

## Plans and load order

Objects, operations, keys and record counts are in each plan's README.

| Order | Plan | What it loads | Needs first |
|---|---|---|---|
| 1 | [`mfg-pcm`](en-US/mfg-pcm/README.md) | Products, classifications, attributes, selling models, bundles, catalogs and categories | The static resources its README names, or product images do not resolve. The platform already has a `Default Proration Policy`, so expect that one row to be rejected as a duplicate; `LoadSFDMUData` then reports a failure unless `ignore_row_errors_for` lists it, as the qb and q3 tasks do |
| 2 | [`mfg-pricing`](en-US/mfg-pricing/README.md) | Currencies, standard price book, prices, volume and attribute adjustments, costs | `mfg-pcm` |
| 3 | [`mfg-tax`](en-US/mfg-tax/README.md) | US legal entity, tax policy and treatment; products' tax policy | `mfg-pcm`, and the tax engine from `create_tax_engine`: this plan sends only the engine's name and status, not the provider and credential a new one requires. That task needs the named credential `RLM_MockTax` (`unpackaged/post_integrations/`) and the Apex class `RLM_MockTaxAdapter` (`unpackaged/pre/4_tax/`) |
| 4 | [`mfg-billing`](en-US/mfg-billing/README.md) | Accounting periods, payment terms, billing policies and treatments, accounts and posting rules; products' billing policy | `mfg-pcm`, and `mfg-tax` for the legal entity, which this plan only looks up. The numbering policies and Billing Settings (below) also need the billing context (`extend_context_billing`), then `deploy_post_billing` |
| 5 | [`mfg-dro`](en-US/mfg-dro/README.md) | Fulfillment workspaces, steps, dependencies and product decomposition rules | `mfg-pcm`; the flows its steps name, two of which ship only in `unpackaged/post_manufacturing/flows_and_actions/`; the four integration providers in `unpackaged/post_integrations/`. Its CSVs hold the placeholder `__DRO_ASSIGNED_TO_USER__`, which only `LoadSFDMUData` with `dynamic_assigned_to_user: true` replaces, so a plain `sf sfdmu run` leaves those steps without a user. After the load, run `update_product_fulfillment_decomp_rules`: it saves the decomposition rules again, which is meant to give each its rule set (in the 2026-12-24 test `ExecuteOnRuleId` was still empty on all six rules after the task; not investigated). The task also corrects `SourceIdentifier`, which the CSV fills with product ids of the org the data came from: a first load stores this org's ids instead, but a reload writes the CSV's until the rules are saved again (264, 2026-12-24) |
| 6 | [`mfg-constraints-p`](en-US/mfg-constraints-p/README.md), [`mfg-constraints-prc`](en-US/mfg-constraints-prc/README.md) | Which products and bundle components the `GeneratorSet` constraint model covers | **Use the model import instead** ([`datasets/constraints/`](../../constraints/README.md), `mfg/genSet`), which finds components by product and position. `mfg-constraints-prc` names them by the source org's auto-numbers, which another org does not share |
| 7 | [`mfg-guidedselling`](en-US/mfg-guidedselling/README.md) | Assessment questions and the guided selling OmniScript's records | The five OmniScripts it refers to. This repository ships only `ProductGuidedSelection_Integration_English_1` (`unpackaged/post_guidedselling/`). Three of its lookups are known not to resolve (`KNOWN_UNRESOLVED_LOOKUPS` in `scripts/ai/check_sfdmu_layering.py`), so some links stay empty |
| 8 | [`mfg-rebates`](en-US/mfg-rebates/README.md) | Rebate programs, members, types and payout periods | Rebate Management turned on, and a loading user who holds its permission set (without it the rebate objects are not visible). It also looks up the calculation job `Aggregate_by_Member_Rebates`, which this repository does not ship |
| 9 | [`mfg-aaf`](en-US/mfg-aaf/README.md) | Account forecast partners and facts | `mfg-pcm`, `mfg-rebates` (the `Acme` account), and Advanced Account Forecasting turned on. It only looks up its four accounts, and `Acme` is the only one an mfg plan creates. It also needs the forecast set `CategoryForecastSet` and three custom fields on the forecast fact, which this repository does not ship |
| 10 | [`mfg-configflow`](en-US/mfg-configflow/README.md) | The 3D configurator flow and the product classification that uses it | `mfg-pcm`, and the flow `RenderDraw_Product_Configurator_Flow`, which this repository does not ship |

## Names the billing setup looks up

`deploy_billing_id_settings` finds its records by name or account code: the billing treatment
`Billing Treatment - USA - Advance`, the legal entity `Default Legal Entity - US`, the tax treatment `Default Tax Policy`
and accounts 1100, 4600, 4610, 8500 and 8510. Billing treatments load as Draft, so run
`activate_billing_records` first. A missing or inactive record fails that deploy, so don't rename them.
Payment terms load as Draft too. This deploy does not read them, but a build runs `activate_default_payment_term` just
before `activate_billing_records`, so do the same.
`tests/test_mfg_billing_names.py` checks every looked-up record against these plans.

`mfg-billing/SequencePolicies.json` holds the US invoice and credit memo numbering policies, in the format
`create_sequence_policies` reads. SFDMU does not load it, and no task points at it yet: pass `-o plan_dir datasets/sfdmu/mfg/en-US/mfg-billing`.

## What the set leaves out

- **Billing outside the US.** There is one legal entity, with US billing and tax treatments. 24 of the 344 price book
  entries are in other currencies; billing an order in one of them is not covered.
- **Usage.** No product has a usage model, and there is no rating or rates plan.

## Reloading

Loading a plan twice is safe only where every object matches existing records and overwrites nothing that a later step set.
`mfg-pcm`, `mfg-pricing`, `mfg-tax` and `mfg-billing` are: loaded again, they kept the same records and Ids, and `mfg-billing`
left activated treatments Active. `mfg-dro` kept its records and Ids too, but is safe only if you run
`update_product_fulfillment_decomp_rules` after every load, because a reload overwrites what that task corrects (see plan 5 above).
All of this was measured on 264 on 2026-12-24.

A reload sends each plan's values again, so a field you changed goes back to the plan's value where the platform allows it. That
includes prices, costs, ledger accounts, posting rules and the accounting periods' `Open` status. The exceptions:

- **Changed key:** if you changed a field of a record's key, such as a volume tier's discount, lower bound or start date, the record no
  longer matches, and the plan sends its own again.
- **Tax and billing setup:** the tax engine, tax and billing policies, treatments, treatment items and payment terms are created once.
  Later loads update only policies, treatments and treatment items that are still Draft.
- **Records of your own:** none is deleted. `mfg-pricing` matches entries of the standard price book only, so prices in your own price
  books stay as they are.
- **Fallout and jeopardy rules:** `mfg-dro` matches them on `Name`, an auto-number, as `qb-dro` does. In an org that already had such
  rules, or had numbered some and deleted them, a load can overwrite one of yours or add its own again. That case has not been run.

The others are not safe to reload, or have not been tried:

- `mfg-configflow` inserts its `ProductConfigurationFlow` without matching, so a second load adds a duplicate or is rejected.
- `mfg-constraints-p` and `mfg-constraints-prc` match on a key that many of their rows share (135 keys for 231 rows, 36 for
  230), so a reload cannot match each row to its own record.
- `mfg-aaf` deletes every forecast partner and forecast fact in the org before each load.
