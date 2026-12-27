# Proration (`Proration`) and Subscription Price (`SubscriptionPricing`)

> Release 264 / API v68.0. Sources: `ind.pricing_subscription_pricing_proration.htm`,
> `ind.pricing_add_the_subscription_price_proration_element.htm`,
> `ind.pricing_configure_proration_settings.htm`, `ind.pricing_create_a_proration_policy.htm`,
> `ind.pricing_proration_variables.htm`, `ind.pricing_subscription_variables.htm`,
> `ind.pricing_*_proration_examples*.htm`, `ind.pricing_configure_product_selling_model_for_your_products.htm`;
> shipped XML: `RLM_DefaultPricingProcedure` (also PRM Disti and Recalc procedures);
> verified against the platform (264) (formal parameters, input validation, One Time / Evergreen shortcut);
> One Time lines priced headless on a used 264 Enterprise scratch build on 2026-12-24; Evergreen lines, saved One Time
> quote lines and a failed Term Defined line on a second one the same day.

Two paired elements. **Proration** turns a date range + billing period into a multiplier
(`PricingTermCount`). **Subscription Price** multiplies unit price x quantity x that multiplier
into the line total and the per-unit subscription price. [Help] Selling models, proration policies
and Help's period examples: [`../../../pricing-setup/references/proration-and-selling-models.md`](../../../pricing-setup/references/proration-and-selling-models.md).

## When to use it
- Use for time-based pricing of term-defined and evergreen subscription lines: mid-period
  start, cancel, amend. [Help: ind.pricing_subscription_pricing_proration.htm]
- Always pair them: Proration emits `PricingTermCount`, Subscription Price consumes it. [Help]
- One-time lines: no proration needed; the repo still routes them through a Subscription Price
  step with a constant multiplier of 1 (see Metadata shape). [Repo]
- Don't use it to apply discounts or uplifts; see [Price Revision](./price-revision.md).

## Configuration

### Proration element
| Builder field | Parameter name | Type | Required | Notes |
|---|---|---|---|---|
| Effective From | `EffectiveFrom` | input var | yes | Start of the priced period. [Help][Repo] |
| Effective To | `EffectiveTo` | input var | conditional | [Platform behaviour, traced] optional on its own, but the line fails unless `EffectiveTo` **or** (`SubscriptionTerm` and `SubscriptionTermUnit`) has a value.  Repo binds `itemTransientEndDate` on the evergreen step and `EffectiveTo` on the term-defined step. [Repo] |
| Proration Period | `ProrationPeriod` | input var | yes | Billing period unit; repo binds `PricingTermUnit`. Help example binds `PricingTermUnit` too. [Help][Repo] |
| Start Proration Period | `StartProrationPeriod` | input var | yes | `AlignToCalendar`, `Anniversary`, `DayOfPeriod`, `LastDayOfPeriod`: the full set accepted by the period-boundary enum and its error text [Platform behaviour, traced]. Help (`ind.pricing_subscription_variables.htm`) names the fourth value `EndOfPeriod`, which is not in that enum: bind `LastDayOfPeriod`. |
| Start Proration Period Day | `StartProrationPeriodDay` | input var | no [Platform behaviour, traced] | Used only when Start Proration Period = `DayOfPeriod`. [Help] |
| Start Proration Period Month | `StartProrationPeriodMonth` | input var | no [Platform behaviour, traced] | Same; annual only. [Help] |
| Allow Partial Proration Periods | `AllowPartialProrationPeriods` | input var | yes | False = partial usage rounds up to a full period. [Help] |
| Selling Model Type | `SellingModelType` | input var | no [Platform behaviour, traced] | Validated only when set (must be a valid selling model type). Help binds the tag `ProductSellingModel`, repo binds `SellingModelType`: the parameter name is fixed, the bound tag is your choice; either works if the tag carries the type. [Help][Repo][Platform behaviour, traced] |
| Subscription Term | `SubscriptionTerm` | input var | no [Platform behaviour, traced] (see Effective To) | Repo binds `ItemSubscriptionTerm`. [Repo] |
| Subscription Term Unit | `SubscriptionTermUnit` | input var | no [Platform behaviour, traced] | Same bound-tag choice: repo `PricingTermUnit`, Help `ItemSubscriptionTermUnit`. Must be a valid term unit when set. [Platform behaviour, traced] |
| Time Period | `TimePeriod` | input var | no | [Platform behaviour, traced] Offered only when the org may customize proration time periods; validated when set. Not shipped. |
| Proration Multiplier | `ProrationMultiplier` | output var | yes | Repo binds `PricingTermCount`. Tick Include in Output. [Help][Repo] |
| (Real time) | `IsRealTime` | literal | no | `false` in repo. [Repo] |


### Subscription Price element
| Builder field | Parameter name | Type | Required | Notes |
|---|---|---|---|---|
| Quantity | `Quantity` | input var | yes | `LineItemQuantity`. [Help][Repo] |
| Proration Multiplier | `ProrationMultiplier` | input var | yes | `PricingTermCount`, or a Literal-style constant `PricingTermCountValueOneConstant` for no-proration lines. [Help][Repo] |
| Net Unit Price | `NetUnitPrice` | input var | yes | Unit price input. Help binds `ListPrice`; repo binds `InputUnitPrice` / `NetUnitPrice` (post-discount price). [Help vs Repo] |
| Total Subscription Price | `TotalSubscriptionPrice` | output var (Currency) | yes | Repo binds `ItemNetTotalPrice` or `TotalLineAmount`. [Help][Repo] |
| Subscription Net Unit Price | `SubscriptionNetUnitPrice` | output var | yes | Repo binds `InputUnitPrice` / `NetUnitPrice`. [Repo] |
| Hide waterfall | `HideWaterfall` | literal | no | `false` in repo. [Repo] |
| (Real time) | `IsRealTime` | literal | no | `false`. [Repo] |

`ProductId` / `ProductSellingModelId` are **not** parameters of either element [Platform behaviour, traced]; the shipped
steps do not carry them (they appear on ListPrice, discount and bundle steps, where lookup columns
become parameters). Proration has no lookup table. Extra outputs can be added in sections. [Platform behaviour, traced][Repo]
`ProrationMultiplier` is Numeric. Quantity, Proration Multiplier and Net Unit Price as required inputs of Subscription Price: [inferred] from Help and the shipped steps (the platform parameter declarations for this element were not re-read).

## Placement and ordering
- Proration must run **before** Subscription Price in the same line scope: the multiplier
  must exist when Subscription Price reads it. [Repo: in the term-defined and evergreen proration groups Proration is seq 2 and Subscription seq 3]
- Both sit after the discount/price steps they depend on (Net Unit Price must be final
  before Subscription Price multiplies). Cross-element order: `../procedure-anatomy-and-ordering.md`.
- Repo pattern: separate `ListGroup` parents per selling model, each holding a BKM pair, with
  a filter on the line's selling model type. [Repo]
  - `Apply prorated pricing to term-defined lines` -> proration multiplier + prorated price.
  - `Apply prorated pricing to evergreen lines` -> same pair, but `EffectiveTo` is bound to `itemTransientEndDate`.
  - A fallback Subscription Price step for lines with neither type (constant multiplier 1).
- Pricing Setting must come first to supply the line item and price waterfall. [Help]

## Rules and limits
- [Platform behaviour, traced] Per-line input validation (error codes): end date or term+unit missing
  (`END_DATE_MISSING`: logged when neither an end date nor a subscription term with its unit is provided; a term of 0 counts as not provided [Platform behaviour, traced]), invalid `ProrationPeriod`
  (`INVALID_PRORATION_PERIOD`: "Enter a valid period either Months, Quarterly, Semi-Annual or Annual." Fires when the bound value is not a selling-model term unit; the check accepts Daily, Weekly, Months, Quarterly, Semi-Annual and Annual even though the message lists only four. Checks run in order: end date, `ProrationPeriod`, `StartProrationPeriod`, then the optional ones [Platform behaviour, traced]), invalid
  `StartProrationPeriod` (`INVALID_PERIOD_BOUNDARY`: "Enter a start proration period with one of these values: AlignToCalendar, Anniversary, DayOfPeriod, or LastDayOfPeriod." [Platform behaviour, traced]), invalid `SellingModelType` (`INVALID_SELLING_MODEL_TYPE`: Evergreen, OneTime or TermDefined [Platform behaviour, traced]), month
  (`INVALID_PERIOD_BOUNDARY_MONTH`: "Enter a start month." [Platform behaviour, traced]), term unit, time period. The line is logged as failed and not prorated.
  `ProrationPeriod` and `SubscriptionTermUnit` are checked against the selling model term units.
- [Platform behaviour, traced] **One Time and Evergreen shortcut:** if `SellingModelType` is One Time or Evergreen and the
  Pricing Setup default term count is set, the multiplier is that default (as text) and the engine is
  not called. Evergreen with no default is prorated normally; One Time with no default is **not**
  prorated (no multiplier produced by the engine). Skipped lines are ignored. The shortcut runs only
  after the input checks above pass, and only when a `SellingModelType` value is bound: a line with
  no selling-model tag is always prorated by the engine. The defaults are read once per step run
  and are set per type (Evergreen, One Time) in Pricing Setup. [Platform behaviour, traced]
- Proration policy applies only to **term-defined or evergreen** selling models. [Help: ind.pricing_create_a_proration_policy.htm]
- Setup -> Salesforce Pricing Setup: default **pricing term count** for Evergreen and One Time
  (numeric). Evergreen `1` = price is one billing period. [Help: ind.pricing_configure_proration_settings.htm]
  A stored default for the line's type bypasses the proration engine and is used directly as the term
  count; for One Time this was measured (3 on the page gave `PricingTermCount` 3, 0 gave 0, blank gave blank
  [Measured: 2026-12-24, 264, used Enterprise scratch build]).
  That needs a Proration step on the line, and the shipped default procedure sends no One Time line through one [Repo]
  ([where it comes from](#where-a-one-time-lines-term-count-comes-from)). Evergreen with no default: the count is computed from the dates (6 months gave 6 [Measured: 2026-12-24, 264, second used Enterprise scratch build]). One Time with no default:
  the Proration step gives the line no multiplier, so it is not prorated there; Help's "blank =
  computed dynamically" does not hold for One Time [Platform behaviour, traced].
- Month precision [Help: ind.pricing_proration_variables.htm] says a partial month is rounded to the nearest whole
  number in that mode. Traced: with Allow Partial Proration Periods off the count is whole periods (a touched partial
  period counts as 1); with it on, only the first and last period are fractional (days used over that period's actual
  days, e.g. 15 of 30 = 0.5) and interior periods stay whole [Platform behaviour, traced, annual frequency]. Rounding to
  the nearest whole number was not traced and is unresolved. Month-plus-day proration is supported for any frequency. [Help]
- Remainder Strategy (policy): put the rounding remainder in the first or last period so
  period amounts sum to the original ($100/3 -> 33.34/33.33/33.33 or 33.33/33.33/33.34). [Help]
- If "Allow partial proration periods" is off, the engine charges the full pricing period. [Help]
- Leap years: end-of-month anniversaries move to the latest valid day of the next period. [Help: leap-year examples]
- Permission to build: Salesforce Pricing Design Time. [Help]
- Pricing Setup term counts are numeric only; One Time `12` = the price covers 12 periods [Help]; not on the shipped procedure ([where it comes from](#where-a-one-time-lines-term-count-comes-from)). Policy: App Launcher > Proration Policies > New, type Standard Time Periods; tick Include in Output on element outputs. [Help]

### Product selling model interplay
| Selling model type | Behavior |
|---|---|
| One Time | Not a subscription; no proration policy. Default term count from Pricing Setup [Help]; the shipped procedure's One Time lines reach no Proration step [Repo], and the field changed nothing on the one line priced, headless ([where it comes from](#where-a-one-time-lines-term-count-comes-from)). |
| Term-Defined | Has an end date; prorated by Effective From/To. [Help] |
| Evergreen | Recurs until cancelled; term count default from Pricing Setup, no end date [Help]. The Proration element is what applies the default [Platform behaviour, traced: the shortcut above]; the shipped procedure sends an Evergreen line there only with partial proration on and a transient end date (tag `itemTransientEndDate`; a line's ordinary `EndDate` doesn't count), and gives `EvergreenPricingTermCountConstant` (1) to those with no transient end date or with partial proration false [Repo]. Measured both ways: [Where an Evergreen line's term count comes from](#where-an-evergreen-lines-term-count-comes-from). |

Assign a proration policy on the **Product Selling Model Option** (Price Book Entry -> Related ->
Product Selling Model Options), not on the product. Requires a price book entry. [Help]
`PricingTermUnit`, `StartProrationPeriod*`, `AllowPartialProrationPeriods` come from that option
via the context. [inferred from Help + repo bindings]

### Worked example (annual, anniversary vs calendar) [Help: ind.pricing_annual_proration_examples.htm]

Effective 2025-03-28 to 2026-02-04 (314 days), list price $800, Annual period.

| Start Proration Period | Allow partial | Term count | Price |
|---|---|---|---|
| Anniversary (Mar 28) | true | 314/365 = 0.860274 | $688.22 |
| Anniversary | false | 1.0 | $800.00 |
| AlignToCalendar (Jan 1) | true | 279/365 + 35/365 = 0.860274 | $688.22 |
| AlignToCalendar | false | each touched year = 1.0 -> 2.0 | $1,600.00 |

DayOfPeriod (day 5, month February): partial allowed 314/365 -> $688.22; not allowed 1.0 -> $800.00. Weekly (DayOfPeriod 1=Monday..7=Sunday): 75 days / 7 = 10.71 weeks, $12.01 x 12 x 10.71 = $1,543.36 per Help (the product as written is $1,543.53, so Help rounds differently or has a typo). [Help]
Price = list x term count. Other articles: `ind.pricing_semi_annual_proration_examples.htm`,
`ind.pricing_quarterly_proration_examples.htm`, `ind.pricing_monthly_proration_examples.htm`,
`ind.pricing_annual_proration_examples_for_leap_years.htm`,
`ind.pricing_monthly_proration_examples_for_leap_years.htm`, `ind.pricing_weekly_proration.htm`.
Simple case: $150/month, Dec 18-31 2021 = 14/31 = 0.4516 -> $67.74; Apr 18-Dec 17 2021 = 8 full months -> $1,200; qty 5 leap-year: Feb 10-May 9 2024 -> $2,234.98, Jan 18-May 17 2024 -> $3,000. [Help]

## Metadata shape
Parameters are `<customElement><parameters>` with `input`/`output`, `name`, `type`
(`Parameter` = variable binding, `Literal` = constant), `value`. [Repo]
```xml
<steps>
  <actionType>Proration</actionType>
  <customElement>
    <parameters><input>true</input><name>EffectiveFrom</name><output>false</output><type>Parameter</type><value>EffectiveFrom</value></parameters>
    <parameters><input>true</input><name>EffectiveTo</name><output>false</output><type>Parameter</type><value>EffectiveTo</value></parameters>
    <parameters><input>true</input><name>ProrationPeriod</name><output>false</output><type>Parameter</type><value>PricingTermUnit</value></parameters>
    <!-- StartProrationPeriod, StartProrationPeriodDay, StartProrationPeriodMonth,
         AllowPartialProrationPeriods, SellingModelType, SubscriptionTerm, SubscriptionTermUnit: same pattern -->
    <parameters><input>false</input><name>ProrationMultiplier</name><output>true</output><type>Parameter</type><value>PricingTermCount</value></parameters>
  </customElement>
  <name>Calculateprorationmultiplierfortermdefinedlines</name>
  <parentStep>Applyproratedpricingtotermdefinedlines</parentStep>
  <sequenceNumber>2</sequenceNumber>
  <stepType>BusinessKnowledgeModel</stepType>
</steps>
<steps>
  <actionType>SubscriptionPricing</actionType>
  <!-- Quantity<-LineItemQuantity, ProrationMultiplier<-PricingTermCount, NetUnitPrice<-NetUnitPrice;
       outputs TotalSubscriptionPrice->ItemNetTotalPrice, SubscriptionNetUnitPrice->NetUnitPrice;
       literals HideWaterfall=false, IsRealTime=false, sectionCount=0, selectedFunction=Get.
       Non-prorated groups: NetUnitPrice<-InputUnitPrice, total -> TotalLineAmount, unit -> InputUnitPrice -->
  <parentStep>Applyproratedpricingtotermdefinedlines</parentStep>
  <sequenceNumber>3</sequenceNumber>
  <stepType>BusinessKnowledgeModel</stepType>
</steps>
```
Sequence numbers are per parent group. Shipped in `RLM_DefaultPricingProcedure`: Proration = 2 and Subscription Price = 3 in each proration group; of the two non-prorated Subscription Price steps, the one for lines without term-defined or evergreen pricing is seq 3 and the one in the non-prorated term-defined/evergreen group is seq 2. [Repo]

## Shipped in this repo (snapshot)
| Procedure | Step name | What it does |
|---|---|---|
| `RLM_DefaultPricingProcedure` | `Calculateprorationmultiplierfortermdefinedlines` | Proration, `EffectiveTo<-EffectiveTo` |
| same | `Calculateprorationmultiplierforevergreenlines` | Proration, `EffectiveTo<-itemTransientEndDate` |
| same | `Calculateproratedpricefortermdefinedlines` / `...forevergreenlines` | Subscription Price |
| same | `Calculatesubscriptionpriceforlineswithouttermdefinedorevergreenpricing` | Subscription Price, constant multiplier |
| `RLM_PRM_DISTI_Pricing_Procedure`, `RLM_Revenue_Management_Recalc_Procedure` | same six steps, same parents, same sequence numbers (checked against both XML files) | Identical pattern |

Full list (all three procedures; parent group, seq): [Repo, checked against the XML]

| Step | actionType | Parent group | Seq |
|---|---|---|---|
| `Calculateprorationmultiplierfortermdefinedlines` | `Proration` | `Applyproratedpricingtotermdefinedlines` | 2 |
| `Calculateproratedpricefortermdefinedlines` | `SubscriptionPricing` | same | 3 |
| `Calculateprorationmultiplierforevergreenlines` | `Proration` | `Applyproratedpricingtoevergreenlines` | 2 |
| `Calculateproratedpriceforevergreenlines` | `SubscriptionPricing` | same | 3 |
| `Calculatesubscriptionpricefortermdefinedandevergreenlines` | `SubscriptionPricing` | `Applynonproratedpricingtotermdefinedandevergreenlines` | 2 |
| `Calculatesubscriptionpriceforlineswithouttermdefinedorevergreenpricing` | `SubscriptionPricing` | `Applynonproratedpricingforlineswithouttermdefinedorevergreenpricing` | 3 |

`RLM_Price_Distribution_Procedure`, `RLM_ProductDiscoveryPricingProcedure` and every other procedure under `force-app`, `post_procedureplans`, `post_prm_pricing`: none. Each of the three procedures above has 6 such steps; none carries a condition.

Snapshot. Discover: `python3 skills/expression-sets/scripts/describe_expression_set.py --target-org <sf_alias> --developer-name <name> --params`

## Verify
- Builder Simulate: set Effective From/To, Quantity; check the price waterfall shows the
  subscription step and the multiplier (Help table: $150, Dec 18-31 -> $67.74). [Help]
- Compare `Allow partial` true/false and each Start Proration Period against the examples. [Help]
- Persisted: `SELECT PricingTermCount, NetUnitPrice, TotalPrice FROM QuoteLineItem WHERE QuoteId='<id>'`
  (field availability inferred; confirm via describe).

## Troubleshooting
| Symptom | Cause | Fix |
|---|---|---|
| Multiplier always 1 | No proration policy on the selling model option, or `AllowPartialProrationPeriods` false | Assign policy; tick allow partial [Help] |
| Total is unit price only | Subscription Price not reading `PricingTermCount`, or Proration runs after it | Fix binding and order |
| Wrong period boundaries | `StartProrationPeriod` mode mismatch (Anniversary vs AlignToCalendar) | Compare to examples |
| Day/Month ignored | Only used for `DayOfPeriod` | Set mode to DayOfPeriod [Help] |
| Evergreen price covers wrong # periods | The procedure's `EvergreenPricingTermCountConstant` on a line with no transient end date (`itemTransientEndDate`) or with partial proration false [Repo]; otherwise the Pricing Setup Evergreen term count [Help] | Check the constant first. Setting or blanking the field helps only a line that reaches the Proration step; a saved quote line stayed at 1 whatever the field held [Measured: 2026-12-24, 264, second used Enterprise scratch build] |
| Policy cannot be assigned | Selling model is One Time | Use term-defined or evergreen [Help] |

## PricingTermCount as a proration check

Read `PricingTermCount` on the priced line to confirm proration, not only the price. Renewal on a yearly selling model [Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build]: 6 months gave 0.4959, 18 months 1.4973, a 12-month term 1. With no dates on the line the unit is swapped (6 Months became 6 years, `PricingTermCount` 6). An evergreen line priced with `PricingTermCount` 1.

## Related
- `ind.qocal_ramp_schedule_with_trial_and_proration_segments.htm` covers the Create Ramp Schedule flow (TRIAL and PRORATED segment types), not this element; see ../../../ramped-quotes/SKILL.md.
- Generic lifecycle (Connect CRUD, activation): `../../../expression-sets/SKILL.md`.

## Open questions
- `END_DATE_MISSING` message text was not re-read in the platform; only the code is cited.

## Resolved disagreements
| Point | Help | Repo | Traced | Winner |
|---|---|---|---|---|
| `SellingModelType` / `SubscriptionTermUnit` binding | `ProductSellingModel`, `ItemSubscriptionTermUnit` | `SellingModelType`, `PricingTermUnit` | parameter names fixed; bound tag is free | Both valid; Help example tags are samples |
| Net Unit Price binding | `ListPrice` | `NetUnitPrice` (prorated groups), `InputUnitPrice` (non-prorated) | parameter `NetUnitPrice` only | Bind the post-discount price (repo) |
| Parameters required | Help example maps Day/Month like the rest | n/a | Day/Month optional | Traced |
| Blank One Time default | Blank = term count computed dynamically from dates (both types) | n/a | One Time, no default: no multiplier from the Proration step, not prorated [Platform behaviour, traced] | The platform; Help's blank = computed does not hold for One Time. See [Where a One Time line's term count comes from](#where-a-one-time-lines-term-count-comes-from) |
| `ProductId`/`ProductSellingModelId` | n/a | assumed on Proration | not parameters | traced: drop |

## Where a One Time line's term count comes from
One Time line, quantity 2 at 1,599, priced headless from literal JSON at three values of the Pricing Setup **One Time**
field, on a used build, not a fresh one [Measured: 2026-12-24, 264, used Enterprise scratch build]. `PricingTermCount` returned:

| One Time field | Shipped default procedure | Copy without the assign step | Copy with a Proration step in its place, `PricingTermUnit` sent |
|---|---|---|---|
| 0 (fresh-org value) | 0 | blank | 0 |
| 3 | 0 | blank | **3** |
| blank | 0 | blank | blank |

- The shipped procedure's step `AssignOneTimePricingTermCountConstanttoPricingTermConstant` assigns
  `OneTimePricingTermCountConstant` (0) to `PricingTermCount` on these lines [Repo]. The count stayed 0 at every value of
  the field, so on that procedure the field changed nothing.
- Only the copy with a Proration step followed the field. Help also names the Subscription element
  [Help: ind.pricing_configure_proration_settings.htm], but the Subscription Price step, with its multiplier bound to a
  constant 1 as shipped, did not pick the field up.
- Every total returned in this table's runs was 3,198. For `TotalLineAmount` and `Subtotal` that is because of the constant 1; `NetTotalPrice`
  and `TotalAmount` don't follow that multiplier (copy B below).
- **With no step writing the count, the line keeps the value it came in with** (0 and blank were the saved values tried). The copy without the assign step, One Time
  field at 0, priced headless without persisting [Measured: 2026-12-24, 264, second used Enterprise scratch build]:

  | What was priced | Stored `PricingTermCount` | Copy without the assign step | Shipped procedure |
  |---|---|---|---|
  | The line as literal JSON, three runs | none sent | blank | 0 |
  | A saved quote, priced when it was placed | 0 | 0.0 | 0.0 |
  | A saved quote, placed with pricing skipped | null | blank | 0.0 |

  An earlier run on a fresh build read 0.0 on such a copy [Measured: 2026-11-30, 264, fresh scratch build]. Its request
  wasn't recorded; a quote that had been priced before would explain it [inferred]. So test a copy with a line that has
  no stored count, or an old 0 can pass for the copy's own result.

**Making the field drive `PricingTermCount`.** Send One Time lines through a Proration step with `SellingModelType`
bound. The line must still pass the step's input checks:

- `ProrationPeriod`: a One Time selling model has no term unit in the shipped data [Repo], so bind this input to a text
  constant such as `Months`, not to `PricingTermUnit`.
- `EffectiveTo`: the line needs an end date, which is what these runs sent. A term with its unit also passes the check
  [Platform behaviour, traced]; that route wasn't run, and the shipped steps bind `SubscriptionTermUnit` to
  `PricingTermUnit` [Repo], which is empty on a One Time line. The line with neither came back blank. [Measured: 2026-12-24, 264, used Enterprise scratch build]
- `StartProrationPeriod` reached the step as `Anniversary`: `run_headless_pricing.py` sends the line attribute
  `PeriodBoundary` with that value when the line has none. A line without it failed with `INVALID_PERIOD_BOUNDARY` in an
  earlier run ([runtime](../../../pricing-debug/references/runtime-and-observability.md)). `AllowPartialProrationPeriods`
  reached the step as false, so a blank there wasn't tested. In the runs
  without `PricingTermUnit` on the line, `SubscriptionTerm` and `SubscriptionTermUnit` were bound but blank, and copies A
  and B passed on the line's end date. [Measured: 2026-12-24, 264, used Enterprise scratch build]

Two such copies, same line, with an end date and no term unit [Measured: 2026-12-24, 264, used Enterprise scratch build]:

| One Time field | Result | Copy A: `ProrationPeriod` bound to the constant `Months` | Copy B: A, plus Subscription Price's `ProrationMultiplier` bound to `PricingTermCount` |
|---|---|---|---|
| 0 | `PricingTermCount` | 0 | 0 |
| 0 | `TotalLineAmount`, `Subtotal` | 3,198 | **0** |
| 0 | `NetTotalPrice`, `TotalAmount` | 3,198 | 3,198 |
| 3 | `PricingTermCount` | **3** | **3** |
| 3 | `TotalLineAmount`, `Subtotal` | 3,198 | **9,594** |
| 3 | `NetTotalPrice`, `TotalAmount` | 3,198 | 3,198 |

- Copy A changes the count and no price, so anything else that multiplies by `PricingTermCount` (a cost formula, for
  example) would move alone [inferred].
- **Copy B is not a finished recipe.** The line total follows the count, but `NetTotalPrice` and `TotalAmount` don't, and at
  the fresh-org value 0 the line total is 0. [Open: find what else must be rebound for `NetTotalPrice` and `TotalAmount` to
  follow, then save a quote line; every run here was headless] A likely lead [inferred]: prorated lines get a second
  Subscription Price step that writes `ItemNetTotalPrice`, and One Time lines don't [Repo].
- **On these One Time lines, a failed proration check blanked most totals, and the headless response said so only in the
  waterfall.** With `ProrationPeriod` bound to `PricingTermUnit` and no `PricingTermUnit` on the line (field at 0 and at
  3), the copy with the Proration step returned a blank `PricingTermCount`, `TotalLineAmount`, `Subtotal` and
  `TotalAmount`, with status Completed and an empty `pricingProcessErrors`; `NetTotalPrice` still came back as 3,198.
  Copy A did the same for a line with no end date and no term (field at 0). The code (`INVALID_PRORATION_PERIOD`,
  `END_DATE_MISSING`) was only inside the line's `PriceWaterFall` value. [Measured: 2026-12-24, 264, used Enterprise scratch build]
  - A Term Defined line behaved the same on the shipped procedure: Annual, quantity 2 at 15,000, no end date and no term.
    `PricingTermCount`, `TotalLineAmount`, `Subtotal` and `TotalAmount` came back blank, `NetTotalPrice` 30,000, status
    Completed, `END_DATE_MISSING` only in the waterfall. 30,000 is also the right total for the same line with a one-year
    end date, so `NetTotalPrice` alone hides the failure. [Measured: 2026-12-24, 264, second used Enterprise scratch build]
    An Evergreen line wasn't run with a failed check. In the shipped procedure Term Defined and Evergreen lines that are
    prorated go through two Subscription Price steps on `PricingTermCount`: one writes `ItemNetTotalPrice`, the other
    `TotalLineAmount`. A One Time line has only the second kind, on a constant 1. [Repo]
  - These copies weren't placed on a quote. On a Term Defined line, Place returned `END_DATE_MISSING` to the caller
    ([measured recipes](../../../rlm-business-apis/references/measured-api-recipes.md)) [Measured: 2026-12-18, 264, scratch build].

## Where an Evergreen line's term count comes from
Evergreen Monthly line, quantity 2 at 2,000, starting 2026-12-24, priced headless on the shipped default procedure at
three values of the Pricing Setup **Evergreen** field, One Time left at 0. The first four rows are literal JSON [Measured: 2026-12-24, 264, second used Enterprise scratch build]:

| Sent on the line | Reaches the Proration step | Field at 1 | Field at 3 | Field blank |
|---|---|---|---|---|
| `TransientEndDate` 2027-06-23, `ArePartialPeriodsAllowed` true | yes | count 1, total 4,000 | **count 3, total 12,000** | **count 6, total 24,000** |
| `TransientEndDate`, flag false or not sent | no | count 1, total 4,000 | count 1, total 4,000 | flag false: count 1, total 4,000; not sent: not run |
| `EndDate` only, flag true, false or not sent | no | count 1, total 4,000 | count 1, total 4,000 | flag true: count 1, total 4,000; others not run |
| Neither date, flag true or not sent | no | count 1, total 4,000 | count 1, total 4,000 | not run |
| A saved quote line, read from the record: no end date, flag true | no | count 1, total 4,000 | count 1, total 4,000 | count 1, total 4,000 |

- The shipped filters read the tag `itemTransientEndDate` [Repo], which is the attribute `TransientEndDate`. An ordinary
  `EndDate` doesn't send the line to the Proration step, whatever the flag.
- A flag that isn't sent came back as false, so the line took the constant [Measured: 2026-12-24, 264, second used Enterprise scratch build].
- On that org the attribute was mapped for quotes and orders with no hydration detail, so no record field fills it: the
  saved line came back with an empty `TransientEndDate`, took the constant and never saw the Setup field [Measured: 2026-12-24, 264, second used Enterprise scratch build].
  A saved line with an `EndDate` wasn't tried; the literal `EndDate` rows say it would do the same [inferred].
- With the field blank the count came from the dates: 2026-12-24 to 2027-06-23 is 6 months [Measured: 2026-12-24, 264, second used Enterprise scratch build].
