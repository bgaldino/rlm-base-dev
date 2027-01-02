# QuantumBit Consumption Demo Scenarios

Every consumption permutation QuantumBit can demonstrate, what to sell, what to
record, and the exact number that must come out. **Scenarios 1–8 were verified
live**: the arithmetic is what the platform actually produced, not what the design
intends [Measured: 2026-12-27, 264, Enterprise scratch, one org; first run on 262].
All eight ran together, with usage booked into the month before and one `orchestrate`
command, which exited `0` after about 15 minutes. **Scenario 9 is not supported**: the
platform doesn't process quantity or spend commitments, so there is no arithmetic
to demo. **Scenario 10 was verified live** on 2026-12-24, on a fresh 264 Enterprise scratch org.

> **Working with a coding agent?** Use the [usage-consumption](../../skills/usage-consumption/SKILL.md) skill. Each skill's "Needs" line says what its
> steps ask of your setup, and [setup-tiers](../../skills/setup-tiers/SKILL.md) checks what
> yours has.

Ground records in `docs/enablement/master/qb-scenario-reference.md`. Design-time
data lives in `datasets/sfdmu/qb/en-US/{qb-rating,qb-rates}` — their READMEs carry
the platform rules referenced here.

---

## Before anything else: three rules that silently produce zeroes

These are not tips. Break any one and the demo shows nothing, with no error
anywhere to tell you why.

### 1. Order is `build asset → record usage → orchestrate`, per period

`Create Empty Summaries` runs at assetization and seeds a `UsageSummary` per
resource per accumulation period. A journal is absorbed only while its period's
summary is still open (`New` or `UsageSummaryInProgress`). Once the period reaches
`RatableSummaryComplete` / `LiableSummaryComplete` **it never reopens**, and a
journal arriving afterwards stays `Pending` forever — never aggregated, never
rated, no error. The rated summary just reads `TierQuantity 0, TotalAmount 0`.

**A run closes every period that ended more than about three days ago, with or without
usage** [Measured: 2026-12-25 to 2026-12-28, 264, one Developer shape scratch org, one resource rated daily].
The daily run does the same.
One monthly period closed the same way: it ended on 26 December, took usage recorded after a
run, and closed with the daily run of 30 December [Measured: 2026-12-28 to 2026-12-30, 264, one
Developer shape scratch org, one asset, the default period boundary].
So a period past its wait gets one attempt per account: a run closes it with whatever was
recorded by then, which is nothing if you orchestrate before consuming. The periods still open, the current one and one inside its wait, take
usage but can't settle yet. For a settled result now, [reset the account](usage-consumption-runbook.md#step-5--reset) (admins only) and rebuild the asset, or use a fresh account.

### 2. Book usage into a PAST period

Drawdown and final rating only settle when a period **completes** and its wait, about
three days, is over. So use a period that ended more than three days ago. The current
billing period stays open indefinitely, so usage booked into it sits at
`InProgress` with buckets untouched — which reads as "full discount, no drawdown"
and is not a result you can trust.

### 3. Orchestration takes time: wait for the jobs

Rating is asynchronous: one run starts the whole chain of jobs, but it returns long before they
have summarised the journals and rated them. Wait for the jobs, and start another run only if journals
are still `Pending` when none is running. `python skills/usage-consumption/scripts/qb_usage.py orchestrate --target-org <alias>` waits for them. In a loop of
your own, a pending count that does not fall is not the end: the journals clear only when a job
that takes minutes is nearly done, so also check that no `BatchJob` is running
([how long it waits](usage-consumption-runbook.md#how-long-it-waits)).

Then assert with `scripts/apex/validateRatedUsage.apex`, which checks all three of
the above plus the drawdown order.

---

## How consumption actually draws down

Established live, and every demo number depends on it:

| | |
|---|---|
| **Commitment drains first** | With a commitment linked and balance remaining, the anchor grant is untouched. A pack is different: the grant that expires first is used first (scenario 6). |
| **The two buckets use different bases** | The commitment decrements by the **discounted** quantity; the anchor grant decrements by the **raw** quantity. |
| **A grant is an allowance, not a discount** | Usage a grant absorbs is never discounted at all. |
| **The discount can survive overage** | Governed by `UsageCommitmentPolicy` — see scenarios 7 and 8. |

Worked example (scenario 7): 76,500 raw tokens against a 25,000 commitment at
−10% plus a 10,000 anchor grant.

```
commitment   27,777.78 raw x 0.90 = 25,000 exactly   (exhausted)
anchor grant  8,500 compute + 1,500 storage = 10,000 (exhausted, raw)
overage      76,500 - 37,777.78 = 38,722.22 raw x 0.90 = 34,850 tokens
```

> ⚠️ `UsageRatableSummary.OverageQuantity` **mirrors `TierQuantity` on ordinary
> rows**. It means "charged beyond the included allowance", *not* "beyond the
> commitment", so it alone is not evidence a commitment was exceeded. Decompose
> with `UsageSummary.ConsumptionUnits / DebitedUnits / OverageUnits`.

> ⚠️ The **total** overage is deterministic; the **per-resource split is not**.
> Two identical runs attributed the anchor grant differently between compute and
> storage — same total, same bill. Never script an assertion on a per-resource debit.

---

## The standard monthly profile

Every scenario uses one profile so results are comparable:

| Resource | Quantity | Token conversion |
|---|---:|---:|
| CPU time | 5,000 min | × 5 = 25,000 tokens |
| Data storage | 50 TB | × 10 = 500 tokens |
| **Total** | | **25,500 tokens** |

Scenario 7 and 8 use **3× this profile** (15,000 min + 150 TB = 76,500 tokens) to
blow through the commitment.

---

## The ten scenarios

1–8 and 10 verified live; 9 is not supported by the platform. Currencies differ per
scenario deliberately — it costs nothing and proves multicurrency at the same time.

### 1 — Direct-currency tiered rating (the baseline)

**Sell** `QB-DB` · **Currency** CHF · no add-on.

The control. Shows tiered rating and grant drawdown with nothing else in play.

| | |
|---|---|
| CPU | 5,000 min @ 0.0041 (tier 3000–6000) = **20.50** |
| Storage | 50 TB consumed − 10 TB granted = **40 TB** @ 12.21 (tier 25–100) = **488.40** |

The storage line is the teaching moment: the grant absorbs 10 TB before anything
is billed.

### 2 — Token two-step rating

**Sell** `QB-DB-TOKEN` · **Currency** USD · no add-on.

Usage converts to tokens, then tokens convert to currency. Two `UsageRatableSummary`
rows per resource — the `-TKN` row (usage→tokens) and the `QB-TOKEN` row
(tokens→currency).

| | |
|---|---|
| Consumed | 25,000 + 500 = 25,500 tokens |
| Drawdown | The anchor's 10,000-token grant, all of it |
| Overage | **15,500 tokens** @ 0.5 = **7,750.00 USD** |

The token rate is currency-aware and exact: **USD 0.5/token, GBP 0.3739
(= 0.5 × 0.7478), AUD 0.7151 (= 0.5 × 1.4302)**.

### 3 — Flat commitment discount

**Sell** `QB-DB-TOKEN`, then `QB-CMT-TKN-FLAT`, then **link them** · **Currency** GBP.

| | |
|---|---|
| Design | 10% on both token resources |
| Result | 25,000 → **22,500** · 500 → **450** |

### 4 — Per-resource commitment discount

**Sell** `QB-DB-TOKEN` + `QB-CMT-TKN-EACH`, linked · **Currency** AUD.

| | |
|---|---|
| Design | 5% compute / 4% storage |
| Result | 25,000 → **23,750** · 500 → **480** |

The point: two different discounts on one commitment, compounding correctly into
a single bucket draw (24,230 total).

### 5 — Tiered commitment discount

**Sell** `QB-DB-TOKEN` + `QB-CMT-TKN-TIER`, linked · **Currency** USD.

| | |
|---|---|
| Design | 10 / 20 / 30% at 0–10k / 10k–25k / 25k+ |
| Result | 25,500 tokens lands in tier 3 → 25,000 → **17,500** · 500 → **350** (−30%) |

### 6 — Pack top-up

**Sell** an anchor, then `QB-TOKENS-PACK` or `QB-DAT-THPT` with
`BindingInstanceTargetId` set to the anchor asset.

A pack **cannot be sold standalone** — activation fails with "the usage product is
missing a binding instance". It adds its grant to the anchor's, so usage up to the two
grants together produces no overage. Shipped grant sizes
(`qb-rating-entitlements/ProductUsageGrant.csv`): `QB-TOKENS-PACK` = **5,000 tokens**,
`QB-DAT-THPT` = **100 GB**.

**The pack is not always used first.** By default, the grant that expires first is used first
[Help: `ind.um_buckets_and_drawdowns`], so a pack goes before the anchor only when its grant ends
earlier. Both grants here are monthly and started on the same date, so their buckets ended on the
same day, and the anchor's was used first.

**Past the grants, the pack can set the rate.** The most recently started active asset's rate
applies, and the lowest one when the start dates are equal
[Help: `ind.qocal_understanding_rate_on_packs`]. `QB-TOKENS-PACK` has its own token rate, 0.33 USD
against the anchor's 0.5, so the pack also makes the overage cheaper.

Each row below is its own account, with the anchor and the pack started on the same date
[Measured: 2026-12-27, 264, Enterprise scratch, one org]:

| Anchor + pack | Recorded | Drawdown | Overage |
|---|---|---|---|
| `QB-DB-TOKEN` + `QB-TOKENS-PACK`, USD | Standard profile, 25,500 tokens | Anchor 10,000, then pack 5,000 | 10,500 tokens @ **0.33** = **3,465.00** |
| `QB-DB-TOKEN` + `QB-TOKENS-PACK`, CAD | 2,000 min only, 10,000 tokens | Anchor 10,000; the pack's 5,000 untouched | **0** |
| `QB-DB` + `QB-DAT-THPT`, JPY | 150 GB transfer | Pack 100 GB | 50 GB @ 16 = **800** |
| `QB-DB` + `QB-DAT-THPT`, EUR | 50 GB transfer | Pack 50 GB, 50 GB left | **0** |

`QB-DB` grants no throughput of its own, so only the pack's grant counts there. The last three rows
are not the standard profile: before running `scripts/apex/consumeUsageProfile.apex`, change the
quantities in its `profile` map, for example to `UR-DATAXFR` = 150 alone for the third row.

To show what the pack changes, compare the first row with scenario 2: without the pack, the same
usage on the same anchor rates 7,750.00 in overage. The pack's own price is not in either figure.

### 7 — Commitment exhaustion → overage, discount SURVIVES

**Sell** `QB-DB-TOKEN` + `QB-CMT-TKN-FLAT`, linked · **Currency** USD · **3× profile**.

| | |
|---|---|
| Consumed | 76,500 raw tokens |
| Commitment | 25,000 exhausted · Anchor grant 10,000 exhausted |
| Overage | 38,722.22 × 0.90 = **34,850 tokens** |
| **Billed** | **17,425.00 USD** |

`QB-CMT-TKN-FLAT` uses `UsageCommitmentPolicy = Lowest Rate`, so the −10% carries
past the committed amount.

### 8 — Same spike, discount STOPS at the commitment

**Sell** `QB-DB-TOKEN` + `QB-CMT-TKN-BND`, linked · **Currency** USD · **3× profile**.

| | |
|---|---|
| Consumed | 76,500 raw tokens (identical to scenario 7) |
| Drawdown | identical — both buckets exhausted the same way |
| Overage | 38,722.22 **raw**, no discount |
| **Billed** | **19,361.11 USD** |

`QB-CMT-TKN-BND` is a byte-for-byte clone of FLAT except its
`ProductUsageResourcePolicy` rows carry `Bounded Object Rate`. **Run 7 and 8 back
to back**: same product shape, same usage, same drawdown — **1,936.11 USD apart**,
exactly the 10% the customer forfeits.

> This needs two *products*, not two accounts. `UsageCommitmentPolicy` is a global
> design-time switch that **no runtime object snapshots** — changing it alters
> every deal on that product that later re-rates, and nothing records which policy
> produced a given result.

### 9 — Quantity and spend commitments ⛔ NOT SUPPORTED

**Do not demo consumption on `QB-QTY-CMT` or `QB-MTY-CMT`.** This is platform scope,
not a bug to wait out. Salesforce Help's [Usage Management Limits](../salesforce/264/help/articles/ind.um_usage_management_limits.htm.md) says
Consumption Management "doesn't support processing of data from monetary and quantity
commitment products" (264; 262 lists them the same way).

What you would see: both products sell, assetize and link to a `QB-DB` anchor cleanly,
but their `TransactionUsageEntitlement` rows stay `PENDING`. There is no commitment
`UsageEntitlementAccount` and no buckets, and usage rates at **exactly the undiscounted
anchor tier**, the same as scenario 1. Nothing errors, and neither
`retriggerEntlCreaProc` nor `refreshUsageEntitlementBucket` changes anything.

All of that was measured on 2026-07-24, on an org from before 264. On 264, only this was
read again:

- Both products, 2026-08-14: their entitlements stayed `PENDING` while `Anchor` and `Commit`
  assets reached `PROCESSED`. Nothing else was recorded, so `QB-MTY-CMT` has no 264 reading
  of its buckets.
- `QB-QTY-CMT`, 2026-12-07: it linked to the anchor, whose entitlements reached `PROCESSED`
  within minutes. Its own were still `PENDING` after 11 minutes, with 0 buckets and no
  failed batch record.

For neither product is there a 264 reading of the commitment `UsageEntitlementAccount`, the
rate or the two actions. [Open: on a 264 org, with each product on its own account and linked
to a `QB-DB` anchor, read the commitment's entitlement status, `UsageEntitlementAccount` and
buckets, run both actions and read them again, then rate usage on the anchor]

A token `Commit` product can't stand in for a quantity commitment either. The platform
requires a `Commit` product to carry a Token resource, to back each Usage resource with
that token, and to put its Commit grant on the Token resource. A Commit grant on a Usage
resource is accepted only under the two unsupported types. **For a commitment demo, use
a token commitment** (`QB-CMT-TKN-*`, scenarios 3–5, 7 and 8).

### 10 — One wallet shared across an account

**Sell** `QB-DB` twice to the same account, both bound to **the account** · **Currency** USD ·
standard profile on **each** asset.

| | |
|---|---|
| Consumed | 100 TB and 10,000 min, over two assets |
| Drawdown | Both 10 TB grants, from one shared wallet |
| Storage | 100 − 20 = **80 TB** @ 15 (tier 25–100) = **1,200.00** |
| CPU | **10,000 min** @ 0.006 (tier 6000+) = **60.00** |

One rated row per resource, for the account, not one per asset. The CPU line is the teaching
moment: each asset alone rates 5,000 min @ 0.005 = 25.00, so two separate wallets would bill 50.00.
Sharing the wallet pools the volume too, and here the higher tier costs **10.00 more**.

```bash
python3 skills/usage-consumption/scripts/build_quote_to_asset.py --target-org <alias> --accounts "<account>" --sku QB-DB \
    --start <first day of a month that ended more than three days ago> --end <day before the first anniversary> --binding-target account
```

Run it a second time with `--allow-existing-asset`, then record usage on both assets **before**
orchestrating. The same flag takes a contract or `BindingObjectCustomExt` record id. No product
data changes: `QB-DB` keeps its `Self` policy. Use a throwaway account, because the target can't
be changed once the asset exists [Help: ind.qocal_grant_binding]. How it works:
[binding targets](../../skills/usage-consumption/references/binding-targets.md).

---

## Selling a commitment is THREE steps

The step everyone misses:

1. Quote → order → asset for the **anchor**.
2. Quote → order → asset for the **commitment** (a separate, standalone sale).
3. **Link them** through `UsageCmtAssetRelatedObj`:
   `AssetId` = the commitment, `RelatedObjectId` = the anchor.

Without step 3 the commitment is **inert** — consumption drains the anchor's grant
and rates at the anchor's rate, and the commitment bucket shows 0 consumed. Nothing
in the catalog can express the pairing: a commit product is rejected by
`UsagePrdGrantBindingPolicy` ("Select a Product with the Usage Model Type as Anchor
or Pack"). It is transactional data, which is why it can never live in a data plan.

**Commit and Pack are opposites.** A Pack *requires*
`QuoteLineItem.BindingInstanceTargetId`; a Commit *rejects* binding entirely and
uses the junction.

A commitment **never needs a Contract** — Contract is merely one of four grant
binding target types.

---

## Driving it

```bash
python3 skills/usage-consumption/scripts/build_quote_to_asset.py --target-org <alias> --accounts "<account>" --sku QB-DB-TOKEN
python3 skills/usage-consumption/scripts/build_quote_to_asset.py --target-org <alias> --accounts "<account>" \
    --sku QB-CMT-TKN-FLAT --link-commitment QB-DB-TOKEN
```

Then record usage into a period that ended more than three days ago, orchestrate, and wait until no journal is pending
and the Data Processing Engine rating jobs have finished (none pending means
aggregated, not rated — see [the runbook](usage-consumption-runbook.md)), and assert:

```bash
sf apex run --file scripts/apex/validateRatedUsage.apex --target-org <alias>
```

Not every scratch account can transact — several ship with no shipping address or
contact and fail activation with `FAILED_ACTIVATION`. The QuantumBit demo accounts
(Infinitech, Kingsbridge Digital, Coralbay Technologies, Helvetia Cloud, Northlight
Systems, Rheintech Solutions, Sakura Systems, Global Media) all have both.

---

## Coverage beyond the ten scenarios

**"No scenario written" is not the same as "not built."** Several of these are configured
and shipping today — you can demo them now; what they lack is a walkthrough above, an
asserted result, or both. Others need real work. They are separated here so you can tell
at a glance which is which.

**Already covered, listed only because it reads like a gap:** *binding to a target other
than `Self`* has a scenario — scenario 6 (Pack top-up) **is** this, built and verified.
`QB-TOKENS-PACK` and `QB-DAT-THPT` both use `GrantBindingType = Target` with
`GrantBindingTargetType = Product` (`qb-rating/UsagePrdGrantBindingPolicy.csv`). Binding to an
**account** is scenario 10; a **contract** or **custom object** target is listed below.

### Built and demoable today — no scenario written

| Permutation | Where the setup already is |
|---|---|
| **Multicurrency commitments** | All 6 commit SKUs (`QB-CMT-TKN-FLAT/EACH/TIER/BND`, `QB-QTY-CMT`, `QB-MTY-CMT`) carry `PricebookEntry` rows in **7/7** currencies. Build is complete; only USD/GBP/AUD have been exercised at runtime. Only the 4 token SKUs can demo consumption: `QB-QTY-CMT` and `QB-MTY-CMT` sell but never rate (scenario 9) |
| **Binding target types `Contract` / `Custom`** (a wallet per contract, or per tenant) | Scenario 10 with a `Contract` or `BindingObjectCustomExt` record id as the `--binding-target`. One `QB-DB` on each rated 625.00 USD on the standard profile (600.00 storage + 25.00 CPU), 264, 2026-12-24; two assets sharing one was run only on an account. No design-time row is needed, a product can carry only one, and the platform writes the target's rates itself. A fresh org has no `BindingObjectCustomExt`, so create one named after the tenant first |

### Built and silently active — never isolated or asserted

| Permutation | State |
|---|---|
| **Rollover and renewal policies** | Not merely present — **wired to all 12 `ProductUsageGrant` rows**, in the data and in the org (`QB-DB-ROLLOVER`: rollover allowed, no max count; `QB-DB-REFRESH`: renewal every 1 month). They were attached during **every one of these scenarios**. Nothing asserts them, so whether rollover or renewal actually *fired* is unknown |

### Exercised to a draft invoice — no scenario written

| Permutation | State |
|---|---|
| **Invoicing rated usage** | After orchestration, the account's **Generate Invoices** (Status = **Draft**) put the rated amount on the invoice: 7,750.00 USD before tax for scenario 2 and 17,425.00 for scenario 7, each on its Quantum Tokens line. With the 10% estimated tax, `InvoiceLine.LineAmount` read 8,525.00 and 19,167.50, while `Invoice.TotalAmount` leaves tax out, so compare like with like [Measured: 2026-12-27, 264, Enterprise scratch, one org; no invoice posted]. On an org where the line comes out at zero, see [a zero overage amount](../../skills/usage-consumption/references/orchestration-and-reset.md#a-zero-overage-amount) |

### Not built — needs new data or lifecycle work

| Permutation | Note |
|---|---|
| One commitment → multiple anchors | The object model allows it — `UsageCmtAssetRelatedObj` has no uniqueness on either FK — but **the shipped CLI cannot produce it**: every `build_quote_to_asset.py` run sells and assetizes a *new* commitment before `link_commitment()` binds it, so running it twice yields two commitments with one anchor each. Needs either a second `UsageCmtAssetRelatedObj` row inserted directly or a `--link-existing-commitment` mode. How the platform pools across anchors is the real unknown |
| Proration | Mid-period amendment cutting a bucket's validity |
| Amend / renew / cancel | Lifecycle against a live commitment |
| Commitment expiry mid-term | Distinct from exhaustion; policy-driven |

### Not supported

| Permutation | Note |
|---|---|
| Monetary minimum-spend billing | Bill the committed minimum when usage falls short. Not possible: Consumption Management doesn't process `CommitmentQuantity` / `CommitmentSpend` products (scenario 9) |
