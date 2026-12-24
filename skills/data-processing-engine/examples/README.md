# DPE examples: a quote scenario

Three Context Service transformations over one sample context (`Sample_Context`): a `Quote` node mapped to
`Quote` and a `QuoteLine` node mapped to `QuoteLineItem`.

| File | What it shows | Template tokens |
|------|---------------|-----------------|
| `Sample_Context.contextDefinition` | The context: node/attribute mappings, `contextDefinitionTfrms` links to the three DPEs | |
| `Sample_Context_Transform.batchCalcJobDefinition` | Pass-through Simple writebacks joined by a composite | `{{QuoteName}}`, `{{ListTotal}}`, rows under `{{#relatedRecords}}`: `{{ProductName}}`, `{{ProductType}}`, `{{Amount}}` |
| `Sample_Context_Aggregate.batchCalcJobDefinition` | Filter (ProductType = Recurring) -> Aggregate (Sum, Count, Unique) -> LeftOuter join -> parent writeback | adds `{{RecurringTotal}}`, `{{RecurringCount}}`, `{{RecurringProducts}}` |
| `Sample_Context_Group.batchCalcJobDefinition` | Group JSON writeback on the line node, `groupBy` ProductType | `{{#relatedRecords}}{{ProductType}}{{#relatedRecords}}{{ProductName}}{{/relatedRecords}}{{/relatedRecords}}` |
| `templates/*.layout.json` | Layout specs for `docgen_template_build.py create` | |
| `seed_sample_quote.apex` | One quote, three lines (100 and 250 Recurring, 75 OneTime) | |

Attribute mapping used (adjust for your org): `QuoteLine.ProductName` <- `QuoteLineItem.CustomProductName`,
`ProductType` <- `Description`, `Amount` <- `TotalPrice`, `ParentReference` <- `QuoteId`;
`Quote.ListTotal` <- `Quote.GrandTotal`.

## Run them (all steps verified live 2026-12-24, API v68.0)

```bash
ORG=<sf_alias_or_username>
# 1. context. The checked-in file already carries the three DPE links, so on a fresh org deploy it with the
#    <contextDefinitionTfrms> blocks removed, then deploy the DPEs (step 2), then link them (or redeploy this file)
sf project deploy start --metadata-dir <dir holding contextDefinitions/ + package.xml> -o $ORG
# 2. each DPE: backup, deploy inactive, deploy active, read back
python scripts/dpe/deploy_dpe.py --target-org $ORG --file skills/data-processing-engine/examples/Sample_Context_Transform.batchCalcJobDefinition
python scripts/context_service/definition/link_transformation.py --target-org $ORG --context Sample_Context --dpe Sample_Context_Transform
# 3. seed, then build, register and generate a template
sf apex run -f skills/data-processing-engine/examples/seed_sample_quote.apex -o $ORG
python scripts/docgen/docgen_template_build.py create templates/sample_quote_transform.layout.json -o Transform.docx
python scripts/docgen/docgen_template_manage.py create Sample_Quote_Transform Transform.docx --org $ORG \
  --mapping-method ContextService --context-definition Sample_Context --context-mapping SampleQuoteMapping \
  --context-transformation Sample_Context_Transform --usage-type Revenue_Lifecycle_Management --activate
python scripts/docgen/docgen_template_generate.py --record-id <QuoteId> --template-id <2dt Id> --org $ORG --no-convert
```

A context DPE cannot run standalone (it needs a runtime context instance), so generating a document is the test.

## Expected output (matched against the seeded records)

- Transform: `List total: 425`, then three rows (Product A Recurring 100, Product B Recurring 250, Product C OneTime 75).
- Aggregate: the same plus `Recurring total: 350  lines: 2  products: 2`.
- Group: `Type: OneTime` (Product C 75) and `Type: Recurring` (Product A 100, Product B 250). Group order is not sorted.
