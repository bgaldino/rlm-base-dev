# Advanced exercise bank

[Workshop index](README.md) · [Keep learning](keep-learning.md) · [Example prompts](../example-prompts.md) · [Prep page](../partner-workshop-prep.md) · [Cheat sheet](attendee-cheat-sheet.md)

**Needs:** you can start with no clone and no build tools: an exercise's prompt goes to
an assistant that has the skill files, and most org checks are a click path or a query in
an org you own. Each exercise names its skills, and each skill's Needs line says what its
steps ask for; the [`setup-tiers`](../../../skills/setup-tiers/SKILL.md) skill
says what your setup can run. The exercises also cite repository files outside
the skills (data plans, guides and the Help snapshot): a zip or installer install does not
have them, so read or paste them from GitHub, or use a plugin install or a clone.
Exercises that run or need something more include:

- **Repository scripts (P4, C2, X1's Go further):** the Salesforce CLI signed in to your
  org, Python and the repository's files from a plugin install or a clone (`workstation`).
  Some `scripts/docgen` scripts also need the packages in `scripts/docgen/requirements.txt`. X3's `sf`
  checks use the same CLI and org; U2 names an Apex script from the repository's files.
- **CumulusCI tasks (D4's `validate_cml`, X3's `validate_setup`):** a clone with the build
  toolchain (`build`).
- **A prepared fixture (P3, Q3, A2, A3):** made by the steps in
  [Workshop lab fixtures](lab-fixtures.md), which says what each step needs.
- **An org you build, or a feature flag that is off by default (D3, I2, the flags table
  below):** building an org needs a clone with the build toolchain (`build`).
- **Your own clone (I3):** the exercise edits a branch of it.

Forty-one self-paced exercises for partners who already know Revenue Cloud. They go
beyond the workshop labs: they cross domains, they ask you to predict before you look,
and they end with a measurement in your own org. Use them after the workshop, on a
training or scratch org you own. [Keep learning](keep-learning.md) orders them into
tracks.

## Status of this bank

**Every exercise below is not yet run on a training org**, except where a line carries its
own `[Measured: ...]` tag. The prompts, queries and
expected values come from the skills and the repository. Apart from those tagged
lines, none has been checked against a live org by the author. Where a figure comes from a skill's own measurement, the
exercise says so. If your org disagrees, the org wins: write the difference down and
report it (see "Report a gap" in [keep learning](keep-learning.md)).

Release 264 and QuantumBit sample data are assumed: the products QB-COMPLETE, QB-API,
QB-DB, QB-DB-TOKEN and QB-MSG-STRT and the Infinitech account. If your org is another
release, treat every `[Measured]` figure as a hypothesis.

## Record a verification run

Every exercise starts **Not run** on the workshop org. To record a pass or a blocker,
copy one row per exercise into your private worksheet. Use the exercise’s Skills,
Verify and expected-answer sections to select the fixture and proof. Do not record
credentials or customer data.

| Exercise ID | Status (pass / mismatch / blocked / not run) | Org release | Role | Fixture / feature | Expected evidence and actual result |
|---|---|---|---|---|---|
| Example: U4 | Not run | 264 expected | Attendee billing persona | Order, schedule and matching draft invoice; Billing enabled | Schedule-matched draft line and tax evidence; no invoice posted |

## How to use an exercise

1. Read the level, time and skills. Open each skill's `SKILL.md`, read its Quick Rules
   and DO NOT, then the sub-file named.
2. Write your prediction down before you ask or look. A prediction you did not write
   down cannot be wrong.
3. Run the prompt. Chat-assistant users paste the skill files; coding-agent users let
   the agent find them (what each exercise needs is under **Needs** at the top).
4. Verify in the org with the click path or query given. Compare with "what a strong
   answer includes".
5. Note every difference. Try the "go further" line when time allows.

Each prompt has four parts: Outcome, Skill, Scope, Proof. Scope is read only unless the
exercise names what may change, and even then only on an org you own. Proof means: cite
the files, tag each claim, mark anything inferred.

## Safety rules for every exercise

- Work only on a training or scratch org that you own. Never on a customer org.
- Never paste customer data, credentials or a customer's commercial source into an
  assistant or into the repository. Use QuantumBit names and your own invented numbers.
- Never post an invoice. Draft and preview only. `[Repo: billing-operations/SKILL.md]`
- Never refresh decision tables in a loop. One refresh, then wait and poll. The platform
  limits refreshes per hour. `[Repo: decision-tables/references/lifecycle-and-refresh.md]`
- Promotions are not part of the standard build. They are an on-demand runbook after the
  org exists. `[Repo: promotions/SKILL.md]`
- A feature that is off by default in the build is marked "off by default". Check the
  flag in `cumulusci.yml` and turn it on only on an org you own.

## Features that are off by default in this build

Checked against the feature flags in `cumulusci.yml` `[Repo: cumulusci.yml]`.

| Flag | Default | Matters for |
|---|---|---|
| `procedureplans_active` | off | P5, Q4. An active plan doubles price revision and truncates the waterfall |
| `asset_lifecycle_actions` | off | A1 to A5, if you test asset action flows |
| `quote_est_tax`, `tax` | `quote_est_tax` off, `tax` on | U4 |
| `clm`, `clm_data` | `clm` on, `clm_data` off | C1: clause bodies are not seeded |
| `breconfig`, `index_and_search`, `mcp`, `billing_portal`, `commerce`, `large_stx` | off | Not needed here |
| `billing`, `approvals`, `collections`, `dro`, `rating`, `rates`, `docgen`, `constraints`, `qb` | on | Most exercises |

Promotions have no flag. See the safety rules above.

## Index

| Stage | Exercises |
|---|---|
| Design and configuration | D1 to D5 |
| Pricing internals | P1 to P7 |
| Quote, ramps, negotiation, approvals | Q1 to Q6 |
| Order and fulfilment | O1 to O3 |
| Assets and lifecycle | A1 to A5 |
| Usage, billing, collections | U1 to U5 |
| Contracts and documents | C1 to C3 |
| Day 2 and troubleshooting | X1 to X4 |
| Planning and extending the library | I1 to I3 |

---

## Design and configuration

<a name="d1"></a>

### D1. Classify an offering: product, attribute or component

- **Level / time:** Intermediate, 30 min
- **Skills:** `product-catalog-modeling` (SKILL.md, `bundles-and-cardinality.md`)
- **Outcome:** a modelling decision for three offerings, with the consequence of each.

```text
Outcome: For three offerings I invent (a support tier, a storage size, a bundle of
  a licence plus a training day) decide product, attribute or component, and say what
  breaks later if I choose wrong.
Skill:   use the product-catalog-modeling skill (bundles-and-cardinality.md).
Scope:   read only; do not change an org or any file.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** open QB-COMPLETE in Products. Compare your reasoning with how it
  models a choice (attribute) and an add-on (component). Query the classification
  structure with the discovery SOQL on `ProductClassification` and
  `ProductClassificationAttr` that the skill lists.
- **A strong answer includes:** attributes reach a product only through a classification;
  `Product2.Type` is fixed after creation, the one measured exception being simple to
  Bundle, one way `[Measured: 2026-11-26, product-catalog-modeling]`; the choice between
  attribute and product changes what can be priced, assetised and amended.
- **Go further:** add a fourth offering that must be sold only with another product, and
  find the field that says so (the skill names `IsSoldOnlyWithOtherProds`).

<a name="d2"></a>

### D2. Component cardinality against group cardinality

- **Level / time:** Advanced, 40 min
- **Skills:** `product-catalog-modeling` (`bundles-and-cardinality.md`), `constraint-models`
- **Outcome:** a prediction of what a configurator accepts, then a test.

```text
Outcome: Predict whether a bundle group with min 1 / max 2 accepts one component at
  quantity 3, and whether it accepts three distinct components at quantity 1.
Skill:   use the product-catalog-modeling skill (bundles-and-cardinality.md).
Scope:   read only first. Then, only on an org I own, I may add one throwaway quote.
Proof:   cite the files, tag each claim, mark which statements are Help and which are
  measured.
```

- **Verify in an org:** on a throwaway quote, open a bundle that has a group with
  cardinality limits in the configurator and try both cases. In the seed, the
  `QB-QRack-750` **Cooling** and **Processor** groups are each min 1 / max 2. Use
  **Cooling** for quantity 3 of one component: `QB-LIQUIDCOOL` has no component
  maximum, so only the group limit can refuse it. Use **Processor** for three distinct
  components, since it has seven (Cooling has only two). Every Processor child has a
  component maximum of 2, so quantity 3 of a processor would test that limit instead.
- **A strong answer includes:** component cardinality counts quantity; group cardinality
  counts distinct components in Help but lines at run time. The skill flags this as a
  Help-versus-measured difference, so your answer states both and says which your org
  showed.
- **Go further:** repeat after splitting one line into two lines of the same component.

<a name="d3"></a>

### D3. Static kit or locked configurable bundle

- **Level / time:** Advanced, 45 min
- **Skills:** `product-catalog-modeling` (`bundles-and-cardinality.md`), `troubleshooting`
- **Outcome:** a table of the four product shapes (Type by ConfigureDuringSale) with what
  each does to a quote and an order.

```text
Outcome: Tabulate the four product shapes the skill defines. For a static kit child
  with no selling model on its row, and for a locked configurable bundle child whose
  quantity is edited, say what the quote shows, what is logged, and whether an order
  can be created.
Skill:   use the product-catalog-modeling skill (bundles-and-cardinality.md).
Scope:   read only; do not change an org or any file.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** the seed has no static kit and no fully locked configurable
  bundle, so build one in a scratch org you own, or ask the facilitator to seed one.
  Then build a quote with a locked child and edit its quantity, and run
  `SELECT Id, Name FROM RevenueTransactionErrorLog` `[inferred: field list; read the
  skill for the filter it uses]`.
- **A strong answer includes:** the static child with no selling model is not quoted and
  gives no message; the locked child edit saves, logs a BundleValidation error, and
  `createOrdersFromQuote` refuses until fixed `[Repo: bundles-and-cardinality.md]`.
- **Go further:** find where `MaxBundleDepth` is set and say why QuantumBit needs a
  depth of 5 against the default of 3.

<a name="d4"></a>

### D4. Author a constraint rule and its test

- **Level / time:** Advanced, 60 min
- **Skills:** `constraint-models` (`cml-examples.md`, `tooling.md`)
- **Outcome:** a CML rule, a validation command and a configurator test plan.

```text
Outcome: Write a CML rule for QuantumBit that requires QuantumBit Database when API
  Access Requests (AEH) is selected, plus a test list (one pass, one fail, one edge).
Skill:   use the constraint-models skill (cml-examples.md, tooling.md).
Scope:   write the CML to a scratch file only. Do not import it. Do not change an org.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** the skill names `validate_cml` for local checking `[Repo:
  datasets/constraints/README.md]`. Run it on your file. To test in an org you own, import
  to a cloned model only, never to the shipped one.
- **A strong answer includes:** compare with the shipped rule
  `require(lineitems[APIAccessRequestsAEH], lineitems[QuantumBitDatabase], …)` in
  `datasets/constraints/qb/QuantumBitBundle/blobs/ESDV_QuantumBitBundle_V1.ffxblob`. (A
  "database with any token component" rule cannot pass: QB-DB and the token products
  share group `QB-PCG-USAGE`, max 1.) `.ffxblob` is plain-text CML; only the configurator
  proves deployment; a bundle member needs four records (a PRC row, type and relation
  in the model, an ESC Type association, an ESC Port association); `Sequence` is part
  of the PRC composite key.
- **Go further:** the configurator case on an ACTIVE version, see D5.

<a name="d5"></a>

### D5. "Deployed but nothing changed"

- **Level / time:** Advanced, 30 min
- **Skills:** `constraint-models` (`import-and-deploy.md`)
- **Outcome:** a diagnosis ladder for a constraint that imports cleanly and has no effect.

```text
Outcome: A CML change imported without error and the configurator behaves as before.
  List the causes in the order I should check them, and the one query for each.
Skill:   use the constraint-models skill (import-and-deploy.md).
Scope:   read only; do not change an org or any file.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** `SELECT Id, ... FROM ExpressionSetVersion` filtered to
  `ExpressionSet.UsageType = 'Constraint'`, as in the skill's discovery query. Check
  which version is active.
- **A strong answer includes:** importing into an ACTIVE version does not redeploy;
  deactivate then reactivate through the constraint-version resource (the build task
  `prepare_constraints` does this, standalone `import_cml` does not); a runtime user also
  needs to see the `ExpressionSet` record (sharing rule
  `ExpressionSet.RLM_Constraint_Models_Read`).
- **Go further:** explain why "the import task returned success" is not evidence.

---

## Pricing internals

<a name="p1"></a>

### P1. Read a pricing waterfall

- **Level / time:** Advanced, 45 min
- **Skills:** `pricing-debug` (`runtime-and-observability.md`), `pricing-setup`
- **Outcome:** the ordered list of adjustments behind one net price, from the waterfall.

```text
Outcome: For one quote line, retrieve the price waterfall and explain each step in
  order, from list price to net price.
Skill:   use the pricing-debug skill (runtime-and-observability.md).
Scope:   read only. Only reads and the documented waterfall call on an org I own.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** read `QuoteLineItem.PriceWaterfallIdentifier`. It has the form
  `<ref>:<executionId>`. Split at the last colon and call
  `GET /connect/core-pricing/waterfall/<ref>/<executionId>` `[Repo: pricing-debug/SKILL.md]`.
- **A strong answer includes:** the waterfall setting must be on, and `price_water_fall`
  must be mapped in both the Pricing Setting and the Map Line Item element; with an
  active procedure plan the waterfall is truncated (off by default in this build).
- **Go further:** reconcile the last step with `NetUnitPrice` on the line. If they differ,
  say which steps run after the waterfall.

<a name="p2"></a>

### P2. Diagnose a zero price after reprice

- **Level / time:** Advanced, 45 min
- **Skills:** `asset-lifecycle-changes`, `troubleshooting` (`pricing-and-rating-errors.md`), `pricing-debug` (`symptoms.md`)
- **Outcome:** ranked causes of a zero net price, each with its test.
- **Note:** this is a lifecycle topic; see also Assets and lifecycle (A1 to A5).

```text
Outcome: A renewal quote line reprices to 0 after its order was activated. Rank the
  likely causes and the test for each.
Skill:   use asset-lifecycle-changes and troubleshooting.
Scope:   read only; do not change an org or any file.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** read the line's `NetUnitPrice` and the price on
  `QuoteLineDetail` (price lands there for renewal, cancellation and negative amend
  because the parent `UnitPrice` is null).
- **A strong answer includes:** never reprice a renewal or cancellation quote after its
  order is activated; a full Force reprice gave 0 on both `[Measured, asset-lifecycle-changes]`;
  an early ramped renewal also reprices to 0 `[Repo: ramped-quotes]`.
- **Go further:** list what a safe sequence looks like instead.

<a name="p3"></a>

### P3. A decision-table refresh and an in-flight quote

- **Level / time:** Advanced, 45 min
- **Skills:** `decision-tables`, `pricing-procedures`
- **Outcome:** a prediction of what changes on a quote when a price book entry changes.

```text
Outcome: A price book entry changes while a quote is open. Predict the quote's price
  before any refresh, after a refresh, and after a reprice, and explain each.
Skill:   use the decision-tables and pricing-procedures skills.
Scope:   read only. If I test, one entry on my own org, one refresh, revert after.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** this is Lab 5 T1 with a quote left open. It needs the Lab 5 T1
  stale fixture (see the README's ["What the org build does not create"](README.md#plan-and-run-a-harness-fixture) table; [Workshop lab fixtures](lab-fixtures.md) has the steps). See Lab 5 for the
  steps. Add: check `SELECT DeveloperName, Status, LastSyncDate FROM DecisionTable WHERE
  DeveloperName = 'Price_Book_Entry_Decision_Table_v2'` before and after.
- **A strong answer includes:** a changed source row prices at its old value until the
  table is refreshed; the refresh returns before the tables are fresh, so wait and poll;
  pricing must run again afterwards, and *Reprice All* alone leaves a saved line at its old
  **Sales Price**: clear that field and save, or add the item on a new line
  [Measured: 2026-12-27, 264, Enterprise scratch]; do not loop refreshes.
- **Go further:** say which other tables a price book change can leave stale (the skill
  lists them), and how `check_decision_table_freshness` reports it
  (`-o param1 strict` fails the check).

<a name="p4"></a>

### P4. Trace who writes and who reads a tag

- **Level / time:** Expert, 60 min
- **Skills:** `expression-sets`, `pricing-procedures`
- **Outcome:** the writer and reader of one pricing variable.

```text
Outcome: Pick one pricing variable and list which step writes it and which steps read it.
Skill:   use the expression-sets skill (toolkit-quick-start-and-examples.md).
Scope:   read only. Use describe and trace scripts against an org I own, no overlays.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** the scripts are `skills/expression-sets/scripts/list_expression_sets.py`,
  `describe_expression_set.py` and `trace_expression_set.py` (the last takes
  `--variable`). Read `skills/expression-sets/references/toolkit-scripts.md` for the current flags before use.
- **A strong answer includes:** the result agrees with the element order rules in
  `procedure-anatomy-and-ordering.md`.
- **Go further:** identify a variable that is read but never written, and say what the
  procedure does with it `[inferred]`.

<a name="p5"></a>

### P5. Predict the effect of an ordering rule

- **Level / time:** Advanced, 30 min
- **Skills:** `pricing-procedures` (`procedure-anatomy-and-ordering.md`)
- **Outcome:** a verdict on whether a proposed procedure change is legal.

```text
Outcome: A colleague wants a formula step after the DDS element and a second manual
  discount before the bundle discount. Say which is legal, and what each does to price.
Skill:   use the pricing-procedures skill (procedure-anatomy-and-ordering.md).
Scope:   read only. Work on a clone only if I own the org, and never the shipped procedure.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** Setup, Pricing Procedures, open the procedure Revenue Settings
  names (see Lab 1.2), and read the step order.
- **A strong answer includes:** after DDS only Aggregate Price and Rounding Values may
  run, and no FormulaBasedPricing after DDS; clone before changing; the org selects the
  procedure in three separate places (Revenue Settings, Salesforce Pricing Setup,
  Product Discovery Settings).
- **Go further:** which of the three places would you change for headless pricing?

<a name="p6"></a>

### P6. Price revision: CPI against flat uplift

- **Level / time:** Advanced, 45 min
- **Skills:** `pricing-wiring` (`price-revision-cpi.md`), `pricing-procedures` (`references/elements/price-revision.md`)
- **Outcome:** predicted renewal prices under two policies, then measured.

```text
Outcome: A QB-API-PROD asset (seed list 3,240, USD Term Annual) renews with uplift 2
  under the QB US CPI Plus Adjustment policy and under QB Flat Uplift. Predict both
  renewal net unit prices, then say where to read them.
Skill:   use the pricing-wiring skill (price-revision-cpi.md).
Scope:   read only first. Only on an org I own, build one renewal quote per policy.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** `SELECT StartDate, NetTotalPrice, ApplUnitPriceUpliftPct,
  PriceRevisionPolicyId FROM QuoteLineItem WHERE QuoteId = '<id>' ORDER BY StartDate`. The renewal line's
  `NetUnitPrice` can be blank; at quantity 1 for one year the line total is the unit price.
- **A strong answer includes:** neither policy is attached to a product in the seed,
  so you set the policy on each renewal line (as in Lab 6.3 step 4); the CPI rate depends
  on the renewal line's date (`qb-price-revision/IndexRate.csv`: 3.2 for 2026, 3 for 2027,
  2.8 for 2028). For a renewal starting in 2027: CPI 3,240 × 1.05 = 3,402.00 and Flat
  3,240 × 1.02 = 3,304.80; starting in 2028, CPI 3,240 × 1.048 = 3,395.52
  `[inferred]`. The skill's recorded figures, for a 2,400 asset renewing from 2027-05-01,
  are 2,520 (CPI) and 2,448 (Flat) `[Measured, price-revision-cpi.md]`; with an active
  procedure plan the revision applies twice (off by default here).
- **Go further:** the policy tasks are `insert_qb_price_revision_data` and
  `refresh_dt_default_pricing`; say which must run before your test.

<a name="p7"></a>

### P7. Context field the procedure cannot see

- **Level / time:** Advanced, 40 min
- **Skills:** `context-service`, `pricing-procedures`
- **Outcome:** the minimum change that makes a custom quote field usable in pricing.

```text
Outcome: A custom field on the quote must drive a discount. List every place it has to
  exist for the procedure to read it, and the order to add them.
Skill:   use the context-service skill (authoring-and-lifecycle.md).
Scope:   read only; do not change an org or any file.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** Setup, Context Definitions, the definition from Lab 1.4, the
  **Map Data** tab.
- **A strong answer includes:** extend, do not clone, the standard definition; the field
  needs a node attribute and a mapping; `IsActive` is on the version and deactivation is
  blocked while consumers are active; many edits and deletes on an active version
  are blocked, inserts apply in place.
- **Go further:** why a runtime `contextId` cannot, by default, be reused across separate CLI calls.

---

## Quote, ramps, negotiation, approvals

<a name="q1"></a>

### Q1. Predict a group ramp structure

- **Level / time:** Advanced, 40 min
- **Skills:** `ramped-quotes` (`build-sequence.md`, `ui-group-ramp.md`)
- **Outcome:** the records a three-segment group ramp creates, before you build one.

```text
Outcome: Predict the group structure for a three-year ramp with the multi-schedule
  preference on: which parent, which segment groups, and the call order to build it.
Skill:   use the ramped-quotes skill (build-sequence.md).
Scope:   read only first. Then, on an org I own, one throwaway quote built in the UI.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** Lab 3.1 is prediction-only, so first build a group ramp on
  `TEST-SUB` following `ramped-quotes/references/ui-group-ramp.md`. Compare the group records you
  see in the quote.
- **A strong answer includes:** structure depends on `enableGroupRampMultiSchedulePref`
  (the repository default is on, giving a `RampScheduleGroup` parent plus segment
  subgroups); the API order is create, `groupRampAction: "EditGroup"`, clone N-1 times via
  `POST /connect/rev/sales-transaction/actions/clone`, then add the parent; each segment
  needs a unique Effective From or the whole group fails.
- **Go further:** why line ramps cannot compound while group ramps can.

<a name="q2"></a>

### Q2. Compound uplift with your own numbers

- **Level / time:** Advanced, 30 min
- **Skills:** `ramped-quotes` (`compound-uplift.md`)
- **Outcome:** predicted per-segment prices for uplifts of 0, 4 and 6 percent.

```text
Outcome: Base 1,000. Uplifts 0/4/6 percent, compound. Predict net unit price and
  ApplUnitPriceUpliftPct for each segment.
Skill:   use the ramped-quotes skill (compound-uplift.md).
Scope:   read only; do not change an org or any file.
Proof:   cite the files, tag each claim, mark my arithmetic as inferred.
```

- **Verify in an org:** Lab 3.1 is prediction-only, so first build a group ramp on
  `TEST-SUB` following `ramped-quotes/references/ui-group-ramp.md`. The skill's worked case is 5
  then 3 percent giving `ApplUnitPriceUpliftPct` of 8.15 (NetUnitPrice base times 1.0815) `[Repo: compound-uplift.md]`.
  By the same rule your 4 then 6 gives 1.04 times 1.06 = 1.1024 `[inferred]`. Check
  `QuoteLineItem.UnitPriceUplift`, `RampUpliftType` on the group, and `RampIdentifier`.
- **A strong answer includes:** the uplift is not rounded, so add a rounding step after it;
  a blank Uplift Method binding silently gives standard uplift.
- **Go further:** the partial-edit trap: edit one line and note that the uplift is
  re-applied to untouched ramp lines. Finish with a whole-quote Force reprice.

<a name="q3"></a>

### Q3. Renewal uplift, ramp and billing together

- **Level / time:** Expert, 90 min
- **Skills:** `ramped-quotes`, `asset-lifecycle-changes`, `billing-setup`, `pricing-wiring`
- **Outcome:** an end-to-end prediction for a ramped asset's renewal and its invoices.

```text
Outcome: A customer holds a three-year ramped subscription billed annually. At renewal
  they want 3 percent uplift on the last segment's price. Predict the renewal quote,
  the asset records, and the billing schedule, and name every point where Revenue Cloud
  does not support the combination.
Skill:   use ramped-quotes, asset-lifecycle-changes and billing-setup.
Scope:   read only; do not change an org or any file.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** this needs a ramped `TEST-SUB` asset: the `lab6-ramp` fixture ([Workshop lab fixtures](lab-fixtures.md#the-fixtures)).
  Read-only queries on it:
  `AssetStatePeriod` (`StartDate`, `EndDate`, `Mrr`), `BillingSchedule`. Do not create
  invoices.
- **A strong answer includes:** CPI on ramps is unsupported in Help; compound uplift
  resets on renewal; an early ramped renewal reprices to 0 `[Repo: ramped-quotes]`; billing
  frequency is a line field (`QuoteLineItem.BillingFrequency`, `OrderItem.BillingFrequency2`,
  `AssetStatePeriod.BillingFrequency`, and none on `Asset`).
- **Go further:** say which of your conclusions are `[Open]` in the skills and what live
  test settles each.

<a name="q4"></a>

### Q4. Why a negotiation round loses fields

- **Level / time:** Intermediate, 30 min
- **Skills:** `quote-negotiation-rounds` (`deep-clone.md`)
- **Outcome:** a checklist of what a cloned round does and does not carry.

```text
Outcome: List what a negotiation round clone keeps, blanks and resets, and what I must
  re-check before sending round two.
Skill:   use the quote-negotiation-rounds skill (deep-clone.md).
Scope:   read only first. On an org I own, one clone of a throwaway quote.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** clone a throwaway quote and compare the two records:
  `SELECT Name, Description, ExpirationDate FROM Quote WHERE Id IN ('<a>','<b>')`.
- **A strong answer includes:** the clone arrives as "<name> Copy"; `Description` and
  `ExpirationDate` come over blank; custom picklists and checkboxes revert to defaults;
  every round is approved from scratch; only one quote syncs per opportunity, and
  asynchronous opportunity sync blocks `createOrdersFromQuote`.
- **Go further:** why `ISCLONE()` and `/connect/pcm/deep-clone` are the wrong tools.

<a name="q5"></a>

### Q5. Design an approval dimension from a sign-off matrix

- **Level / time:** Expert, 90 min
- **Skills:** `advanced-approvals` (`matrix-modeling.md`), plus `docs/features/composable-quote-approvals.md`
- **Outcome:** a design on paper, not a build.

```text
Outcome: A customer's sign-off matrix: discount over 7/15/25 percent, margin under
  55/50/45 percent, net value over 2M/8M. Turn it into levels, Number values, chains,
  steps and approvers, and list the records I would add to the shipped quote approval.
Skill:   use the advanced-approvals skill (matrix-modeling.md).
Scope:   read only; do not change an org or any file. Design only.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** read the shipped flow and level calculation; then Lab 3.2 for a
  real submission. Queries: `SELECT RLM_Approval_Level__c, RLM_Approval_Status__c FROM Quote`,
  `ApprovalSubmission`, `ApprovalWorkItem` (`Status`, `ApprovalChainName`).
- **A strong answer includes:** reduce every condition to one Number or Text value;
  serial chain for levels that need the levels below, separate chain names for parallel
  dimensions; the nine-step recipe in "Adding A New Approval Dimension"; submit through
  the invocable `RLM_AA_Submit_Approval` after a reprice; verify with a real submission,
  not Preview; Smart Approvals take Number or Text only, with no NOT operator.
- **Go further:** the amendment-quote caveats (delta quantity, `QuoteAccountId` against
  `AccountId`).

<a name="q6"></a>

### Q6. Approval after a negotiation round

- **Level / time:** Advanced, 40 min
- **Skills:** `advanced-approvals`, `quote-negotiation-rounds` (`internal-round.md`)
- **Outcome:** what must be re-approved, and how to gate an internal-only round.

```text
Outcome: Round two changes only the payment terms. Say which approvals restart, and
  design an internal-only round that cannot be sent to the customer.
Skill:   use the quote-negotiation-rounds and advanced-approvals skills.
Scope:   read only; do not change an org or any file.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** Lab 3.2 covers approval submission. Compare `RLM_Payment_Terms__c`
  across the two rounds.
- **A strong answer includes:** each round is approved from scratch; there is no
  internal-only quote in Help, so you build the gate `[Repo: internal-round.md]`;
  `RLM_Approval_Level_Calc__c` is read-only for reps.
- **Go further:** what the gate must read so a rep cannot clear it.

---

## Order and fulfilment

<a name="o1"></a>

### O1. Predict the DRO plan for an amendment

- **Level / time:** Expert, 60 min
- **Skills:** `dro-plans` (`updates-and-runtime.md`)
- **Outcome:** step and edge counts for the plan an amendment creates.

```text
Outcome: Order 1 sold QB-MSG-STRT quantity 8. An amendment adds 4. Predict the plan the
  amendment creates: new plan or edit of the old one, full step set or delta, which
  lines decompose as Amend.
Skill:   use the dro-plans skill (updates-and-runtime.md).
Scope:   read only; do not change an org or any file.
Proof:   cite the files, tag each claim, mark which are measured on one org.
```

- **Verify in an org:** after Lab 5A, amend and activate on your own order (QB-MSG-STRT
  is a QB-COMPLETE component, and only top-level assets amend, so the amendment goes
  through the QB-COMPLETE bundle asset), then query
  `FulfillmentPlan` (`SourceIdentifier`) and `FulfillmentStep` (`State`, `StepType`,
  `ExecutionMessage`). Do not use `FulfillmentOrder.Status` as the signal.
- **A strong answer includes:** the measured amendment created a new plan with the full
  step set, not a delta; unchanged lines can decompose as Amend; renew lines decompose as
  Amend; step conditions on Sales Transaction Item tags evaluated False on a new sale, so
  use decomposition-rule conditions `[Measured, updates-and-runtime.md]`.
- **Go further:** the skill records an open contradiction between a live smoke and Help on
  milestone auto-completion. State which you saw.

<a name="o2"></a>

### O2. Design a decomposition for QB-COMPLETE

- **Level / time:** Expert, 60 min
- **Skills:** `dro-plans` (`objects-and-relationships.md`, `authoring-and-deployment.md`)
- **Outcome:** a decomposition design as a table, not a data load.

```text
Outcome: Which QB-COMPLETE components need a decomposition rule, which technical
  products, which step groups, and which steps wait for a person.
Skill:   use the dro-plans skill.
Scope:   read only; design on paper. Do not load data.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** compare with the shipped files in
  `datasets/sfdmu/qb/en-US/qb-dro/`: `ProductFulfillmentDecompRule.csv`,
  `ProductFulfillmentScenario.csv`, `FulfillmentStepDefinition.csv`,
  `FulfillmentStepDependencyDef.csv`.
- **A strong answer includes:** you author configuration only; DRO generates
  `FulfillmentPlan` and `FulfillmentStep` at run time; Account scope and Order scope behave
  differently.
- **Go further:** where a plan is held by a point of no return and what freeze and
  unfreeze (`freezeSalesTransaction`, `unfreezeSalesTransaction`) change.

<a name="o3"></a>

### O3. Amend an order that is still in flight

- **Level / time:** Expert, 45 min
- **Skills:** `dro-plans`, `asset-lifecycle-changes`
- **Outcome:** what an amendment does to a plan that has not finished.

```text
Outcome: An order has a plan in progress when the customer asks to cancel one line.
  Say what can be done, what the point of no return flag changes, and what compensation
  steps exist.
Skill:   use dro-plans and asset-lifecycle-changes.
Scope:   read only; do not change an org or any file.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** only on a throwaway order of your own. Read the step states before
  and after. A QB-COMPLETE component such as QB-MSG-STRT changes through the bundle's
  top-level asset, since only top-level assets amend or cancel.
- **A strong answer includes:** Freezing is not Frozen; Amend and Cancel step groups
  provide compensation; a plain asset amend is still accepted after a PONR flag
  `[Measured, updates-and-runtime.md]`.
- **Go further:** say what you would tell the customer, and what you could not promise.

---

## Assets and lifecycle

<a name="a1"></a>

### A1. Where does the price land on a lifecycle line

- **Level / time:** Advanced, 40 min
- **Skills:** `asset-lifecycle-changes` (`prices-renewals-credits.md`)
- **Outcome:** a table of where to read the price for each line kind.

```text
Outcome: For amend-add, negative amend, cancel and renew lines, say which object holds
  the price, and which holds the attributes.
Skill:   use the asset-lifecycle-changes skill (prices-renewals-credits.md).
Scope:   read only; do not change an org or any file.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** `SELECT QuoteLineItem.StartDate, Quantity, NetUnitPrice FROM
  QuoteLineDetail WHERE QuoteLineItem.QuoteId = '<id>'` on the negative-amend, cancel and
  renewal quotes from Lab 6.2 and 6.3.
- **A strong answer includes:** price is on `QuoteLineDetail` or `OrderItemDetail` for
  renewal, cancel and negative amend; read attributes as well as prices; amend, renew and
  cancel act on top-level assets only.
- **Go further:** look at the asset of a reduction dated ahead (the −1 of Lab 6.2, if you gave it a
  later date). `Asset.CurrentQuantity` keeps the old quantity until that date; the state periods already show both.

<a name="a2"></a>

### A2. Cancellation credit by selling model

- **Level / time:** Advanced, 45 min
- **Skills:** `asset-lifecycle-changes` (`prices-renewals-credits.md`), `billing-operations`
- **Outcome:** predicted credits for an Evergreen and a Term Defined asset.

```text
Outcome: Cancel a Term Defined asset and an Evergreen asset part way through. Predict
  the credit on the quote and the credit on the invoice, and why they differ.
Skill:   use asset-lifecycle-changes and billing-operations.
Scope:   read only first. On an org I own, one cancellation each. Never post an invoice.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** this needs an Evergreen asset with a draft invoice in its current
  period: the `lab6-evergreen` fixture ([Workshop lab fixtures](lab-fixtures.md#the-fixtures)). Read the cancellation `QuoteLineDetail`; read draft
  invoice lines only.
- **A strong answer includes:** Evergreen shows one period on the quote but the invoice
  credits by the day; Term Defined credit is quantity times net unit price times remaining
  periods counted from the asset start (measured -10,510.03 against -10,518.95, the
  difference being proration) `[Measured, prices-renewals-credits.md]`.
- **Go further:** why a leap-year day can move the figure `[inferred]`.

<a name="a3"></a>

### A3. What a renewal does to bundle components

- **Level / time:** Advanced, 45 min
- **Skills:** `asset-lifecycle-changes`, `renewal-asset-creation`
- **Outcome:** a prediction for a Term Defined bundle with an Evergreen component.

```text
Outcome: Predict the renewal of a Term Defined bundle that has an Evergreen component and
  a one-time component: which assets are reused, which lines carry quantity 0.
Skill:   use asset-lifecycle-changes (prices-renewals-credits.md).
Scope:   read only first. Test data only on an org I own.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** this needs an activated QB-COMPLETE Term Annual order with a
  QB-MSG-STRT Evergreen Monthly child and a QB-TRN-FUND one-time child: the `bank-mixed`
  fixture ([Workshop lab fixtures](lab-fixtures.md#the-fixtures)). Read `Asset`,
  `AssetStatePeriod`, and the renewal quote lines.
- **A strong answer includes:** a one-time renewal gives quantity 0; Term Defined bundles
  renew in place (same assets, "Change / Renewals"); Evergreen components come back "No
  Change" at quantity 0, so uplift them with a price amendment dated on the renewal start
  after the renewal order is activated.
- **Go further:** for building the test data see the `renewal-asset-creation` skill.

<a name="a4"></a>

### A4. Constraints apply to amendments

- **Level / time:** Advanced, 30 min
- **Skills:** `asset-lifecycle-changes`, `constraint-models`
- **Outcome:** a prediction of whether an amendment is refused by a rule.

```text
Outcome: The shipped rule requires QuantumBit Database when API Access Requests (AEH) is
  selected. An amendment removes the database. Predict the result and where the refusal
  shows.
Skill:   use asset-lifecycle-changes and constraint-models.
Scope:   read only first. Throwaway amendment on an org I own.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** on a QB-COMPLETE asset with QB-API-REQT and QB-DB, start the
  amendment in the UI and observe the configurator.
- **A strong answer includes:** the rule is
  `require(lineitems[APIAccessRequestsAEH], lineitems[QuantumBitDatabase], …)` in
  `ESDV_QuantumBitBundle_V1.ffxblob`, and the shipped CML has no asset-context relation,
  so it reasons only about the lines open in the configurator `[inferred]`; constraints apply to
  amendments `[Repo: asset-lifecycle-changes]`;
  state which parts of this you could not ground and mark them `[inferred]`.
- **Go further:** whether the same rule holds for a swap or cancel.

<a name="a5"></a>

### A5. Backdated change and billing

- **Level / time:** Expert, 45 min
- **Skills:** `rlm-business-apis` (`backdated-asset-lifecycle.md`), `billing-operations`
- **Outcome:** what a backdated amendment does to invoicing.

```text
Outcome: An amendment is backdated a few days, on or after the asset's start date.
  Predict asset periods and what billing must catch up.
Skill:   use rlm-business-apis (backdated-asset-lifecycle.md).
Scope:   read only; do not change an org or any file.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** use the Lab 6.1 `QB-API-PROD` asset (the Lab 3.3 +2 amendment is
  only a quote). Backdate within its lifetime: the date must be on or after the asset's
  start date, and a training org lasts 14 days. Read `AssetStatePeriod` and
  `BillingSchedule`. Do not generate or post invoices.
- **A strong answer includes:** cites the skill file rather than asserting. The skill
  measured the invoice side on `QB-API-PROD` (2026-10-28 runs): billing aligns to the
  backdated date, prorates, and credits periods already invoiced, and a negative invoice
  posts as a credit memo. That part needs posted invoices, so on a training org it stays
  prediction-only.
- **Go further:** list the catch-up options billing-operations names.

---

## Usage, billing and collections

<a name="u1"></a>

### U1. Model a usage overage with grants and rate cards

- **Level / time:** Expert, 90 min
- **Skills:** `usage-consumption` (`usage-setup.md`), `rate-management`
- **Outcome:** a worked rating calculation and the setup that produces it.

```text
Outcome: A customer has a 25,000 token commitment at 10 percent off and a 10,000 token
  anchor grant, and uses 76,500 tokens. Predict drawdown order, the overage quantity and
  its price, then list the policies, grants and rate cards needed.
Skill:   use usage-consumption and rate-management.
Scope:   read only; do not change an org or any file.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** the repo's worked example (`docs/guides/qb-consumption-demo-scenarios.md`)
  gives commitment 27,777.78 raw at 0.90, anchor grant 10,000 raw, overage 38,722.22 raw
  times 0.90 = 34,850. Compare yours. The same document flags scenario 6's drawdown figure as
  predating the current pack grant sizes (this worked example is scenario 7), so treat
  the numbers as a method check. Read
  `RateCard` (`Name`, `Type`, `EffectiveFrom`, `EffectiveTo`) and
  `ProductUsageResourcePolicy` as in Lab 4.3.
- **A strong answer includes:** commitment drains first; `UsageRatableSummary.OverageQuantity`
  mirrors `TierQuantity`; per-resource split is non-deterministic; rates sit on rate card
  entries (Base or Tier); a price book must point at the card; entries start Draft; only an
  Anchor product may carry an overage policy; drawdown order defaults to Expiring First.
- **Go further:** pick the commitment policy (Bounded Object Rate or Lowest Commitment Rate)
  and show how the price changes.

<a name="u2"></a>

### U2. Why is rated usage zero

- **Level / time:** Advanced, 45 min
- **Skills:** `usage-consumption`, `troubleshooting` (`usage-and-billing-errors.md`)
- **Outcome:** a diagnostic order for zero rated usage with no error.

```text
Outcome: Usage was recorded and rating shows zero with no error. List the causes in the
  order to check.
Skill:   use usage-consumption and troubleshooting.
Scope:   read only; do not change an org or any file.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** not measurable on a training org: the workshop never records or
  rates usage, and `scripts/apex/validateRatedUsage.apex` needs rated usage and has its
  period hard-coded to 2026-06-01 → 2026-06-30. Treat it as prediction-only, or as a
  facilitator-org demo. Read the script before running it, and run it only on an org you
  own.
- **A strong answer includes:** zero with no error means an ordering problem; the order is
  build the asset, record usage into a PAST period against the anchor asset, then
  orchestrate, once per period, possibly several times; rating batch jobs are the `_v4`
  versions in 264 `[Repo: docs/guides/usage-consumption-runbook.md]`.
- **Go further:** usage records will not delete in any order (circular graph). Say how
  that shapes how you test.

<a name="u3"></a>

### U3. Billing frequency against the selling model

- **Level / time:** Advanced, 40 min
- **Skills:** `billing-setup`
- **Outcome:** a refusal explained and fixed on paper.

```text
Outcome: A Term Annual line is placed with monthly billing and refused. Explain why, and
  what must exist for it to be accepted.
Skill:   use the billing-setup skill.
Scope:   read only; do not change an org or any file.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** Lab 4.1 covers billing setup. Read the billing treatment on the
  line's product.
- **A strong answer includes:** a frequency that differs from the pricing term needs an
  Active billing treatment with `CanChangeBillingFrequency`; Term and Evergreen lines
  placed through the API need a frequency; one-time lines take no frequency or milestone plan.
- **Go further:** where the shipped quote approval reads payment terms.

<a name="u4"></a>

### U4. Draft invoice, tax and what not to post

- **Level / time:** Advanced, 45 min
- **Skills:** `billing-operations` (`invoicing.md`, `tax.md`)
- **Outcome:** a safe plan for inspecting an invoice with tax.

```text
Outcome: Plan how to produce and read a draft invoice with estimated tax, and what I
  must not do. Never post.
Skill:   use billing-operations (invoicing.md, tax.md).
Scope:   read only first. On an org I own, one on-demand draft only. Never post.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** Lab 4.2 is the run. Read `Invoice` and `InvoiceLineTax`.
- **A strong answer includes:** Draft against Posted means estimated against actual tax;
  deleting a posted invoice is risky, void instead; convert synchronous automation before
  the first run; the tax engine is chosen per product; `tax` is on, `quote_est_tax` is off
  by default.
- **Go further:** what would differ between a draft and a posted invoice.

<a name="u5"></a>

### U5. Plan a collections workshop

- **Level / time:** Advanced, 60 min
- **Skills:** `collections`, `billing-operations`, `billing-payments`
- **Outcome:** a one-page plan with data and permissions prepared.

```text
Outcome: Plan a two-hour collections workshop on a training org: what exists, what I
  must seed, who needs which licence, and the traps in reading the data.
Skill:   use the collections skill (setup-and-operate.md, permissions-and-personas.md).
Scope:   read only; do not change an org or any file. Plan only.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** read `CollectionPlan` counts and the picklists on a build.
- **A strong answer includes:** nothing seeds `CollectionPlan` rows; the build seeds reasons
  CPR01 to CPR05 and the case matrix (`scripts/apex/seedCollectionsCaseMatrix.apex`);
  `DaysPastDue` is not calculated; the `Status` and `CollectionPlanSegment` picklists ship
  empty; the closing flow ships Draft; the specialist needs the Billing Advanced license;
  a plan holds at most ten invoices at a time; unreadable is not zero; campaign email
  needs Data 360 and Marketing Cloud Growth.
- **Go further:** design a promise to pay (`PaymentSchedule` of type PromiseToPay).

---

## Contracts and documents

<a name="c1"></a>

### C1. Quote to contract and the validation trap

- **Level / time:** Advanced, 40 min
- **Skills:** `salesforce-contracts`
- **Outcome:** the setup chain and why Create Order is refused after `createContract`.

```text
Outcome: List the contracts setup chain in order and explain why an order cannot be
  created straight after createContract.
Skill:   use the salesforce-contracts skill (setup-and-diagnostics.md).
Scope:   read only; do not change an org or any file.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** `SELECT Id, ValidationResult FROM Quote WHERE Id = '<id>'` after a
  contract is created from a throwaway quote.
- **A strong answer includes:** the chain is feature and licence, settings and
  permissions, contract type and state, then content; `clm` is on but `clm_data` is off,
  so no clause bodies are seeded; with `clm` on, the build turns the Context Service for
  Contracts setting on (task `enable_clm_context_service`, step 1 of
  `extend_context_definitions` in `cumulusci.yml`); the order contract flow
  `RLM_Order_Contract_Creation_and_Association` ships Draft; after `createContract`
  `ValidationResult` is `TransactionIncomplete` until a Force reprice.
- **Go further:** the start date defaults to the GMT date. Say when that bites.

<a name="c2"></a>

### C2. Document template, two mappers

- **Level / time:** Advanced, 60 min
- **Skills:** `document-generation`, `odt-authoring`
- **Outcome:** a token-to-field map and the two ODT names.

```text
Outcome: Design a quote document with a repeating line table. Give the tokens, the
  Extract and Transform names, and the order of checks if the output is blank.
Skill:   use document-generation (troubleshooting.md, architecture-and-tokens.md).
Scope:   read only; do not change an org or any file. Design only.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** the repo scripts in `scripts/docgen/` (for example
  `docgen_template_extract_tokens.py`, `docgen_odt_inspect_hierarchy.py`) check a template
  and its mappers. Read their usage first.
- **A strong answer includes:** a template needs two ODT names (Extract and Transform);
  token syntax `{{Field}}` and `{{#Section}}...{{/Section}}`; ODT names are alphanumeric
  only; deactivate before edits; two multi-record sequences at one level give an N by M
  product, so nest the child under its parent.
- **Go further:** one user gets an empty frame-only PDF while an admin's run is full. The
  skill records when it happens, what was tried and a workaround. The cause is not known.

<a name="c3"></a>

### C3. A dynamic image that does not render

- **Level / time:** Intermediate, 30 min
- **Skills:** `document-generation` (`dynamic-images.md`)
- **Outcome:** the image contract and a fault list.

```text
Outcome: A logo token is consumed but no image appears. List the causes in order.
Skill:   use document-generation (dynamic-images.md).
Scope:   read only; do not change an org or any file.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** check the Transform output for `src`, `width` and `height`.
- **A strong answer includes:** all three fields are mandatory; `src` must be the
  ContentDocument id (069), not ContentVersion (068) or a title; the Integration User needs
  access to the file; the process must use the Advanced version type. The skill's 256
  threshold is marked `[inferred]` in the 264 snapshot, so say so.
- **Go further:** the fallback for older orgs, and why it is a fallback.

---

## Day 2 and troubleshooting

<a name="x1"></a>

### X1. Which procedure actually ran

- **Level / time:** Intermediate, 30 min
- **Skills:** `pricing-procedures`, `expression-sets`
- **Outcome:** how to prove which procedure priced a line.

```text
Outcome: Two procedures exist with similar names. Prove which one priced a line.
Skill:   use the pricing-procedures skill.
Scope:   read only; do not change an org or any file.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** Revenue Settings (see Lab 1.2), then the waterfall (P1).
- **A strong answer includes:** the name is not evidence; there are three separate
  selections (Revenue Settings, Salesforce Pricing Setup, Product Discovery Settings).
- **Go further:** the script `skills/expression-sets/scripts/list_expression_sets.py` with
  `--type PricingProcedure --versions`.

<a name="x2"></a>

### X2. Who may refresh, and review a headless refresh

- **Level / time:** Advanced, 40 min
- **Skills:** `decision-tables` (`refresh-permissions.md`), `headless-org-operations`
- **Outcome:** a review of a refresh script against the rules.

```text
Outcome: Review a refresh script a colleague wrote. It loops and refreshes every table
  every minute. List what is wrong and write the safe version in prose.
Skill:   use decision-tables and headless-org-operations.
Scope:   read only; do not change an org or any file.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** do not run the colleague's script. Check
  `SELECT DeveloperName, Status, LastSyncDate FROM DecisionTable` instead.
- **A strong answer includes:** the refresh action is admin-only with measured exceptions;
  hourly pools (40 Standard, 60 Advanced); refresh returns before the tables are fresh;
  "Not comparable" is a refusal, not stale; `DecisionTable` is a setup object, so no Apex
  DML; use `DeveloperName` because `MasterLabel` is constant.
- **Go further:** how to wait until a refresh has finished, given that a "Not comparable" table never reports Fresh.

<a name="x3"></a>

### X3. Troubleshooting ladder from an error text

- **Level / time:** Advanced, 45 min
- **Skills:** `troubleshooting`, `pricing-debug` (`symptoms.md`)
- **Outcome:** an ordered ladder for three symptoms.

```text
Outcome: For (a) a plausible wrong price with no error, (b) "Price revision applied
  twice", (c) "We couldn't find the default pricing procedure", give the most likely
  cause, the confirming check and the fix.
Skill:   use troubleshooting and pricing-debug.
Scope:   read only; do not change an org or any file.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** the symptom table in `pricing-debug` (`symptoms.md`).
- **A strong answer includes:** (a) a stale decision table, (b) an active procedure plan
  (off by default here), (c) the procedure selection; run `cci task run validate_setup -o auto_fix false -o auto_fix_robot false`
  first (the plain task can install Robot packages) (without CumulusCI, check `sf --version`, `sf plugins` and
  `sf org display --target-org <sf alias>`), and use the SF alias, not the CCI alias (`beta` against `rlm-base__beta`).
- **Go further:** map each symptom to the build step that would have caused it.

<a name="x4"></a>

### X4. Compare Help with measured behaviour

- **Level / time:** Advanced, 40 min
- **Skills:** `revenue-cloud-docs`, `product-catalog-modeling` (`SKILL.md`, `bundles-and-cardinality.md`)
- **Outcome:** one claim settled, with the test.

```text
Outcome: Pick a claim from product-catalog-modeling (SKILL.md or
  bundles-and-cardinality.md) that conflicts with Help. Quote both, name
  the release of each, and design the shortest test that settles it on my org.
Skill:   use revenue-cloud-docs and product-catalog-modeling.
Scope:   read only; do not change an org or any file.
Proof:   quote the Help sentence with its article id; tag each claim.
```

- **Verify in an org:** the Help snapshot is under `docs/salesforce/264/help/articles/`.
  Run your test on a throwaway record. See Lab 1.3 for the method.
- **A strong answer includes:** the skill records Help against measured behaviour for
  `Product2.Type` conversion (simple to Bundle accepted, the reverse refused) and for
  nesting in static bundles. The org wins; report the result.
- **Go further:** file the difference as a gap (see keep learning).

---

## Planning and extending the library

<a name="i1"></a>

### I1. A golden test from a worked example

- **Level / time:** Advanced, 45 min
- **Skills:** `implementation-planning` (`golden-tests.md`, `prediction-checks.md`)
- **Outcome:** one golden test with expected values and the live check.

```text
Outcome: From a worked example in a customer's pricing text (invent a QuantumBit one),
  write a golden test: inputs, expected net price, which skill settles each rule, and
  how I check it in the org.
Skill:   use implementation-planning (golden-tests.md).
Scope:   read only; do not change an org or any file. No customer data.
Proof:   cite the files, tag each claim, mark anything inferred.
```

- **Verify in an org:** build the quote and compare the net price.
- **A strong answer includes:** the expected value comes from the source, not from the
  platform; each rule is tied to a skill, to Help, or to a live check.
- **Go further:** record the result in a prediction ledger and mark what failed.

<a name="i2"></a>

### I2. Audit a skill's claim tags

- **Level / time:** Intermediate, 45 min
- **Skills:** `skill-authoring`, any domain skill
- **Outcome:** a list of untagged or `[Open]` claims in one skill.

```text
Outcome: Pick one sub-file. List every claim with no tag, every [inferred] and every
  [Open], and say which a live test would settle.
Skill:   use the skill-authoring skill and the sub-file.
Scope:   read only; do not change any file.
Proof:   cite line references, mark my own reading as inferred.
```

- **Verify in an org:** pick one `[Open]` and test it on a scratch org.
- **A strong answer includes:** distinguishes missing tags from missing evidence.
- **Go further:** draft the contribution (see I3).

<a name="i3"></a>

### I3. Write a contribution

- **Level / time:** Advanced, 60 min
- **Skills:** `skill-authoring`, `doc-consistency`
- **Outcome:** a ready-to-review change for one gap you measured.

```text
Outcome: Draft an edit to one skill sub-file that records a measurement from my org,
  with date, release, org kind and the verify query.
Skill:   use skill-authoring and doc-consistency.
Scope:   edit only a branch of my own clone. Do not commit to main. No customer data.
Proof:   cite the files, tag the new claim [Measured: date, release, org kind].
```

- **Verify in an org:** run the verify query you add, once, on a clean record.
- **A strong answer includes:** follows the skill's Quick Rules, DO NOT, Entry Conditions,
  Examples and Validation Checks sections; regenerates the manifest if a skill's metadata
  changed; changes go through a branch and a pull request, never to `main`.
- **Go further:** read `CONTRIBUTING.md` and `REVIEW.md` and apply them to your own draft.
