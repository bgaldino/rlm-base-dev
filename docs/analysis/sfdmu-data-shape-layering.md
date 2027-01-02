# SFDMU Data-Shape Layering and Reload Safety

How the SFDMU data plans divide records between data shapes, how a plan reloads into a
built org without deleting anything, how to add a new shape, and the guardrails on the
destructive tasks that remain. This is the design record for the reload-safe conversions
of the qb pricing, rates and rating plans (PRs #659, #662) and the q3 plans (#666, #670,
#671). Plan-authoring rules live in the
[sfdmu-data-plans skill](../../skills/sfdmu-data-plans/SKILL.md); this page explains
the model behind them.

## The problem this solved

Until late 2026 the pricing, rates and rating plans **deleted every record of a type and
re-inserted it** on each load. That worked on a fresh org and failed on a built one, because
the platform refuses most of those deletes once the org has activity:

| Object | Delete or rewrite blocked by |
|---|---|
| `PriceAdjustmentTier` | any write while its schedule is active |
| `AttributeAdjustmentCondition` | not deletable through the API at all |
| `PricebookEntry` | quote lines that reference it |
| `ProductUsageResource`, `ProductUsageGrant` | Active status |
| `RateCardEntry` | Active status, and `AssetRateCardEntry` records that reference it |

A failed delete left the old row in place, and the re-insert then created a duplicate or was
rejected. A reload could also do damage: an unscoped `deleteOldData` on qb-rating stripped every
policy from the Active usage resources. And because a reload was unsafe, a second data shape
couldn't safely be layered on an org that already had one.

These are platform rules, not SFDMU defects, so better-scoped deletes alone could not fix them.
The fix was to **stop deleting**: match existing rows on a stable key and update them in place.

## The model

### 1. A converted plan matches; it never deletes

In a converted plan, each writable object is `Upsert` (or `Update`) on an externalId that identifies the record
across orgs. A reload finds the existing row and updates it, or inserts it if it's missing.
The SFDMU v5.6.4 floor makes this possible for relationship-traversal keys (the historical
Upsert-matching bugs are fixed upstream; of the five numbered bugs only Bug 4, a `$$` lookup column that doesn't match its parent's key, is still live).

The key must be **unique within what the object's query selects**. Where a natural key
collides, the key gains the part that disambiguates it:

- A plan whose `PricebookEntry` rows span more than one price book keys on the book too
  (q3-pricing, which loads the standard and Nonprofit books). The same SKU, selling model
  and currency exists in both, so without it an Upsert matches the other book's entry.
  qb-pricing scopes its query to the standard book and needs no book part.
- `RateCardEntry` in q3-rates keys on `ProductSellingModel.Name` too.
- A composite `$$` value drops its empty parts (`A;B;0`, not `A;B;0;`), as SFDMU builds
  the target key. A source value that keeps one never matches and duplicates on every
  reload.

### 2. Status is never sent to an existing record

Many RLM design-time objects can't be deleted while Active. Sending `Status` on update either
fails (`ProductUsageResource` rejects Active → Draft) or silently demotes the record
(`ProductUsageGrant`). Each object with a `Status` gets two passes:

1. **Pass 1:** `Upsert` + `skipExistingRecords: true` with the full CSV (Status = Draft).
   It inserts missing rows and never touches existing ones.
2. **Pass 2:** `Update` with `Status` removed from the query and from its
   `objectset_source/object-set-2/` CSV, so a correction to another field can land.

The platform still locks some fields on Active records, and a correction there fails the
load. An Active `RateCardEntry` accepts only a Status change, and a `RateAdjustmentByTier`
under one can't be edited. `UsageResource` fields tied to active rate card entries or grants
are locked, and so is `ProductUsageResource.EffectiveEndDate` while its grant is Active.
Correcting a rate needs a new Draft entry, because a deactivated one stays locked
[Measured: 2026-12-14, 264.15.3, ent-r1 harness build] (see the qb-rates README). The
qb-rating README lists the locks on the others; how to correct one of those is not measured.

Activation is a separate step that acts only on non-Active records: Apex for rating
(`activate_rating_records`), and the REST Composite API for rate card entries
(`activate_rates`), because Apex DML on `RateCardEntry` failed with `UNKNOWN_EXCEPTION` in
Release 262. `excludedFromUpdateFields` is not a substitute: in SFDMU 5.8.0 it strips the field
from inserts too.

### 3. Every lookup's parent is declared in every pass

An `Update` row whose lookup target isn't declared in the same pass is sent with that lookup
**null**. Each pass declares the parent, `Readonly` with no CSV if nothing else.

### 4. A child that can only match on its parent's composite key gets its own plan

On SFDMU 5.8.0 a child keyed on its parent's composite traversal key can't be matched
(upstream #1218). The child matches on the direct lookup instead, in a separate plan that
runs after the parent's: `qb-rating-entitlements` and `q3-rating-entitlements`. A
`parent_id_lookups.json` lets `LoadSFDMUData` resolve the target org's Ids from the CSV's
portable key columns into a temporary copy, and extraction turns them back into keys.
Tracked CSVs never carry Ids.

### 5. One object's rows can be split across passes

Some rows can't load in the same batch as others. Custom price book entries need their standard
entry to exist first (`STANDARD_PRICE_NOT_DEFINED`). The object is declared once per pass, and
each declaration's `sourceRecordsFilter` picks its rows from the one CSV. A `WHERE` in the query
scopes only the target, never CSV rows. Extraction merges such declarations back into one.

## Shape ownership

A **data shape** is a set of plans that seeds one demo dataset: qb (QuantumBit), q3 and mfg.
qb/ja is not an independent shape. It is a locale overlay on qb, and reuses qb's SKUs and
design keys: its plans write the same products, attributes, catalogs and components as
qb/en-US, in Japanese. Loading it over a qb org rewrites those records rather than adding new
ones. Its selling models, which have Japanese names, are the exception: they are new records.

**The goal is that a record has one owning plan,** and other plans reference it only as
`Readonly`. Shape-specific records meet it: each shape's SKUs are distinct, so products, price
book entries, rates and usage resources never collide. Tax and billing design meets it on q3,
which maps its products onto qb-tax and qb-billing instead of shipping its own copy.

**Shared records** are the exception. These are reference records whose natural key is the same
in every shape. Every shape that uses one writes it, and the last load wins on any field where
the shapes differ. A shape can also **yield**: its plan creates the record if it is missing
(`skipExistingRecords: true`) and never updates it. If the other shape creates it too and updates it on every load, the
org ends with that shape's value in either load order, so `check_sfdmu_layering.py` prints such a
difference as `yields:` and does not fail on it. Two shapes that both only create a record, or update
it only while it is Draft, must still agree on it, because the first load can win:

| Records | Written by | Where the shapes differ |
|---|---|---|
| Price adjustment schedules | qb, q3, mfg, qb/ja pricing | `CurrencyIsoCode` in qb/ja; which schedules exist (below) |
| Currency types | every pricing plan, on `IsoCode` | `ConversionRate` (below) |
| Units of measure and their classes | qb, q3 and qb/ja pcm; qb and q3 rating; mfg pcm | q3 uses qb's `EACH`, `GB`, `MB` and `m` and its `CAS01`, `DATAVOL` and `TIME` classes. mfg sends `EACH` with no class or description, where qb puts it in `CAS01`, and yields: its units are create-only. qb/ja gives `GB`, `MB` and `m` Japanese names and puts its `CURRENCY` class on a JPY base; its classes load Draft, as qb's do |
| Rating frequency and overage policies | qb and q3 rating | none (q3 takes qb's delay of 0, todo 325) |
| Standard price book | qb, q3, mfg and qb/ja pricing | its `CostBook`: 'Standard Cost Book' in qb, q3 and mfg, 'CostBook' in qb/ja |
| Selling models, relationship types, proration policy | qb, q3, mfg and qb/ja pcm (each shape's pricing plan also updates the proration policy) | none (for the proration policy, see below). Only exact names match: mfg's and q3's 9 selling models are qb's (q3 renamed five to qb's names, todo 325), and qb/ja's Japanese-named ones are new records |
| Legal entity US, tax engine, Default Tax Policy, billing policies and treatments, payment terms, accounting periods, fulfillment step definitions | qb and mfg tax, billing and dro | the US legal entity's `CompanyName`, on which mfg yields. mfg ships its own copies, with qb's values, because it also has to load without qb |
| GL accounts and GL assignment rules | qb-billing and mfg-billing, accounts on `AccountingCode`, rules on `Name` | none: mfg ships 36 of qb's 51 accounts and 11 of its 12 rules, with qb's values, and `tests/metadata/test_billing_ledger_rules.py` fails if one drifts. Either load sets the six filtered rules Inactive, whichever shape loaded them, so run `activate_ledger_rule_filters` after it |

**Keys that differ only in case:** SFDMU matches keys case-sensitively, so a key one shape
writes as `EACH` and another as `Each` is two records to the load, and the second load either
inserts a near-duplicate or is rejected as one. None remain. q3 now writes the unit `EACH` as qb and
mfg do, and mfg's product category Warranty and component group Accessories have codes of
their own, `MFG-WARRANTY` and `FESBA-ACCESSORIES` (q3 has `WARRANTY` and `ACCESSORIES`).

**Price adjustment schedules:**

- **Platform-seeded:** on a USD-corporate org, three USD schedules, one per `ScheduleType`:
  'Standard Attribute Based Adjustment', 'Standard Bundle Based Adjustment', and 'Standard
  Price Adjustment Tier', which is the Volume type.
- **qb-pricing and q3-pricing** upsert the ones they use on `Name`. Even the first load matches
  the seeded record, so nothing is duplicated.
- **q3 adds two of its own:** 'Standard Tier Based Adjustment' and 'Standard Volume Based
  Adjustment'.
- **mfg-pricing** upserts the same three on `Name`, declared before the tiers that hang off them, so
  a schedule the org lacks is created in time for its tiers (todo 111).
- **qb/ja** upserts the same three on `Name`, as qb does (todo 212). A JPY-corporate org seeds them in
  JPY (checked on a scratch org with `country` JP), so qb/ja's rows carry JPY. Its tiers hang off
  'Standard Price Adjustment Tier', the Volume schedule the pricing procedure reads; they used to sit
  on 'Standard Volume Based Adjustment', which no org seeds and no procedure reads. Against q3 and mfg,
  the schedules differ only in `CurrencyIsoCode`, which a qb/ja build
  never meets: it needs its own JPY-corporate org.
- **`EffectiveFrom`** is 2023-01-01 in every shape for the three shared schedules.

**Proration policy:** it is create-only, so SFDMU runs each pcm plan's `Upsert` of it as an
`Insert`. The platform seeded 'Default Proration Policy' on every org checked, so the insert is
rejected as a duplicate, and the pricing plans' `Update` of it has no updateable field to
change, so no shape's values land. qb-pcm and q3-pcm list that rejection in
`ignore_row_errors_for`, and so does the mfg-pcm task. qb/ja qb-pcm will need the same entry
once a task loads it.

**Currency types:**

- **`ConversionRate`: q3 and mfg use qb's rates.** q3 carries qb's rates for the six currencies both load (AUD, CAD, CHF, EUR, GBP, JPY), and its prices in them were regenerated as the USD price × qb's rate, rounded as qb rounds (nearest 0.50, whole yen). q3's other four (AED, BRL, INR, SEK) are q3's own. mfg carries qb's rates for the same six, and the 24 prices it has in them were regenerated the same way. `tests/sfdmu/test_currency_prices.py` fails if a price and its rate part.
- **qb/ja's rates are on a JPY base.** JPY is the corporate currency and USD is 0.00663.
  qb/ja assumes a JPY-corporate org. Its rates are wrong on a USD-corporate org, and the other
  shapes' rates are wrong on a JPY-corporate one.

**What this means for layering.** Two shapes load on qb: q3 and mfg. **q3 on qb:** a build with `qb` and `q3` on
loads the qb plans, then the q3 plans on top (todo 621). q3 writes qb's own values into the records
they share (todo 325), currency rates included (todo 328), so qb's data shouldn't change. That is
checked offline by `check_sfdmu_layering.py`, and live with q3's plans loaded by hand: five onto a finished
qb org, and all eight onto a qb org that also held mfg; and in one full build with mfg (see *Verification record*). There is no q3-only build. A q3 org built before todo 325 has the old selling models and units, so rebuild it
rather than reload it.

qb and q3 are reload-safe; qb/ja and part of mfg are not yet (see *Destructive operations
that remain*, and [the mfg README](../../datasets/sfdmu/mfg/README.md#reloading) for which mfg plans are).

**mfg on qb.** mfg's catalog, pricing, tax, billing and fulfillment plans change none of qb's values: they send qb's own, or
yield. Checked offline by `check_sfdmu_layering.py`, and live by loading them onto finished qb
orgs, twice (see *Verification record*). One thing needs a step afterwards: the billing load sets the six
filtered ledger rules Inactive, qb's included, so run `activate_ledger_rule_filters`. With q3 in the same org, q3's load changed no
value of mfg's, and two more mfg loads changed none of q3's. With mfg first and its billing records
Active, an older `qb-billing` left 12 of qb's billing treatments without a policy and reported no error; today's gives all 15 their
policy (264, 2026-12-26). With both flags on, the build loads qb first; a new org built with qb, q3 and mfg ended with every treatment on its policy.

**qb/ja** with another shape is not safe. Where shapes differ on a shared record, the second load changes the first
shape's data: qb/ja changes, for example, the currency rates, the corporate currency and the price adjustment
schedules' currency.

Reconciling those values, or giving one shape distinct keys, is the precondition for loading
two shapes into one org. q3 met it first, then mfg. q3 used to carry its own tax and billing objects too, including two
legal entities under qb's names with Canada in USD rather than qb's CAD. They could not coexist
with qb's, because a legal entity's currency can't be changed. q3 now maps onto qb's instead.

**Shape-specific mapping plans.** When a shape reuses another shape's design records, its own
plan shrinks to a `Product2` `Update` that points its products at them, plus a `Readonly`
declaration of the referenced object (q3-tax, q3-billing). The same holds when the source org
has no design to copy: q3-dro only sets the products' decomposition fields, because the q3
source org has no fulfillment design and qb-dro's references QB SKUs.

**Two plans of one shape.** The same rule holds inside a shape: a record's field has one value
across all the plans of a shape. When two of them write it differently, a reload of either plan
on its own changes the data, though each plan loads cleanly and is idempotent. qb-pcm and
qb-product-images both wrote `Product2.DisplayUrl`, and a qb-pcm reload blanked 155 product images
(todo 336; qb-pcm now carries them). `check_sfdmu_layering.py` compares every pair of plans of one
shape the way it compares shapes, and reports a difference as `intra:` (todo 337). qb/ja isn't
compared against qb/en-US, because rewriting qb's records in Japanese is its job (todo 212). The
check found six more when it was added, all now fixed in the plans: qb-prm and qb-prm-pricing
disagreed on the Robot Resellers account's Type, Phone and BillingCountry and on the Reseller
Program's Category (qb-prm now carries PRM Pricing's values), and qb-accounting and qb-billing
spelled GL account 3300's apostrophe differently (both now straight; qb-accounting, which no task
loaded and which duplicated qb-billing's GL data, was later retired, todo 341).

**Plans every shape loads.** The top-level plans (`scratch_data`'s sample accounts and contacts,
`procedure-plans`, `configurator-flow`) load into an org of any shape, so the check
treats them as one more shape, `common`, that meets the other three. Adding it found one
conflict: the sample data writes Apex Dynamics' BillingCountry as `US` and qb-prm-pricing wrote
`United States`. Built orgs showed `US` because sample data loads later, so qb-prm-pricing now
carries `US` too.

**Known differences are listed per pair of shapes.** `check_sfdmu_layering.py` files each shared
conflict under the two shapes that disagree, with qb/ja apart from qb (todo 340). So once two
shapes converge on a field, as q3 and qb did on currency rates (todo 328), a later drift between
them fails the gate, though qb/ja still differs from both on that field.

**Extraction alignment.** A variant shape's extraction is aligned to its qb/en-US sibling's CSV
columns. A plan that keys an object differently from qb lists it in `$ownSchemaObjects`, so
alignment doesn't drop the extra key part.

## Adding a shape

1. **Decide what the shape owns and what it reuses.** Reuse a design another shape owns
   (tax, billing) whenever it fits, and map onto it, as q3 does. Give new owned records keys
   that can't collide with another shape's (distinct SKUs, distinct names). For a shared
   record (see *Shape ownership*), match qb's values, and reconcile any shape that differs.
2. **Author each plan by the model above.** That means stable-key `Upsert`, two passes for
   Status objects, parents declared in every pass, a separate plan where a child can only
   match its parent's composite key, and no `Insert` or `deleteOldData`.
3. **Gate the plans on the shape's flag** in `cumulusci.yml`, and give each one a
   `test_<shape>_<plan>_idempotency` task.
4. **If the shape reuses another's design, make it depend on that shape.** The q3 steps run only
   with `qb` and `q3` both on, after the qb steps, and `config/flag_rules.yml` stops a build with
   `q3` on and `qb` off. Check every later step that resolves
   records by name (Billing Settings, sequence policies) against what the build actually
   loaded.
5. **Verify on a fresh build of the shape.** The checks are no rejected rows, each plan
   reloaded twice with 0 diff, every idempotency task passing, and one correction per
   object that lands. Make that correction to a field the platform doesn't lock on an
   Active record (see section 2).
6. **Ship no header-only CSV.** An object with no data is left out of the plan. The validator exempts
   none by path; one marked `excluded` or known to be empty is not reported.

## Destructive operations that remain

| Operation | Status | Guardrail |
|---|---|---|
| `delete_quantumbit_pricing_data`, `delete_q3_pricing_data` | manual full teardown only; no flow runs them | deletes every record of the plan's pricing types, org-wide, whichever shape loaded it. With `q3` or `mfg` on, reload every shape afterwards |
| `delete_qb_rates_data`, `delete_q3_rates_data`, `delete_qb_rating_data`, `delete_q3_rating_data` | manual full teardown only; no flow runs them | Apex that deactivates Active records first, then deletes in dependency order. Also org-wide: with `q3` on, reload both shapes afterwards |
| mfg plans | 1 `Insert` declaration, in mfg-configflow; no `deleteOldData` | converted with the mfg series. mfg-aaf's two and mfg-pricing's seven `Insert` declarations moved to `Upsert`, mfg-aaf's without their unscoped deletes, and mfg-dro dropped its unscoped `FulfillmentWorkspaceItem` delete, as qb-dro had |
| qb/ja qb-pricing | 7 `Insert` declarations, 6 of them live (one is `excluded`) | brought up to the en-US plan in the qb/ja refresh (todo 212) |

The rules for anything that stays destructive:

- **No `Insert` + `deleteOldData` change without explicit owner approval, per object**
  (AGENTS.md). Cite a current reason Upsert can't work; the fixed historical bugs don't count.
- **Scope any delete that must stay.** A per-object `deleteQuery` limits `deleteOldData` to the
  rows it selects; qb-rating used `WHERE Status != 'Active'` before it moved to matching. Its WHERE
  can traverse to a parent, so a shape can delete only its own children: on a qb org, a
  `deleteQuery` on mfg's three fulfillment workspaces selected none of qb's 4 items,
  where the unscoped delete selected all 4 (SFDMU `--simulation`, todo 331).
- **No plan deletes any more.** The last two deletes, on mfg-aaf's `AdvAcctForecastSetPartner` and
  `AdvAccountForecastFact`, went when both moved to Upsert (2026-12-25).
- **Teardown tasks stay out of flows.** A flow reloads in place. A full teardown is a deliberate,
  manual step on a disposable org.
- **A rejected row fails the load** (`fail_on_row_errors`, default on). A plan that rejects rows
  on a fresh build today lists each object in `ignore_row_errors_for`. The task accepts a bare
  object name, but use the mapping form, `{Object: "expected error substring"}`, with a comment
  saying why. A rejection is then ignored only if every error contains the substring, so a new
  kind still fails.
- **A dropped field fails the load** (`fail_on_dropped_fields`, default on). SFDMU leaves out a field
  the org lacks and exits 0. If a CSV row has a value for it, the load fails unless the task lists
  `Object.Field` in `ignore_dropped_fields`, with a comment saying why.

## Options considered and rejected

- **Scoped deletes instead of matching.** The July 2026 analysis (issue #232) proposed
  WHERE-scoped deletes and literal-list scoping. They don't get past the platform rules above:
  an Active, referenced or undeletable record still can't be deleted, however narrow the delete.
- **Ownership tags on records** (a custom field naming the owning shape). It needs a schema
  change on every object and a field on every CSV. Distinct keys and single ownership give
  owned records the same separation without either. A tag couldn't separate the shared
  records either, because every shape writes them.
- **`excludedFromUpdateFields` for Status.** It strips the field from inserts too in 5.8.0.
- **A schema field to key children** (tried as option T3 on a test org). It removes the
  separate entitlements plan, but needs a custom field on a standard object. The Id-lookup
  pre-step (T1) needs no schema change and retires by deleting a step once upstream #1218 is
  fixed.

## Verification record

| Plans | Verified on | Result |
|---|---|---|
| qb-rating, qb-rating-entitlements | built `ent-sb0` scratch orgs, 2026-10-30 to 11-02 | 0 diff on reload; Active records untouched |
| qb-pricing, qb-rates | a fresh `ent-sb0` build, 2026-11-02 | 0 diff; idempotency tasks pass |
| every q3 plan | two fresh `ent-sb0` q3 builds, 2026-11-03 | no rejected rows apart from the expected `ProrationPolicy` duplicate (see *Shape ownership*); all 8 `test_q3_*` idempotency tasks pass |
| q3-pcm, q3-pricing, q3-rating, q3-rating-entitlements and q3-rates, loaded by hand onto a qb org | a fresh `ent-sb0` qb build, 2026-11-04 | no rejected rows apart from the expected `ProrationPolicy` duplicate; the qb records both shapes write kept qb's values, except the currency rates that todo 328 then aligned; the qb pcm, pricing, rating, entitlements, rates, tax and billing idempotency tasks still pass |
| qb-tax and qb-billing, with the q3 mapping plans | fresh `ent-sb0` q3 and qb builds, 2026-11-03 | Billing Settings deploys on q3; qb tax and billing idempotency pass |
| product view, q3 on qb (`sfdmu_product_view.py`) | a fresh q3 build and a qb build with q3 layered on, 2026-11-05 | q3's 78 products: 0 differences after the layered org's q3-pcm was reloaded (before, one: DS001's processor override). qb's 314 products: once product images (`displayUrl`) were captured, 155 differ, all of them image paths that a qb-pcm reload on that org had blanked. That was an intra-qb defect, not layering (todo 336, fixed in #680: qb-pcm now carries the images); after a qb-pcm reload with the fix, qb's 314 products show 0 differences against a fresh qb build. Against a pre-#675 q3 build, the tool shows #675's intended changes: the Processor attribute moved to qb's category, and SUBTYPE001's Name became 'Subscription Tier' (its label unchanged) |
| mfg-pcm, mfg-pricing, mfg-tax and mfg-billing, loaded by hand onto a qb org | a finished qb scratch org, 2026-12-25 | every value the qb pcm, pricing, tax and billing plans load, and every record Id, unchanged after each of two loads, except the six filtered ledger rules, Active again after `activate_ledger_rule_filters`; the second load added no record; no rejected rows apart from the expected `ProrationPolicy` duplicate |
| q3 on qb and mfg, then the four mfg plans twice more | the same org, 2026-12-25 | the eight q3 plans changed no qb or mfg value and no record Id; each mfg load then changed no q3 or qb value and no record Id, except the six filtered ledger rules, Active again after `activate_ledger_rule_filters`. q3's and mfg's Warranty categories and Accessories groups are four records, each with its own children |
| qb-pcm, qb-pricing, qb-tax and qb-billing, loaded by hand after mfg, then the four mfg plans twice more | a scratch org with mfg data only, its billing records Active, 2026-12-25 | the qb plans set qb's values on the shared records they update and changed no mfg record Id. **Defect in `qb-billing`:** its 12 billing treatments for regions other than the US have no `BillingPolicy`, because pass 3 set it and read only Draft policies, and both were Active. Fixed since: pass 3 reads every policy, and the same load gave all 15 their policy (264, 2026-12-26). The mfg loads then changed no qb value and no record Id, except the six filtered ledger rules, Active again after `activate_ledger_rule_filters` |
| mfg in the build's own flows, then the same flows again | a finished scratch org with qb data, 2026-12-25 | no qb value and no qb or mfg record Id changed, and qb's 314 products read the same through the catalog API. The four fulfillment workspace items of qb and nine of mfg are all present. The six filtered ledger rules ended Active, which the flow does itself. A qb order on an account with no earlier orders got the same fulfillment steps, and its invoice the same ledger entries, as before the load |
| qb, q3 and mfg, in one full build | a new scratch org on the `ent-mfg` shape, with `mfg_core` and the Badger brand on and `quantumbit` off, 2026-12-25 | every value that the five mfg plans and qb's catalog, pricing, tax, billing and fulfillment plans load reads back the same as after the build's flows on the finished qb org (row above), and qb's 314 products read the same through the catalog API. mfg's billing load found qb's two US treatments and policies still Draft and changed nothing on them, as the values were already the same. All 15 billing treatments have their policy, and the 12 ledger rules were Active after the build. No rejected rows apart from the expected `ProrationPolicy` duplicate of each catalog load. All 15 `test_qb_*` idempotency tasks pass; no Id of the qb, q3 and mfg records compared changed. The billing one sets the six filtered ledger rules Inactive; they were Active again after `activate_ledger_rule_filters`. A qb order got the same fulfillment steps, and a qb invoice the same ledger entries, as on that org. An mfg order got its fulfillment steps, and its posted invoice its ledger entries |
| mfg without qb, in a full build | a new scratch org built with the `ent-badger` profile, 2026-12-25 | every value the five mfg plans load read back as sent, except those a later step sets; no rejected rows apart from the expected `ProrationPolicy` duplicate |
| qb and mfg, in one full build | a new scratch org on the `ent-mfg` shape, built with the `ent-badger` flags plus `qb`, 2026-12-26 | every value the eight mfg plans load read back as sent, except those a later step sets and those on which mfg yields to qb; qb's 314 products read the same through the catalog API as on a finished qb org with no mfg data; no rejected rows apart from the expected `ProrationPolicy` duplicate of each catalog load. `run_mfg_idempotency_tests` ran its nine steps, and the build's data, constraint, guided selling and manufacturing flows ran again with `refresh` on: both times no Id and no compared field of the mfg records changed. With `refresh` the tax and billing loads are skipped |
| mfg-aaf, loaded repeatedly through its task | a finished scratch org with qb, q3 and mfg data, 2026-12-25 | the facts (200 at the end), their partner and the account `Acme` kept their Ids, and the last load updated nothing. A partner and a fact made by hand, and the fields set by hand on `Acme`, were unchanged |
