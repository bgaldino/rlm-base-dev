# Measured API Recipes: Place, Discovery, Order Creation and Configurator

Sub-file of [SKILL.md](../SKILL.md). Each item is a call shape or limit measured live; treat
the tag as the scope. Dev-guide text is cited only where a measurement contradicts it.
Standard tag: [Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build] unless noted.

## Product Discovery and PCM listing

- A parent `categoryId` on Products List and Search returns only products assigned to that
  category, not those of child categories. The 264 developer guide says otherwise on several
  pages and is wrong. The public input refuses `includeCategoryNestedLevels` and
  `includeNestedLevels` (`JSON_PARSER_ERROR`). Assign a product to each level it must list under.
- The list API is cursor-paged; there is no total. `POST /connect/cpq/products` and
  `/connect/cpq/products/search` refuse `pageSize` (`JSON_PARSER_ERROR`, `Unrecognized field "pageSize"`, with and without
  `catalogId`). A catalog-scoped list returns 10 results plus a `cursor`, sent back to page. The documented knob is `limit` (default 10)
  [Dev guide: connect-resources-products-list]; on the list endpoint `limit` 3 returned 3 products and `limit` 25 returned 25,
  each with a `cursor`; `limit` was not tried on `/search` [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].
  With indexed data on, filters apply only to facetable index fields [Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build]. With indexed data on, `name` and string filters are a
  known platform limitation, not measured here; use keyword search instead [inferred]
  [Open: indexed-on name filter behaviour, below]. Indexed data off: `name eq` and `name contains` filters work (29 products unfiltered,
  1 by exact name, 8 by contains on one catalog). A 600-row cap on indexed
  listing is a known platform limitation, not re-measured: compare with a SOQL count before trusting a full listing.
- The Get Products filter takes a single `FilterInputRepresentation`; build it in Apex.
- The listing endpoint is `POST /connect/cpq/products`. A `PricebookEntry` key in
  `additionalFields` is silently ignored and a dotted `PricebookEntry.<field>` path under
  Product2 returns `UnknownError`; a Product2 copy of the field reaches Product List and Global
  Search through `additionalFields`, read live (no index rebuild). Neither a record-triggered flow
  nor an Apex trigger can be placed on `PricebookEntry` in this org shape.
- A request-level `pricingProcedure` override returned `ProductPricingFailed` for both a copy and the
  shipped discovery procedure on this build; change the org default discovery procedure to
  test one. See `../../pricing-procedures/references/discovery-procedures.md`.
- A new product reaches a priced list only after the index build and a Price Book Entry V2
  decision table refresh; before it, Place with Force returns `ProductDetailsNotFound`
  ("Could not find product"), a label that also covers other not-found cases.
- Language: `Accept-Language` on Discovery and Place Sales Transaction switches product,
  category and catalog names, search by translated name (indexed data) and platform validation
  messages, but only for a language enabled for translation on the org [Measured: 2026-12-16,
  264.15.4 (USA1016), ent-r1 harness build]. The PCM `language` parameter takes the full
  language name (case-insensitive; needs data translation on). A label-bound CML rule message
  follows the calling user's Language field, not the header.

## Place Sales Transaction (PST)

- PST takes record IDs only. A graph line with only `ProductCode` is refused
  (`INVALID_FIELD No such column 'ProductCode'`) and no quote is created. Resolve codes with
  `SELECT Id, Product2Id, ProductCode FROM PricebookEntry WHERE ProductCode IN (...) AND
  Pricebook2Id = <book> AND IsActive = true AND ProductSellingModel.Name = '<model>'` and, in a multi-currency org only,
  `AND CurrencyIsoCode = '<ccy>'` (the field is absent on a single-currency org and the query
  fails with `INVALID_FIELD`; [Repo: skills/txn-data-harness/scripts/txn_data_harness/discovery.py] retries without it);
  code alone returns one row per selling model, and per currency in a multi-currency org.
- In-process Apex form, no callout (809 ms, 2 SOQL for two lines): build `RevSalesTrxn.GraphRequest`,
  then `RevSalesTrxn.PlaceSalesTransactionExecutor.execute(graph,
  RevSalesTrxn.PricingPreferenceEnum.FORCE, RevSalesTrxn.ConfigurationExecutionEnum.SKIP, new
  RevSalesTrxn.ConfigurationOptionsInput(), null)` [Repo:
  unpackaged/post_asset_lifecycle_actions/classes/RLM_ApplyRenewalQuantity.cls].
- In-process Apex form, continued [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]:
  - **Dates are ISO strings.** An Apex `Date` in `fieldValues` throws `System.IllegalArgumentException: Cannot deserialize
    instance of date from VALUE_STRING value 2027-01-01 00:00:00 or request may be missing a required field`; `'2027-01-01'`
    is accepted.
  - **No callout after the place.** The place leaves uncommitted DML, so an `Http.send` in the same transaction throws
    `System.CalloutException: You have uncommitted work pending. Please commit or rollback before calling out`. Make the
    callouts before the place.
  - **A failed place can leave a header, and the response does not always say so.** Failures in the line step
    (`INVALID_PERIOD_BOUNDARY`, `END_DATE_MISSING`) return the new quote's `salesTransactionId` and leave the header with 0 lines; a
    `FIELD_INTEGRITY_EXCEPTION` or `INVALID_FIELD_FOR_INSERT_UPDATE` on a line returned an empty `salesTransactionId`, yet a
    header with no lines was stored (also for a second, valid line in the same graph: no line committed). An
    `INVALID_API_INPUT` refusal (a line field the user cannot write) and a wrong-id-type refusal on the quote record left no header. Name test quotes
    with a prefix and find orphans with `SELECT Id, Name, (SELECT Id FROM QuoteLineItems) FROM Quote WHERE Name LIKE '<prefix>%'`,
    keeping the rows whose subquery is empty; the response cannot be trusted to carry the id.
- **Unmapped line custom fields are dropped by Place; one unmapped Quote custom field was kept.** A text field on `QuoteLineItem` that is
  not in the sales transaction context definition was null after a POST and after a PATCH with Force pricing and Skip
  configuration (Quantity in the same PATCH applied), while a text field on `Quote` in the same PATCH, also not in the context definition (the only header field tried), was stored. A direct DML
  update stored the line field. Among shipped fields that the feature-gated context plans map into `RLM_SalesTransactionContext`
  [Repo: datasets/context_plans/PrmPricing/contexts/prm_pricing.json (the Distributor and Partner line fields);
  datasets/context_plans/Approvals/contexts/approvals.json (`RLM_Approval__c`, `RLM_Approval_Level_Calc__c`);
  datasets/context_plans/ContractPricing/contexts/contract_pricing.json (`RLM_Contract_Applied_Unit_Price__c`)], the six line fields were
  present in the measured org's context definition, so the plans were applied there; a Place POST
  stored `RLM_Distributor_Unit_Price__c`, `RLM_Partner_Net_Total_Price__c` and `RLM_Distributor_Discount_Percent__c`,
  and did not store `RLM_Approval__c`, `RLM_Contract_Applied_Unit_Price__c` (null) or `RLM_Approval_Level_Calc__c` (0
  for 5 sent). Mapping a line field in the context is necessary for a request value to reach it, not sufficient (three mapped
  fields were not stored). To set an unmapped field, update it with DML as the user after the place (an update to quote lines outside the line editor sets the
  validation result to Transaction Incomplete, so reprice before ordering; `../../transaction-line-editor/references/runtime-behavior.md`
  section 4) and read it back with
  `SELECT Id, <field> FROM QuoteLineItem WHERE QuoteId = '<quote>'`, comparing the stored values with those written. Why the three mapped fields were not stored (pricing output or mapping) was not isolated
  [Repo: `RLM_Contract_Applied_Unit_Price__c` is written by `RLM_DefaultPricingProcedure`
  (`force-app/main/default/expressionSetDefinition/`; field in `unpackaged/pre/6_fields/objects/QuoteLineItem/fields/`);
  `RLM_Approval__c` and `RLM_Approval_Level_Calc__c` (`unpackaged/post_approvals/objects/QuoteLineItem/fields/`) are reset
  and set per line by the `approval_flags` overlay on that procedure (`datasets/expression_set_overlays/README.md`), so pricing
  output overwriting the sent value is a likely cause] [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].
- **Configuration method decides which line fields are derived.** One `QB-API` line on the `Term Annual` selling model
  (Term Defined, Annual; price book entry only, `StartDate` and `EndDate` as ISO strings, `PeriodBoundary` Anniversary),
  pricing Force [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]:
  - Force and System stored `BillingFrequency` Annual and `SubscriptionTermUnit` Annual from the selling model, with `SubscriptionTerm` null.
  - Skip with no `BillingFrequency` was refused: `When the SellingModelType is Evergreen or Term-Defined,
    BillingFrequency can't be null`. Skip with `BillingFrequency` Annual stored the line. `BillingFrequency` Monthly was
    refused (`Add a Billing Treatment...`): a frequency that differs from the pricing term needs a billing treatment with
    Change Billing Frequency on (`../../billing-setup/SKILL.md` Quick Rule 3). The no-default refusal is a Skip result
    (`../../billing-setup/references/measured-264.md` M1); this derivation is Force and System. It is separate from the one-time bundle
    component case in `SKILL.md` (`billing-setup` M11).
  - Neither Force nor Skip derives an end date: with no `EndDate` and no `SubscriptionTerm` plus unit, both returned
    `END_DATE_MISSING`.
  - Without `PeriodBoundary` the line is refused (`INVALID_PERIOD_BOUNDARY`) under AdvancedConfigurator, the quote's default
    here; `billing-setup` M1 and `../../transaction-line-editor/references/stle-measured-behaviour.md` (SKU swap) recorded the same refusal on
    earlier 264 orgs.
- **Explicit default child plus rules gives a duplicate.** The `QB-BDL-STND` bundle with defaults `QB-SUPP-1000` and
  `QB-TRN-ESSNTLS`, pricing Force, configuration Force, `executeConfigurationRules` and `addDefaultConfiguration` true:
  root only stored each default once; root plus a separately sent `QB-TRN-ESSNTLS` line (a plain line with no `MainItem` or
  `ProductRelatedComponent` relationship node) stored it twice (two lines at 8,500). With configuration Skip the explicit
  line was kept alone and no default was added. Send the bundle root and let configuration add defaults, or send the child as
  a relationship node (below); Skip disables rules and bundle checks (below) [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build].
- The PATCH graph must include the Quote record. Quote line `SortOrder` is kept when sent and
  clones keep it; without it the stored order is scrambled and a clone reshuffles. Line recipient
  `RecipientType` is Location, Subscriber or Site; bundle components take the root line's recipient
  on clone.
- A Place Sales Transaction request on v68 refuses a top-level `configurationInput` and a
  `RunAndAllowErrors` method (the 2026-12-16 run's literal; the dev-guide enum values are `RunAndAllowErrors`, `RunAndBlockErrors` and `Skip`), refused as unrecognized or a parse error. `RunAndAllowErrors` is a
  Place Quote API setting (below; `../../constraint-models/references/measured-cml-behavior.md`), not a PST one.
  The PST switch is `configurationPref.configurationMethod` = `Skip`
  [Measured: 2026-12-16, 264.15.3 (USA1016), ent-r1 harness build]. Skip disables rules and
  bundle checks for the whole call, so reserve it for intentionally unvalidated calls. It does not
  make a new product resolvable (refresh the price book entry table, above), and lines placed with
  Skip and then loaded under aggregate rules can be recolored or dropped; place those with `System`
  (`../../constraint-models/references/measured-cml-behavior.md`).
- Limits: 199 children per placed bundle (200 refused: "A bundle can't contain more than 200
  bundle components"); 1,000 order lines per call accepted, 1,001 refused. Place Order is
  deprecated since v63. [Measured: 2026-12-16, 264.15.3 (USA1016), ent-r1 harness build]
- A caller-sent bundle child is kept as the only add-on under the root only when sent as a
  relationship node with `MainItem` = root and `ProductRelatedComponent` = the component id;
  otherwise it stays a separate line and the engine adds its own. Without the component id the
  call fails (`PRODUCT_NOT_FOUND`). Under a CML model, `AttributeName` is the developer name.
- A StandardConfigurator `TransactionProcessingType` refuses a placement that has lines
  (`INVALID_PERIOD_BOUNDARY`, "Enter a start proration period with one of these values..."); a
  header-only place succeeds. Workaround: place with AdvancedConfigurator, then PATCH
  `TransactionType`. [Measured: 2026-12-16, 264.15.3 (USA1016), ent-r1 harness build] Whether that run sent
  `PeriodBoundary` is not recorded, so the refusal may be the missing `PeriodBoundary` rather than the processing type
  [Open: repeat a StandardConfigurator place with lines and `PeriodBoundary` set].
- Config rules execute: `POST /revenue/product-configurator/rules/actions/execute`, body
  `{"transactionId": "<id>"}`. The documented `ruleOptions` field gives `JSON_PARSER_ERROR`.
  [Measured: 2026-12-16, 264.15.3 (USA1016), ent-r1 harness build]

## Standard actions and order creation

- `deepCloneSalesTransaction` is blocked from Apex and REST (`createStandardAction` creates, then
  `invoke()` throws "isn't a valid action type"; REST returns `NOT_FOUND Invalid Action Type`),
  allowed from Flow. In Apex use `ConnectApi.CloneSalesTransactionConnect.cloneSalesTransaction`
  (in-process, no callout; undocumented) or REST `POST /connect/rev/sales-transaction/actions/clone`.
  `createOrderFromQuote` takes REST input `quoteRecordId`; `createOrdersFromQuote` (plural) takes
  `quoteId` as `{"inputs":[{"quoteId":"<id>"}]}`.
- A group-ramp quote needs `createOrdersFromQuote`; the singular action fails ("Order Product
  Group ID: id value of incorrect type") and leaves no order.
- A quote with a Warning line is refused by order creation ("config warnings in the quote") until the line's
  `ValidationResult` is cleared, and one with ConfiguratorAPI RTEL rows is refused ("existing Revenue
  Transaction Error Logs"); Place Quote API `RunAndAllowErrors` wrote no RTEL row.
- Order activation needs the account's billing and shipping addresses and a contact on the account; for
  assetizable lines, assets and billing schedules also need the lifecycle usage row (`AppUsageAssignment`).
  The addresses and contact are account data, not necessarily fields
  written to `Order`: the backdated asset-action path also needed them copied onto the order
  (`BillToContactId` and the address fields), while a direct-Place new-sale order on 264 with no
  `AppUsageAssignment` activated as a plain order with only the shipping address written to it
  ([backdated-asset-lifecycle.md](backdated-asset-lifecycle.md) → Activating the order; [Measured:
  2026-11-30, 264, fresh default scratch build]). That status change is not Revenue Lifecycle Management
  output: a direct order with no `AppUsageAssignment` can reach Activated with no billing schedule and no
  error, so add the assignment before activating when you need schedules
  ([order-to-billing-flow-entry-conditions.md](../../billing-setup/references/order-to-billing-flow-entry-conditions.md);
  [Measured: 2026-11-28, 264, scratch]). The harness's direct order, written with shipping only and with
  the assignment, reached a Posted invoice [Measured: 2026-11-25, 264, scratch org, Line Level]. An sObject order load
  with no order action activates as a plain order with no assets; with an order action, period
  boundary, a Force reprice and the usage row it produces assets. Evergreen order items need
  `PeriodBoundary` Anniversary. [Measured: 2026-12-16, 264.15.3 (USA1016), ent-r1 harness build]

## Open

- [Open: indexed-on name filter behaviour and the 600-row cap were not measured; the
  `PCM_RUNTIME_SNAPSHOT_DEPLOY_013` index deploy failure on a non-default org language has no
  evidence file yet.]

## Milestone Plan on bundle components

With `configurationMethod: Force` and rules on, Place left `BillingFrequency` blank on component service
lines (`billing-setup` → M11); a second PATCH with `Skip`, sending `BillingFrequency` Milestone Plan and
the milestone `BillingTreatmentId`, kept both [Measured: 2026-11-12, 264, scratch; one org].
