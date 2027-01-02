# Building Usage Assets — Transactional Data for Metered Demos

Read this when you need an **asset that carries usage entitlements**, which is the
precondition for any rating work. Parent skill: [SKILL.md](../SKILL.md).

Usage rating can only run against assets holding entitlement buckets ("wallets"), and
the interesting cases are **backdated** — purchased early enough that a billing period
has actually ended. Producing that by hand takes minutes per account and is easy to
get subtly wrong (a line starting today, a quote in the running user's currency
instead of the account's). `<skill_dir>/scripts/build_quote_to_asset.py` produces it reproducibly.

```bash
python3 "<skill_dir>/scripts/build_quote_to_asset.py" --target-org <sf-alias> \
    --accounts "Infinitech,Kingsbridge Digital" \
    --sku QB-DB --start 2026-06-01 --end 2027-05-31
```

A real run whose arguments parsed exits 0 when every account reaches an asset, 1 otherwise, and 2 when `sf` is missing or
cannot be executed. With the default verification (no `--skip-usage-verify`), an account counts only if its asset has usage
buckets. An asset whose start date, or for a term line its end date, differs from the one asked for also fails its
account. A refused argument exits 2 before any account is processed, and a dry run's exit 0 means only that the plan
printed. Every exit of the three scripts: [Exit codes](orchestration-and-reset.md#exit-codes-of-the-three-scripts).

Every product is keyed on `Product2.StockKeepingUnit`, so set it on any product you use.
`--sku` and `--with-sku` resolve the product by SKU and fail with "No product with SKU …";
`--anchor-sku` and `--link-commitment` match the account's existing asset by its product's SKU.

## Preview a run with `--dry-run`

Add `--dry-run` to the command you mean to run. For each account it prints the writes a real run would attempt, in
order, with `<...>` for a value an earlier write returns, sends none and exits 0. It first makes the existing-asset
check and, with `--binding-target`, the target checks; a failure there is the real run's `FAILED` line and exit 1.

The plan lists what a real run would attempt with these arguments. Steps marked "if ..." depend on what the org holds,
and the plan does not predict a step that the real run skips or refuses because of what the org holds.

An account named twice (names compared without case) is planned once and not counted again: the later entry says that a
real run stops at the existing-asset check if the earlier one builds its asset. With `--allow-existing-asset`, each entry
gets its own plan and count.

- Not checked: the account, price book, product, price book entry, billing treatment and `--anchor-sku` asset. The
  first write's own Apex reads them.
- It does not know the selling model, so the quote line lists the end date, boundary and billing frequency for every
  model.
- Still found only after a write: a malformed `--start` without `--ramp-years` (after the Opportunity; the plan prints
  it as given), `--require-term-end` with a OneTime or Evergreen model (after the Opportunity), `--ramp-years` on a
  product that cannot ramp (line ramp, after the quote), and a `--link-commitment` anchor without an asset (last step).
- `--quantity` is not range-checked.

## Arguments refused before any org call

Each exits 2: an option name that is not written in full; `--target-org` given more than once, blank, or with a control
character; `--timeout` below 1; `--interval` below 0. A real run with `--interval 0` polls without a pause.

## The chain, and why each step uses what it does

| Step | Mechanism | Why not something else |
|------|-----------|------------------------|
| Opportunity | Direct insert mirroring `RLM_QuickQuote` field-for-field | That flow is a **screen** flow, so Apex cannot invoke it — but every automation it relies on is record-triggered, so the same insert fires the same behaviour (including account-currency defaulting) |
| Quote + line | `POST /connect/rev/sales-transaction/actions/place` (Place Sales Transaction) with an object graph | Direct `QuoteLineItem` DML for a TermDefined product must set `BillingFrequency` itself (the platform requires it), and a frequency that differs from the term unit is refused unless the line's BillingTreatment is Active with `CanChangeBillingFrequency = true` ([billing-setup](../../billing-setup/SKILL.md) item 3); Place creates and prices the line and its derived children in one call, and the same treatment rule applies on either route. DML with a matching frequency was not tested here |
| Order | `createOrdersFromQuote` invocable | Same call the Create Order quick action runs via `RLM_CreateOrdersFromQuote` |
| Activation | Draft → Activated status transition | The 264 developer guide documents **no** Connect resource for order activation |

### ⛔ Endpoints that are gone

Older Postman collections still list these; they return `NOT_FOUND` to GET and POST at v68.0
[Measured: 2026-12-27, 264, scratch], as they did at v67.0:

- `/commerce/sales-transactions/actions/place`
- `/commerce/quotes/actions/create-order`
- `/connect/revenue-management/orders/actions/activate`

## Selling model — not product — decides which line fields are legal

| Selling model | `BillingFrequency` | `EndDate` |
|---------------|--------------------|-----------|
| `TermDefined` | **required** | allowed |
| `Evergreen` | **required** | **rejected** |
| `OneTime` | must be null / `MilestonePlan` | **rejected** |

A single product may expose several selling models — `QB-DAT-THPT` has Evergreen, Term
Monthly, and Term Annual — so `--selling-model` picks which `PricebookEntry` to use.
Choosing the wrong one produces a validation error that names the *field*, not the model,
which sends you looking in the wrong place.

Use Place, as the script does: direct `QuoteLineItem` DML gives un-priced, inconsistent lines without the derived
children (`scripts/df_workshop/README.md` → *Why replay, not DML*).

Frequency rules and measured rows: [billing-setup](../../billing-setup/SKILL.md).

⚠ **Type is not unique.** `Term Monthly` and `Term Annual` are both `TermDefined`, so
pass the model **name** to disambiguate. A type matching more than one entry is
rejected outright — pairing a monthly billing frequency with the annual entry is
exactly the silent mismatch this avoids.

## Commitment products: sold separately, linked afterwards

A commitment and its anchor are sold as **separate quotes**, assetized
independently, then tied together through `UsageCmtAssetRelatedObj`:

```bash
python3 "<skill_dir>/scripts/build_quote_to_asset.py" --target-org <alias> --accounts "<acct>" --sku QB-DB-TOKEN
python3 "<skill_dir>/scripts/build_quote_to_asset.py" --target-org <alias> --accounts "<acct>" \
    --sku QB-CMT-TKN-TIER --link-commitment QB-DB-TOKEN
```

**Nothing in the catalog can express this pairing.** `UsagePrdGrantBindingPolicy`
rejects commit products outright — *"Select a Product with the Usage Model Type as
Anchor or Pack"* and *"You can't bind a commitment-based usage product to a target."*

Without the junction the commitment is **inert**: consumption drains the anchor's
grant and rates at the anchor's rate, with no error to tell you the commitment was
ignored.

> Because the junction joins two **Assets**, it is transactional data and can
> **never** live in a design-time SFDMU plan.

Binding a commitment to an existing *asset* at quote time is also rejected
(*"selected the correct usage product for the associated quote or order"*), which is
why `--bind-extra-lines` is off by default.

## Pack products need a binding target

A `UsageModelType = Pack` product draws down against an anchor's wallet and cannot
stand alone — activation fails with *"the usage product is missing a binding
instance"*. Bind it to an anchor asset that already exists on the account:

```bash
python3 "<skill_dir>/scripts/build_quote_to_asset.py" --target-org <alias> --accounts "<acct>" \
    --sku QB-TOKENS-PACK --anchor-sku QB-DB-TOKEN
```

An anchor that is itself bound to the account can't be the pack's target: Place refuses it
[Measured: 2026-12-24, 264, Enterprise scratch]. Use
`--binding-target account` instead of `--anchor-sku` ([binding-targets.md](binding-targets.md)).

## Prerequisites and gotchas

- **Reset the account first**, and the script now enforces it. `Asset` carries no
  lookup back to the Order or Quote it came from, so matching is on **account +
  product** — a pre-existing asset for the same SKU would otherwise satisfy the
  post-activation poll instantly and be verified (or commitment-linked) as though it
  were the new one. A preflight refuses to run; `--allow-existing-asset` proceeds but
  requires a genuinely **new** asset id.
- **`FAILED_ACTIVATION` ("Enter the shipping address associated with the account") has two
  causes.**
  - The account has no shipping address or bill-to contact. Several scratch accounts ship
    that way. The QuantumBit demo accounts (Infinitech, Kingsbridge Digital, Coralbay
    Technologies, Helvetia Cloud, Northlight Systems, Rheintech Solutions, Sakura Systems,
    Global Media) all have both.
  - The account has one, but the order doesn't: an order created from a quote
    (`createOrdersFromQuote`, as the chain above uses, or a graph-built one) doesn't copy the
    account's shipping address. Measured on Infinitech, 2026-08-24 (264, ent-sb0): the account
    had the address, and the order still failed. Copy the account's Shipping address fields onto
    the `Order` before setting `Status = Activated` (Billing isn't gating for these new-sale
    orders; in one measured run, amend/cancel/renew orders on 264 also needed the billing address
    and a bill-to contact, see `rlm-business-apis/references/backdated-asset-lifecycle.md`). The txn harness does
    this (`skills/txn-data-harness/scripts/txn_data_harness/lifecycle.py`). `<skill_dir>/scripts/build_quote_to_asset.py` has no
    address step; whether its path needs one hasn't been verified, given the Infinitech example
    shown above. If activation stops with this message, check the account's
    address first, then the order's Shipping fields.
- **Backdate deliberately.** `--start` must be early enough that a billing period
  ended more than three days ago, or there is nothing for rating to settle.
- ⚠ **A backdated asset got a MONTHLY entitlement bucket for its first period only.**
  Observed on 264 (2026-10-28, `QB-DB-TOKEN` anchor + linked `QB-CMT-TKN-TIER`, start
  2026-06-01): only June's monthly buckets exist (`CompletedRollovers = 0`; the term-length
  and open-ended buckets exist but carry zeros), and identical ×3 usage booked into July
  rated at **full overage** — 52,500 overage tokens against June's 20,500, with neither the
  commitment nor the grant drawn. The platform raises no error; `validateRatedUsage.apex`
  run on the July window FAILS ("Linked commitment not applied"). Demo a drawdown in the
  first period only; for a second period, check for its monthly bucket rather than
  assuming it.
  Why: only the first period's bucket is created with the asset, in the source read. Later buckets come from the
  entitlement refresh (the invocable action, the refresh flow, or the scheduled refresh batch
  job); the platform's scheduled refresh flow template is Draft, and this repo ships no refresh flow, so schedule or run the refresh yourself.
  One run creates every missing past period, up to the entitlement end. The scheduled batch skips
  a Pending entitlement; a grant that doesn't allow renewal is skipped; without a bucket for a period, all usage in it is overage
  [Platform behaviour, traced]. Which of these applied in the observed org is not established.

## Key options

| Option | Purpose |
|--------|---------|
| `--sku` / `--accounts` / `--target-org` | What to sell, to whom, where |
| `--start` / `--end` | Backdating and line period (default start `2026-06-01`) |
| `--selling-model` | Pick the PricebookEntry by model **NAME** (e.g. `Term Monthly`) or TYPE. A type matching several entries is **rejected as ambiguous** rather than guessed |
| `--link-commitment ANCHOR_SKU` | Post-assetization `UsageCmtAssetRelatedObj` link — **required** for a commitment to affect rating |
| `--anchor-sku ANCHOR_SKU` | Bind to an existing anchor asset (a Pack needs this or `--binding-target`) |
| `--binding-target account\|ID` | Bind to the quote's own account, or to a contract or `BindingObjectCustomExt` record id, so assets share one wallet (sharing measured on an account only). Not with `--with-sku` or `--ramp-years`. See [binding-targets.md](binding-targets.md) |
| `--allow-existing-asset` | Proceed when the account already has an asset for the SKU; the poll then requires a **new** asset id |
| `--with-sku SKU` | Additional product on the **same** quote. **Not** for Commit products — those need a separate sale plus `--link-commitment` |
| `--billing-frequency` | Mandatory for TermDefined/Evergreen (default `Monthly`) |
| `--billing-timing` | Substring picking among a currency's BillingTreatments (default `Advance`) |
| `--period-boundary` | Default `Anniversary` |
| `--ramp-years N` / `--ramp-quantities 1,2` | Make the single line a Yearly **line ramp** of N segments (`ramp-deal-create`, then a Place to save it), with a quantity per segment (required; only that form was measured). The product needs `Product2.CanRamp`, and `--start`/`--end` must span N years (checked). See `rlm-business-apis/references/backdated-asset-lifecycle.md` |
| `--ramp-kind group` | With `--ramp-years`: a **group ramp** instead, with one `QuoteLineGroup` per year under a `RampScheduleGroup` (EditGroup, clone, then the parent; any term product). See `ramped-quotes/SKILL.md` |

## Related

- General Quote→Order→**Invoice** demo volume: `skills/txn-data-harness/SKILL.md`
- REST API reference: `skills/rlm-business-apis/SKILL.md`
- What to do once the asset exists: [SKILL.md](../SKILL.md) step 2 onward

## Backdated billing check (`verify_backdated_billing.py`)

`<skill_dir>/scripts/verify_backdated_billing.py` builds a backdated asset with this builder, or takes one with `--asset`, and checks
a change to it through to the invoice. This named variant needs Billing (`billing-license`): it generates and posts invoices.
