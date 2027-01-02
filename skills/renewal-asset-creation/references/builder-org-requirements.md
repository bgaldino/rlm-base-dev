# What the Builder Needs on the Org

Sub-file of [SKILL.md](../SKILL.md), steps 2 and 3. Read it before the first build on an org this repository did
not build, and when `build_renewal_buckets.py` stops before it creates anything.

`build_renewal_buckets.py` runs `skills/usage-consumption/scripts/build_quote_to_asset.py` once per asset, so the org has to hold what
that script reads [Repo: skills/renewal-asset-creation/scripts/build_renewal_buckets.py, skills/usage-consumption/scripts/build_quote_to_asset.py]:

- **The product and the accounts are yours to name.** `--skus` defaults to the sample product `QB-DB`;
  `--accounts` and `--selling-model` have no usable default. No sample record is required once you pass them.
- **An Active billing treatment, in the account's currency, whose name contains `Advance`.** The script
  looks for one on every run and stops without it. `Advance` is its own default for `--billing-timing`, and
  this driver does not forward that option, so no flag here changes it: on an org whose treatments are
  named otherwise, run `build_quote_to_asset.py` directly with `--billing-timing`. This is why the skill
  declares the Billing need; that the treatment is Active is applied state.
- **A contact on each account, where billing is set up.** Without a bill-to contact, order activation is refused
  ("Enter the bill to contact") [Measured: 2026-12-31, 264, scratch, one org].
- **Multicurrency.** The script reads and writes `CurrencyIsoCode`, which a single-currency org does not have.
- **A standard price book entry** for each SKU in the account's currency. It reads the standard price book
  and takes no option for another.
- **Dynamic Revenue Orchestrator's order field.** The activation step reads `Order.OrchestrationSbmsStatus`
  in the same anonymous Apex, so on an org without the field it does not get as far as activating.
- **Something that creates the asset.** After activation the script waits for a new asset. On an org this
  repository built, its order flows create it
  [Repo: force-app/main/default/flows/RLM_Submit_Order_on_Activation.flow-meta.xml, RLM_Assetize_Order.flow-meta.xml].
  [Open: run the builder on an org without those flows and record where it ends]
