# Sample: a quote with a recurring total

A context (`Sample_Context`: a quote and its lines), three transformations, a template layout for each, and two quotes.
Use it to learn the shape or to check that an org can run a transformation. The files are in
[`assets/sample-quote/`](../assets/sample-quote/).

| Transformation | Shows |
|---|---|
| `Sample_Context_Transform` | Two JSON writebacks nested by a composite |
| `Sample_Context_Aggregate` | Also a filter, an aggregate, a `LeftOuter` join and zeros for an empty group |
| `Sample_Context_Group` | The same, with the lines grouped by type |

The context reads the type from `QuoteLineItem.Description` and the name from `CustomProductName`, which keeps the
sample free of custom fields.

## Run it

You need a clone (the context and document scripts are in the repository), `python-docx` and `requests`
(`pip install -r skills/document-generation/scripts/requirements.txt requests`), and a scratch or sandbox org in which:

- you have the licenses and permissions for DPE and for document generation
  ([docgen-setup.md](../../../docs/guides/docgen-setup.md));
- the document template library exists: `cci task run create_docgen_library --org <cci_alias>` makes it;
- quotes can be made without an opportunity (Setup > Quote Settings);
- you can read the standard price book, and it is active.

A scratch org that this repository built with its default flags has all of these.

From the repository root, for the second transformation (for another one, change the names):

```bash
SAMPLE=skills/data-processing-engine/assets/sample-quote
sf project deploy start --metadata-dir $SAMPLE --wait 10 --target-org <sf_alias_or_username>
python3 skills/data-processing-engine/scripts/deploy_dpe.py --target-org <sf_alias_or_username> --file $SAMPLE/Sample_Context_Aggregate.batchCalcJobDefinition
python skills/context-service/scripts/link_transformation.py --target-org <sf_alias_or_username> --context Sample_Context --dpe Sample_Context_Aggregate
sf apex run --file $SAMPLE/seed_sample_quote.apex --target-org <sf_alias_or_username>
# Build the template from $SAMPLE/sample_quote_aggregate.layout.json and create it in the org, active, with
# the document-generation skill: mapping method ContextService, context definition Sample_Context, mapping
# SampleQuoteMapping, transformation Sample_Context_Aggregate, usage type Revenue_Lifecycle_Management
sf data query -q "SELECT Id, Name FROM Quote WHERE Name LIKE 'Sample Quote 0%'" --target-org <sf_alias_or_username>
# Generate the document for that quote without conversion, and download it by its ContentVersion id
```

The three template steps are the `document-generation` skill's; its `create` prints the template id and its generate
script prints the file's id when the process returns one.

Deploy the context once: a second deploy would drop the links, which an active version refuses. The seed script can run
again; it makes only what is missing.

## What the documents must show

| | `Sample Quote 01` | `Sample Quote 02` |
|---|---|---|
| `Transform` and `Aggregate`: list total | 425 | 75 |
| `Aggregate`: recurring total, lines, products | 350, 2, 2 | 0, 0, 0 |
| `Transform` and `Aggregate`: rows | A 100, B 250 (Recurring), C 75 (OneTime) | C 75 (OneTime) |
| `Group`: groups | Recurring (A 100, B 250), OneTime (C 75) | OneTime (C 75) |

The `Group` layout prints no list total. Rows and groups can come in any order
[Measured: 2026-12-27, 264, Enterprise scratch org].

To remove the sample, deactivate and delete the templates, then the context definition
(`python skills/context-service/scripts/delete_context.py --target-org <sf_alias_or_username> --developer-name
Sample_Context --delete-definition --deactivate-first --confirm`), which deletes its linked definitions too,
then the quotes and products.
