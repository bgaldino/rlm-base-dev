# Manufacturing (mfg) SFDMU data plans

Ten SFDMU v5 plans under `en-US/` for a manufacturing demo catalog, "Badger Equipment". The set has to load
**without** the qb plans, so it carries its own currencies, price book rows, legal entity, tax, billing and accounts.

**The `mfg` flag loads plans 1 to 5** (off by default; [what it adds, step by step](../../../docs/guides/prepare-rlm-org-build-guide.md#manufacturing-data)).
With `dro` on it needs `mfg_core`. `ent-badger`, a [build harness profile](../../../docs/guides/build-harness.md#profiles), builds it without the qb data and loads `mfg-rebates`, `mfg-aaf` and `mfg-guidedselling-products` too. To load one plan into an org, run its task:
`insert_mfg_pcm_data`, `insert_mfg_pricing_data`, `insert_mfg_tax_data`, `insert_mfg_billing_data` or `insert_mfg_dro_data`, in that order, after what each one needs.
The `mfg_rebates` flag (off by default; it needs `mfg_core` and `analytics`) loads plan 7, with `insert_mfg_rebates_data`.
The `mfg_aaf` flag, also off by default, loads plan 8 (`insert_mfg_aaf_data`); it needs `mfg` and `mfg_core`.
The `mfg_guidedselling` flag, off by default too, loads plan 10 (`insert_mfg_guidedselling_products_data`); it needs `mfg`, `guidedselling` and `index_and_search`.
No task loads the others: plan 9 has not been loaded, and plan 6 loads nothing. The constraint models are not data plans:
a build with `mfg` and `constraints_data` imports them from [`datasets/constraints/mfg/`](../../constraints/README.md) (step 24).

**Beside the qb data.** One org can hold both sets. They write some of the same records: currencies, the standard price book and
its cost book, price adjustment schedules, the US legal entity, tax and billing setup, ledger accounts. On those, plans 1 to 5 send
qb's own values or only create what is missing. Loaded twice into an org with qb data, they changed none of qb's values except the
six filtered ledger rules (264, 2026-12-25). `mfg-billing` sets those Inactive for both sets, so run the ledger step after it.
q3 was then loaded into the same org, and these plans twice more: no value of q3's or qb's changed, except the same six rules.
In one build of a new org with all three sets (264, 2026-12-25), the values of these plans and of qb's five matching plans
were the same as after adding these plans to a finished qb org. A build runs the ledger step itself.

**Load qb first where you can:** a build does, and that order has been run most. The other order works too: it was run once, with
manufacturing's billing records already Active, and the shared values and the record Ids came out as planned (264, 2026-12-25).
An org loaded that way with an older `qb-billing` has 12 billing treatments with no billing policy, Advance and Arrears for the
six regions other than the US; today's plan sets it (264, 2026-12-26). To find them, run
`cci task run validate_billing_structure --org <cci_alias>`. On a treatment that is still Draft, loading qb's billing data again sets the
policy. On an Active one, set `Billing Policy - Advance` or `Billing Policy - Arrears` by hand; the platform accepts that (tried on one).

After qb's billing load, run the ledger step, because that load sets the six ledger rules Inactive too.

`python scripts/ai/check_sfdmu_layering.py --list` prints any field on which two sets differ.

`mfg-dro` was also loaded beside the qb data, and no qb value changed. With the manufacturing core in the org, every row
loaded: twice on a finished qb org, and once in the build of a new one. On an org without it, two loads each ended in an error with
two rejected rows: the step `Create Service Contract`, because the core's flow it names was missing, and that step's dependency on
`Work Order Completed`. The other rows loaded, also `Create Work Order`, whose flow was missing too. On the finished org, an order for
a qb product on an account with no earlier orders got the same fulfillment steps as before the load (264, 2026-12-25).
Since then, a load into an org without the named credential `RLM` leaves out
[two steps and one dependency](en-US/mfg-dro/README.md#steps-that-need-a-named-credential).

## Plans and load order

Objects, operations, keys and record counts are in each plan's README.

| Order | Plan | What it loads | Needs first |
|---|---|---|---|
| 1 | [`mfg-pcm`](en-US/mfg-pcm/README.md) | Products, classifications, attributes, selling models, bundles, catalogs and categories | The static resources its README names, or product images do not resolve. The platform already has a `Default Proration Policy`, so expect that one row to be rejected as a duplicate; the load task allows that one, as the qb and q3 tasks do |
| 2 | [`mfg-pricing`](en-US/mfg-pricing/README.md) | Currencies, standard price book, prices, volume and attribute adjustments, costs | `mfg-pcm` |
| 3 | [`mfg-tax`](en-US/mfg-tax/README.md) | US legal entity, tax policy and treatment; products' tax policy | `mfg-pcm`, and the tax engine from `create_tax_engine`: this plan sends only the engine's name and status, not the provider and credential a new one requires. That task needs the named credential `RLM_MockTax` (`unpackaged/post_integrations/`) and the Apex class `RLM_MockTaxAdapter` (`unpackaged/pre/4_tax/`) |
| 4 | [`mfg-billing`](en-US/mfg-billing/README.md) | Accounting periods, payment terms, billing policies and treatments, accounts and posting rules; products' billing policy | `mfg-pcm`, and `mfg-tax` for the legal entity, which this plan only looks up. After every load, [run the ledger step](en-US/mfg-billing/README.md#ledger-rules). The numbering policies and Billing Settings (below) also need the billing context (`extend_context_billing`), then `deploy_post_billing` |
| 5 | [`mfg-dro`](en-US/mfg-dro/README.md) | Fulfillment workspaces, steps, dependencies and product decomposition rules | `mfg-pcm`; the flows its steps name, two of which ship only in `unpackaged/post_manufacturing/flows_and_actions/`; the four integration providers in `unpackaged/post_integrations/`. Its CSVs hold the placeholder `__DRO_ASSIGNED_TO_USER__`, which only the load task replaces, so a plain `sf sfdmu run` leaves those steps without a user. After a load by hand, run `refresh_dt_dro` ([why, and one more case](en-US/mfg-dro/README.md#after-a-load)) |
| 6 | [`mfg-guidedselling`](en-US/mfg-guidedselling/README.md) | Nothing today. It keeps eight links between guided selling questions and script steps, excluded from the load | Nothing. The questions and the two scripts are metadata, in [`unpackaged/post_manufacturing_guidedselling/`](../../../unpackaged/post_manufacturing_guidedselling/README.md), whose deploy creates a link for each of its own eight questions. [The plan README](en-US/mfg-guidedselling/README.md) says why the rows are not needed |
| 7 | [`mfg-rebates`](en-US/mfg-rebates/README.md) | Rebate programs, members, types and payout periods | Rebate Management turned on, and a loading user who holds its permission set (without it the rebate objects are not visible); `mfg_core` does both. It also looks up the calculation job `RLM_MFG_Aggregate_by_Member_Rebates`, which `deploy_post_manufacturing_rebates` deploys. It holds no transactions, so the program has [no calculated rebates](../../../unpackaged/post_manufacturing_rebates/README.md#calculate-rebates-for-the-sample-program) after a load |
| 8 | [`mfg-aaf`](en-US/mfg-aaf/README.md) | Account forecast partners and facts | `mfg-pcm`, `mfg_core`, and the metadata in [`unpackaged/post_manufacturing_aaf/`](../../../unpackaged/post_manufacturing_aaf/README.md). It creates the account `Acme` if the org has none. It looks up the org's fiscal periods by label: its 200 facts use twenty quarters, [moved at load](en-US/mfg-aaf/README.md#the-quarters-move-at-load) around the current one |
| 9 | [`mfg-configflow`](en-US/mfg-configflow/README.md) | The 3D configurator flow and the product classification that uses it | `mfg-pcm`, and the flow `RenderDraw_Product_Configurator_Flow`, which this repository does not ship |
| 10 | [`mfg-guidedselling-products`](en-US/mfg-guidedselling-products/README.md) | The guided selling answers that 2 generators and 25 chemicals fit, in eight fields | `mfg-pcm`, and the fields and permission set in [`unpackaged/post_manufacturing_guidedselling/`](../../../unpackaged/post_manufacturing_guidedselling/README.md) |

## Names the billing setup looks up

`deploy_billing_id_settings` finds its records by name or account code: the billing treatment
`Billing Treatment - USA - Advance`, the legal entity `Default Legal Entity - US`, the tax treatment `Default Tax Policy`
and accounts 1100, 4600, 4610, 8500 and 8510. Billing treatments load as Draft, so run
`activate_billing_records` first. A missing or inactive record fails that deploy, so don't rename them.
Payment terms load as Draft too. This deploy does not read them, but a build runs `activate_default_payment_term`, then
`validate_billing_structure`, before `activate_billing_records`, so do the same.
[The billing plan's README](en-US/mfg-billing/README.md#what-an-org-needs) says what else the billing data needs.
`tests/test_mfg_billing_names.py` checks every looked-up record against these plans.

`mfg-billing/SequencePolicies.json` holds the US invoice and credit memo numbering policies, in the format
`create_sequence_policies` reads. SFDMU does not load it. With `mfg` on, `prepare_billing` runs that task on it; by hand, pass `-o plan_dir datasets/sfdmu/mfg/en-US/mfg-billing`.

## What the set leaves out

- **Billing outside the US.** There is one legal entity, with US billing and tax treatments. 24 of the 344 price book
  entries are in other currencies; billing an order in one of them is not covered.
- **Usage.** No product has a usage model, and there is no rating or rates plan.
- **Payment retries.** There are no payment retry rules; `qb-billing` has one set of six.

## Reloading

Eight plans have an idempotency test, which loads the plan twice and fails when the second load adds records: `test_mfg_pcm_idempotency`,
`test_mfg_pricing_idempotency`, `test_mfg_tax_idempotency`, `test_mfg_billing_idempotency`, `test_mfg_dro_idempotency`,
`test_mfg_rebates_idempotency`, `test_mfg_guidedselling_products_idempotency` and `test_mfg_aaf_idempotency`. `mfg-guidedselling-products` only
updates products, so its test can find rejected rows but never added records.
`run_mfg_idempotency_tests` runs them in that order. Run it only on an org that already holds the data, with the flags that org was built
with: with a plan's flags off it skips the tax, billing, fulfillment, rebates, guided selling or forecast test and still passes. The tests write to the org, as any reload
does, and all but the last compare record counts only, not values. The forecast's test compares every value the plan sends, and every Id and quarter:
[its README](en-US/mfg-aaf/README.md#reloading).
The billing test sets the six filtered posting rules Inactive, as every load of `mfg-billing` does. The flow then runs `activate_ledger_rule_filters`,
which sets them Active again. If you run that test on its own, or it fails in the flow, run that task by hand.
After the tests, run `refresh_dt_dro`, and `rebuild_search_index` if the org has a search index, as after any load of `mfg-dro` and
`mfg-guidedselling-products` by hand.

Loading a plan twice is safe only where every object matches existing records and overwrites nothing that a later step set.
`mfg-pcm`, `mfg-pricing`, `mfg-tax`, `mfg-billing`, `mfg-dro`, `mfg-aaf`, `mfg-rebates` and `mfg-guidedselling-products` are: loaded again, they kept the same records and Ids, and
`mfg-billing` left activated treatments Active (264, 2026-12-24; `mfg-aaf` and `mfg-rebates` 2026-12-25, `mfg-guidedselling-products` 2026-12-26). If an earlier version of `mfg-dro` was loaded more than once into the
org, run `update_product_fulfillment_decomp_rules` once ([why](en-US/mfg-dro/README.md#after-a-load)).

A reload sends each plan's values again, so a field you changed goes back to the plan's value where the platform allows it. That
includes prices, costs, currency rates, ledger accounts, posting rules and the accounting periods' `Open` status, and it sets the six filtered
posting rules Inactive again. The exceptions:

- **Changed key:** if you changed a field of a record's key, such as a volume tier's discount, lower bound or start date, the record no
  longer matches, and the plan sends its own again.
- **Tax and billing setup:** the legal entity, tax engine, tax and billing policies, treatments, treatment items and payment terms are
  created once. Later loads update only policies, treatments and treatment items that are still Draft.
- **Units of measure** are created once, so a reload never changes one.
- **Pricing teardown:** `delete_quantumbit_pricing_data` and `delete_q3_pricing_data` delete the prices of every data set, these too. Run
  `insert_mfg_pricing_data` after the other pricing loads.
- **Records of your own:** a load deletes none. `mfg-pricing` matches entries of the standard price book only, so prices in your own price
  books stay as they are.
- **Fallout and jeopardy rules:** `mfg-dro` matches them on `Name`, an auto-number, as `qb-dro` does. In an org that already had such
  rules, or had numbered some and deleted them, a load can overwrite one of yours or add its own again. That case has not been run.

**If the org holds a version of these plans from before 2026-12-25,** change two codes before the next load, and check the rest after it:

- **Two codes changed.** The product category `Warranty` is now `MFG-WARRANTY`, and the component group `Accessories` is now
  `FESBA-ACCESSORIES`, because q3 uses the old codes in capitals. Change both codes in the org before the load, and the records are
  matched and keep their Ids. Otherwise the load adds a second category and a second group with the same names, and the old ones stay.
- **The cost book is now `Standard Cost Book`,** as in qb. The load creates it with its 314 costs, makes it the default and links it to
  the standard price book. `MFG Cost Books` stays with its own 314 costs, no longer the default (264, 2026-12-25).
- **Values that are now qb's:** the currency rates and the prices of `SUB` that follow them, the start date of the three price
  adjustment schedules, and in `mfg-dro` the fallout rule's retries and the usage type of every step and step group. The platform
  accepted that last change on steps that already have dependencies (264, 2026-12-26; [usage type](en-US/mfg-dro/README.md#usage-type)).
- **Records created once keep their old values.** For the billing treatments that matters:
  [set one field by hand](en-US/mfg-billing/README.md#billing-frequency).
- **If that version was loaded over qb data,** it set the company name of the US legal entity and cleared the class and description of
  the unit `EACH`. These plans leave both records alone, so reload `qb-pcm` and `qb-tax`, which write them on every load.

The others are not safe to reload, or have not been tried:

- `mfg-configflow` inserts its `ProductConfigurationFlow` without matching, so a second load adds a duplicate or is rejected.

## Extracting

Only `mfg-aaf` has an extract task, `extract_mfg_aaf_data` ([its README](en-US/mfg-aaf/README.md#extracting)). For the other plans that load
data, give an extract task of another plan the plan's folder. It reads the org and writes files only:

```bash
cci task run extract_qb_pricing_data --org <org> -o pathtoexportjson datasets/sfdmu/mfg/en-US/mfg-billing -o referenceplandir none
```

The files are in `datasets/sfdmu/extractions/mfg-billing/<timestamp>/`. Its `processed/` folder has them with the plan's columns, and with the tax and
billing policies, treatments and treatment items set to Draft, as the plan has them.

**Keep `referenceplandir none`.** Without it the files get the columns of the qb plan of the same name. `mfg-billing` then loses the `Status` of its
legal entity, and `mfg-guidedselling-products` all its guided selling fields.

**The files are not ready to load or to copy into the plan.** Correct them by hand first:

- **Rows of other data sets.** An extract does not filter by data set. It holds every record that the plan's queries find in the org: the qb and q3 ones, and your
  own. Remove the rows that are not the plan's. Do not use `copy_to_plan`, which writes them all into the plan.
- **Values set after the load.** The plan's own rows come out with the values they have in the org. In `mfg-billing` the six filtered posting rules
  come out Active, and the plan loads them Inactive on purpose. The payment terms come out Active too, one of them as the default, and
  the plan has them as Draft with no default.
- **Records shared with qb.** These plans leave some records as they find them, so in an org that also holds the qb data they come out with qb's values: the company
  name of the US legal entity in `mfg-tax`, and the description of the unit `EACH` in `mfg-pcm`. Keep the plan's values.
- **Cleared fields.** Where the plan has `#N/A`, which clears the field on load, the extract has an empty cell, which leaves it alone. Put `#N/A` back.
- **Fields that your user cannot read.** A field that the org lacks, or that your user has no access to, comes out as an empty column, and the task does not say so. If a column
  is empty in every row and the plan has values in it, do not copy it. Extract `mfg-guidedselling-products` as a user who has the permission set
  `RLM_MFG_Guided_Selling`.
- **The assigned user.** In `mfg-dro` the steps come out with the name of the user they are assigned to, and `User.csv` with every user of the org. Put
  `__DRO_ASSIGNED_TO_USER__` back in the steps, and keep the plan's own `User.csv`. Never commit the names.
- **The later passes.** For `mfg-tax` and `mfg-billing` the task also writes `processed/objectset_source/`. Do not use those files; keep the plan's own.
  They hold the extra rows too, and the tax and billing policies there have lost their default treatment.

To see the rows that differ, compare each of the other files with the plan's. The `sed` leaves out the `#N/A` difference:

```bash
diff <(sed 's|#N/A||g' datasets/sfdmu/mfg/en-US/mfg-billing/PaymentTerm.csv | sort) <(sort datasets/sfdmu/extractions/mfg-billing/<timestamp>/processed/PaymentTerm.csv)
```

- Lines with `>` are in the extract only: a row of another data set, a row of your own, or the org's version of a row of the plan.
- Lines with `<` are in the plan only: the plan's version of a row that differs, or a row that the org does not have.
- A product description that has line breaks shows as several lines.
- The workspace items of `mfg-dro` differ in their number (`FWI-…`), which each org gives them. An object with no records in the org has no file.

**Measured** on scratch orgs that held the qb and mfg data (264, 2026-12-26): `mfg-pcm`, `mfg-pricing`, `mfg-tax`, `mfg-billing`, `mfg-dro` and
`mfg-guidedselling-products` came out with every record of their files, and with the plan's values except as listed above. About two rows in three were not
the plan's. The guided selling answers matched where the user could read the fields, and came out empty where the user could not.

**Not shown:** `mfg-rebates` and `mfg-configflow`, because the org they were tried on had no rebate programs and no flow assignments to extract. No extract of a
manufacturing plan has been loaded back into an org.
