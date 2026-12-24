# Billing Operations — Tax

Read this when choosing a tax engine, building tax policies and treatments, or explaining
estimated vs actual tax. Parent: [SKILL.md](../SKILL.md). A read of Help, except where a passage carries a dated
`[Measured: ...]` tag.

## How an invoice line gets taxed

1. The product's **tax policy** passes to the order product and on to the billing schedule
   [Help: ind.billing_tax_policies_and_treatments_create].
2. The policy's **treatment selection** picks the treatment [Help:
   ind.billing_tax_policies_and_treatments_create]:
   - Default: the policy's default treatment, else the org's default tax treatment.
   - Manual: the order product's own treatment; none falls back to the policy default, then
     the org default; with no org default the tax calculation fails.
   - Legal Entity: the treatment of the order product's (or order's) legal entity, else the
     org's default legal entity, else the policy's default treatment; with no default
     anywhere the calculation fails.
3. A treatment marked **Is Taxable** names a **tax engine**; the tax code on the treatment
   (or its treatment items, when Use Tax Treatment Items is selected) goes to the engine.
   A missing code sends a null value [Help: ind.billing_tax_policies_and_treatments_create].
4. Generating an invoice triggers the Calculate Tax API with that engine
   [Help: ind.billing_tax_calculation_results].

Org defaults (billing treatment, tax treatment, legal entity) are set in Billing Settings
under Billing Defaults [Help: ind.billing_setup_default_records].

## Estimated vs actual

- **Estimated tax** is calculated for draft invoices; **actual tax** for posted invoices
  [Help: ind.billing_tax_calculation_results].
- Invoice lines carry a Tax Processing Status; ingested lines with Pending or Estimated use
  the Invoice Estimated Tax Calculation API (dev guide resource
  `/services/data/v68.0/commerce/invoicing/invoices/collection/actions/calculate-estimated-tax`)
  [Help: ind.billing_invoice_creation] [Dev guide: connect-resources-calculate-estimated-tax].
- Posted invoices call the engine for actual tax; the result lands on Invoice Line Tax
  records (amount, code, rate, name, document and transaction numbers, effective date,
  exempt amount) and rolls up to the line and invoice total tax
  [Help: ind.billing_tax_calculation_results].
- Voiding a posted invoice calls the engine to void or adjust tax; the related credit memo
  is Voided or Posted depending on the engine's response by line type
  [Help: ind.billing_void_taxes].

How long, how many calls, or what a failed engine does to a run: not measured.

## Choose the engine

- Complex jurisdictions, or an existing tax vendor: a partner or custom engine through the
  `TaxEngineAdapter` Apex interface [Help: ind.billing_partner_or_custom_tax_engine].
- Simple rates, no external call, data residency limits: the Revenue Standard Tax Engine
  [Help: ind.billing_standard_tax_rate].
- Tax computed outside Salesforce: imported tax lines on draft invoices
  [Help: ind.billing_tax_lines_import].

Engines can be mixed: a treatment names its engine, so legal entities or products can
differ [Help: ind.billing_tax_configuration_engine] [Help: ind.billing_standard_tax_rate].

Questions to ask the customer, with the Help-grounded consequence:

- **Does tax have to be certified or jurisdiction-exact?** The Revenue Standard Tax Engine
  is described as designed for simple calculations; it calculates tax at line level, might
  round at line level, and may not suit tax compliance needs
  [Help: ind.billing_standard_tax_rate].
- **Exemptions?** Use a tax system that supports certificate management; keep a matching
  key between Billing and the tax system: the Account Id for account-level exemptions
  and the Product2 Product Code for product-level exemptions
  [Help: ind.billing_tax_calculation_results]. Tax identification details can be stored on
  the Billing Account and passed to the engine [Help: ind.billing_tax_identification_configure].
  What the engine receives, on a quote too: [What the tax request carries](#what-the-tax-request-carries).
- **Different ship-to for one product?** Change the schedule group's billing and shipping
  addresses; they flow to the invoice tax lines. Turn on field history on those fields to
  audit [Help: ind.billing_tax_address_invoice_line_override].
- **One tax total per invoice?** See header tax below.

## Partner or custom engine

Prerequisites: provider details (seller code, address, credentials), a named credential
for callouts, and a custom adapter extending `TaxEngineAdapter` for your own engine. Billing
supports up to 2,000 invoice lines on one invoice, so test the adapter against the Apex
total heap size limit [Help: ind.billing_tax_configuration_prerequisites] [Help: ind.billing_limits]. Then create a tax engine provider and a tax engine
[Help: ind.billing_tax_engine_and_engine_providers_create]; only Active engines calculate
tax. The engine must support tax for credits, or negative invoice lines can't be
processed and invoice voids fail
[Help: ind.billing_tax_engine_and_engine_providers_create]. The Tax Admin permission set
creates engines, policies and treatments [Help: ind.billing_tax_engine_create] [Help: ind.billing_tax_policies_and_treatments_create].

### What the tax request carries

Read from a logging adapter, with Billing on and Add Estimated Taxes to Quotes and Orders on for the quote and order rows [Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build]:

| Request field | Quote or order | Invoice (ingested draft) |
|---|---|---|
| Customer `accountId`, default billing profile, exemption status, number and expiry, tax ids | Filled when the quote has its standard Account (it was linked to an opportunity), and on an order. **All empty on a quote with only `QuoteAccountId`** | Filled |
| Customer `code`, exemption reason | Empty | Empty |
| Line `productSKU` | The product's Product Code | Same |
| Line `productCode`, `taxCode` | The tax treatment's codes | Same |
| Line ship-from address | Empty | Sent on one invoice, empty on another; it comes from the invoice line's ship-from address |

- **Key exemptions on `accountId`**, not on the customer code. For a tax-exempt buyer, link the quote to an opportunity so the request carries the account.
- **The documentation differs.** Help says tax identification isn't used for quotes and orders [Help: ind.billing_tax_identification_configure], and the dev guide's
  mapping for them lists the exemption number and transaction type as null [Dev guide: apex_interface_commercetax_TaxEngineAdapter]. The runs sent both.
- An order created from a taxed quote made no call to the adapter until it was repriced [Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build].
- With the estimated tax setting off, quotes and orders never called the adapter [Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build].

### Give the engine more data

- **Mapped fields.** Name a custom metadata type in the tax engine provider's `CustomMetadataTypeApiName`, with the fields `Entity_Name__c`,
  `Entity_Field_Name__c`, `Tax_Field_Name__c` and `Request_Response__c`. On an ingested draft invoice, a mapped field on `Invoice` and on `InvoiceLine` arrived as
  `customTaxAttributes` on the header and the line [Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build]. The dev guide documents the same for quotes and orders
  [Dev guide: apex_interface_commercetax_TaxEngineAdapter]. [Open: map a Quote field, turn estimated tax on, and read the request]
- **Query from the adapter.** The request has the source record in `referenceEntityId` and, for quotes and orders, the line id in `lineNumber`
  [Dev guide: apex_interface_commercetax_TaxEngineAdapter]. On an ingested invoice the adapter could query
  by that id [Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build].
- **No DML in the adapter.** One insert failed the tax call ("Too many DML statements: 1", error log `TAX_CALL_FAILURE`) and left the invoice in Error. A platform event that
  publishes immediately worked for logging [Measured: 2026-12-13, 264.15.3 (USA1016), ent-r1 harness build].

## Revenue Standard Tax Engine

- Create a Tax Engine with type Revenue Standard Tax Engine (a blank type is read as
  Revenue Cloud Tax Extension); set Active [Help: ind.billing_tax_engine_create].
- Tax rates match on shipping address, product code, legal entity and currency through the
  Revenue Standard Tax Entries decision table, or a cloned and activated copy named on the
  engine. Matching uses Geo Country and Geo State records, so enable the state and country
  picklists; all matching rates apply in priority order, lower number first
  [Help: ind.billing_standard_tax_rate_application] [Help: ind.billing_tax_rate_configure].
- Match custom attributes (product category, exemption criteria) by cloning the decision
  table and mapping fields with a custom metadata type
  [Help: ind.billing_extend_revenue_standard_tax_engine] [Help: ind.billing_standard_tax_custom_metadata_types_configure].
  Refresh and freshness of decision tables: `decision-tables`.
- **Measured behaviours** [Measured: 2026-12-15, 264.15.3 (USA1016), ent-r1 harness build]:
  - `TaxRate` country and state text fields are not writable; they derive from the Geo lookups
    (Geo records need ISO codes to match). Blank state, city and zip on a rate act as wildcards.
  - Rates stack by priority; a rate with Net basis applies to the line amount plus the tax
    already computed by earlier rates (1000 at 10% Gross then 5% Net gave 100 + 55).
  - A negative invoice line gets credit tax (a credit tax document). Quote and order lines differ: see
    *Estimated tax with negative lines* below.
  - In a multi-currency org the engine sends a `CurrencyIsoCode` condition. If the shipped
    Revenue Standard Tax Entries table has no `CurrencyIsoCode` column (it was created before
    multi-currency was enabled), tax fails with "Decision Table lookup failed"
    (`TAX_INTERNAL_ERROR`) and a refresh does not add the column. Write a spec for a copy of the
    table with the same parameters plus a `CurrencyIsoCode` input (Equals, `doesConsiderNullValue`
    false), create it with `scripts/decision_tables/create_decision_table.py --spec` (see the
    `decision-tables` skill), and point the engine's `DecisionTableId` at the copy.

## Estimated tax with negative lines

On a quote or order with estimated tax on, a line with a negative quantity gets no tax. What happens to the
other lines depends on the API [Measured: 2026-12-14, 264.15.3 (USA1016), ent-r1 harness build]:

| Lines | Place Sales Transaction | Older Place Quote API |
|---|---|---|
| Positive and negative | Positive lines taxed, negative ones skipped; ends at `CompletedWithTax` | No line taxed; ends at `CompletedWithPricing` |
| Negative only | No tax; ends at `CompletedWithPricing` | Not run |

- **The quote's tax then overstates the net.** Lines of 2,000 and -1,000 at 10% showed tax of 200, not 100.
- An order made from an amendment quote with both kinds of line started with no tax rows; a Force reprice taxed its positive line only.
- **A hand-written negative tax row doesn't last.** `QuoteItemTaxItem` accepts create and update
  [Dev guide: sforce_api_objects_quoteitemtaxitem], and a negative row rolled up to the quote's tax, but the next tax run
  deleted it. `OrderItemTaxLineItem` on an order behaved the same.
- **Keep a custom tax amount in a custom field**, which survived the reprice. Writing one on a line set
  `ValidationResult` to `TransactionIncomplete` until a Force reprice.

## Header tax

Set Credit, Payment and Refund Application Level to Header Level in Billing Settings; a
Capture Taxes At Header option then appears on tax engines. Balance calculation then uses
the header tax amount (Total Taxes Captured at Header) instead of summed line tax; line
tax is used when the header amount is missing or a number of listed failures occur
[Help: ind.billing_setup_header_tax_enable] [Help: ind.billing_tax_summary_difference].
Choose it only if the customer's tax system returns one consolidated amount
[inferred].

## Imported tax

Create draft invoices for products whose tax treatment has Is Taxable off, export invoice
line fields, have the external system produce a CSV of Invoice Line Tax with Tax Processing
Status Posted, import it, check it points at the right lines, edit if needed, then post
[Help: ind.billing_tax_lines_import].

## What the repo ships

`qb-tax` loads legal entities, a tax engine and provider, tax policies and treatments, and
assigns the policy to products. Its engine reads a mock-tax named credential, so what the
repo builds is a test setup, not a real tax provider [Repo:
datasets/sfdmu/qb/en-US/qb-tax/README.md, TaxEngine.csv]. The build uses the
`prepare_tax` flow [Repo: cumulusci.yml → prepare_tax]. Tax results from it against a
real engine: not measured.

## Read-backs

```sql
SELECT TaxEngineName, Status FROM TaxEngine
SELECT Name, Status, DefaultTaxTreatmentId FROM TaxPolicy
SELECT Name, TaxPolicyId, TaxEngineId FROM TaxTreatment
SELECT InvoiceLineId, TaxAmount, TaxCode FROM InvoiceLineTax
SELECT Id, TaxProcessingStatus FROM InvoiceLine
```

Check: every taxable product has a policy whose treatment names an active engine; a draft
invoice shows estimated tax and its posted version actual tax; tax lines carry the expected
code and rate; amounts agree with the engine's own record via Tax Document Number.
