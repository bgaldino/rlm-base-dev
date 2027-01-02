# Multicurrency build: currency inheritance flows and rate refresh

> Sub-file of `skills/pricing-wiring/SKILL.md`. Why a lookup must pass `CurrencyIsoCode`, and the
> wrong-currency symptoms: [`../../pricing-setup/references/multicurrency.md`](../../pricing-setup/references/multicurrency.md).

## Currency inheritance flows

Two before-save flows show the pattern; their **placement differs by scope**:

| Flow | Lives in | Why |
|------|----------|-----|
| `RLM_Default_AssetRateCard_Currency` | `force-app/main/default/flows/` | Foundational. An `AssetRateCardEntry` whose currency differs from its Asset is *always* wrong; the platform defaults it to USD and never inherits (262, no config remedy). Every multicurrency build needs this. |
| `RLM_Default_Opportunity_Currency` | `unpackaged/post_quantumbit/flows/` | Feature-specific. It **enforces** account currency, so a deliberately cross-currency Opportunity cannot be created while it is active — acceptable for the QB demo, not something to impose on every build. Gated behind the `quantumbit` flag. |

The distinction generalises: a flow that corrects an always-wrong platform default is
foundational; one that removes a legitimate user choice to suit a demo belongs in
that demo's feature bundle.

Offline guard: `python tests/test_qb_multicurrency_data.py`.
Live guard: `cci task run validate_multicurrency_rates`.

## Refreshing exchange rates in the plans

qb/en-US qb-pricing's `CurrencyType.csv` is the rate table for the USD-corporate shapes: q3 and mfg carry
its rate for every currency they share with it, and `check_sfdmu_layering.py` fails when they differ. qb/ja's is
JPY-corporate (USD 0.00663) and is never refreshed: the task leaves it alone and refuses it as `csv_path`, since
the fetched rates are per 1 USD.

1. `cci task run update_currency_rates_csv`. It fetches once and writes the rates of `qb-pricing`, `q3-pricing` (its own
   AED, BRL, INR and SEK included) and `mfg-pricing`, then recalculates every converted amount: prices, costs and
   adjustments, and the usage rates of `qb-rates`. It adds no row to q3 or mfg, and writes either every file or none: a
   currency the service has no rate for stops it.
   - `-o dry_run true` lists the new rates and the changed rows per file, and writes nothing.
   - `-o iso_codes EUR,GBP` fetches only those currencies.
   - `-o fetch false` fetches nothing: edit a rate in qb-pricing's file by hand, then run this to carry it through.
   - `-o csv_path <file>` updates the rates of one file and **no price**, so the two no longer match.
2. Run `python tests/sfdmu/test_currency_prices.py` and `python tests/test_qb_multicurrency_data.py`: every amount in another
   currency must follow the USD amount and the rate. No test reads the rates that documents quote: search the repository
   for each old rate (`git grep -n -F <old rate>`), and recalculate the example amounts beside it and those in the plan READMEs.
   `docs/guides/qb-consumption-demo-scenarios.md` quotes rates rounded, which that search misses.
3. To bring a built org in line, reload the regenerated pricing plans (`CurrencyType` and `PricebookEntry` are
   `Upsert`, so the rows update in place), then refresh the pricing decision tables:
   `cci task run refresh_dt_default_pricing --org <cci_alias>` and
   `cci task run refresh_dt_pricing_discovery --org <cci_alias>` (or `cci flow run
   refresh_all_decision_tables --org <cci_alias>`, which runs both). Pricing reads their snapshots, not
   the entries, so until the refresh the org keeps quoting the old prices. The refresh only queues the
   tables; wait for each one's sync stamp and `RefreshStatus` as `decision-tables` → **Org read-back**
   describes, then run `cci task run check_decision_table_freshness --org
   <cci_alias>`: no pricing table should be Stale (a "Not comparable" table isn't a failure). `cci task run update_currency_rates` changes only the org's
   `CurrencyType` rates (fetched live again, not read from the CSV) and leaves its prices stale; without
   `-o iso_codes` it patches every active non-corporate currency, q3's own included.

   **A reload does not bring new usage rates.** On a built org `insert_qb_rates_data` fails on the changed rows, because an
   Active or Inactive rate card entry accepts only a Status change and a tier adjustment under an Active entry can't be
   edited, so the org keeps the old rates [Measured: 2026-11-02 and 2026-12-14, 264, scratch]. What to do instead is in
   [the `qb-rates` README](../../../datasets/sfdmu/qb/en-US/qb-rates/README.md#reloading-rates-outside-a-full-build--refresh-the-decision-tables).
   After that change, run `refresh_dt_rating` and `refresh_dt_rating_discovery`.

Amounts in a currency follow its rate, so never change one without the other. After adding or changing a USD
row, run `cci task run update_currency_rates_csv -o fetch false`: it recalculates every plan at the rates already in the
files. A new qb row gets its converted rows; a new q3 or mfg row gets none.
