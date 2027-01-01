---
name: odt-authoring
description: >-
  Data mappers (OmniDataTransform, ODT) that extract records and transform them to JSON:
  design, test, compare and debug. Use for query hierarchies, joins, output JSON, empty
  results, malformed arrays, or an object where a list is expected. Use
  document-generation for .docx templates and the DocumentTemplate lifecycle.
metadata:
  area: transactions
  title: "ODT Authoring"
  router: "Author, debug, and validate OmniDataTransform (ODT) mappers"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "workstation"
  org_needs: "omnistudio-license"
---

# OmniDataTransform (ODT) Authoring

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI or Python, and the repository files a step names (plugin or clone). Other paths: from the plugin's or clone's root (`<skill_dir>/../..` in commands), else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.

**Org needs:** run the queries in [org-needs.md](references/org-needs.md) before the first command.
<!-- END GENERATED: needs -->

Use this skill for OmniDataTransform design and troubleshooting independent of
`.docx` template authoring.

## Quick Rules

1. Model **Extract internal hierarchy** (`OutputFieldName` on object queries)
   separately from **output JSON shape** (`OutputFieldName` on field mappings).
2. Use colon paths (`Parent:Child:Field`) in ODT mappings; avoid dot notation.
3. Every `OmniDataTransformItem` must have `OutputObjectName`.
4. Object query items must include `InputFieldName` and `FilterGroup`.
5. Validate before execution; execute before wiring into templates.
6. Commit ODT metadata via `.rpt-meta.xml`; use REST writes only in scratch-org
   experimentation.

## Entry Conditions

Use this skill when you need to:

- Create or edit Extract/Transform ODTs
- Analyze hierarchy/depth and join behavior
- Debug empty output or malformed arrays
- Compare ODT revisions

Use `document-generation/SKILL.md` when your primary task is `.docx` templates,
DocumentTemplate lifecycle, token rendering, or final output verification.

## DO NOT

- **DO NOT** use dot notation (`Parent.Child.Field`) in `InputFieldName` or
  `OutputFieldName` — it breaks SOQL generation. Use colon paths.
- **DO NOT** mix Object-Query and Field-Mapping item types in a single
  `InputObjectQuerySequence` value — queries define hierarchy; mappings define fields.
- **DO NOT** skip `OutputObjectName` on any item — the engine silently drops items
  without it rather than erroring.
- **DO NOT** read an admin's successful generation as proof that a persona can generate. After an
  ODT record is saved, a persona's document can come back empty with status Success until an admin
  has generated once, and the admin's run hides it. Test the persona first, right after the save,
  then generate once as an admin so that the next user gets a full document, and again as the persona
  to check its own field access. The cause is not known,
  and Omnistudio User did not fix it for a sales rep in requests through the API
  (`document-generation/references/quote-line-attributes-and-rep-access.md`, "When the first document is empty").
- **DO NOT** create depth-uneven hierarchies (sibling branches at different depths) —
  the engine flattens them unpredictably. See the depth-uniformity rule in
  `document-generation/references/extract-engine-reference.md`.

## Validation Checks

After creating or editing an ODT, run from the repository root (these are the `document-generation` skill's scripts):

1. `python3 skills/document-generation/scripts/docgen_odt_validate.py <name> --target-org <sf_alias_or_username>` — catches
   null fields, duplicate sequences, dot-notation misuse
2. `python3 skills/document-generation/scripts/docgen_odt_inspect_hierarchy.py <name> --target-org <sf_alias_or_username>` —
   visualizes hierarchy tree, validates depth uniformity
3. `python3 skills/document-generation/scripts/docgen_odt_execute.py <name> --record-id <id> --target-org <sf_alias_or_username>` —
   runs Extract against live data; confirms output shape

### Org read-back

`docgen_odt_create.py` and any REST edit write an `OmniDataTransform` and its items one call at a
time; "Done: N created" and exit 0 are not the check. Wait for: none (synchronous); after an item
edit, re-toggle `IsActive` first (`document-generation/references/data-mapper-authoring.md`). Query with
`sf data query --target-org <sf_alias_or_username>`:

- **ODT and items.** `SELECT Id, Name, Type, IsActive FROM OmniDataTransform WHERE Name = '<name>'`
  returns exactly one row (a rerun of create makes a second ODT of the same Name), with the spec's
  `Type` and `IsActive`. `SELECT COUNT() FROM OmniDataTransformItem WHERE OmniDataTransformationId = '<odt id>'`
  equals the number of spec `items` (fewer is a failed item; more is a rerun duplicate). Then
  `SELECT InputFieldName, OutputFieldName, InputObjectName, OutputObjectName, FilterGroup, FilterOperator, FilterValue, InputObjectQuerySequence, OutputCreationSequence, OutputFieldFormat, FormulaExpression, FormulaConverted FROM OmniDataTransformItem WHERE OmniDataTransformationId = '<odt id>'`
  and compare each row with the effective spec, not the file as written: `docgen_odt_create.py` forces
  `OutputCreationSequence` to 1 on `field_mapping`, `passthrough` and `object_output` items and, on
  `object_query` items, warns that a bare-literal `FilterValue` (no single quotes) is silently ignored, so a stored value that differs from the file may be the tool's doing
  and an ignored filter shows as no WHERE condition. A formula row with a null `FormulaConverted` used an
  unsupported function. `docgen_odt_validate.py` reads the same stored items but checks them against
  the rules above, not against the spec, so it does not replace this comparison.
- **Output shape.** `docgen_odt_execute.py` against a real record is the only check that the stored ODT
  extracts what the template needs; a passing validate does not show it.

## Canonical ODT Scripts

Run from the repository root; their options, exit codes and limits are in the `document-generation` skill.

```bash
python3 skills/document-generation/scripts/docgen_odt_validate.py RLMQuoteProposalExtract --target-org dev-scratch
python3 skills/document-generation/scripts/docgen_odt_compare.py RLMQuoteProposalExtract RLMQuoteProposalExtractV2 --target-org dev-scratch
python3 skills/document-generation/scripts/docgen_odt_create.py spec.json --target-org dev-scratch
python3 skills/document-generation/scripts/docgen_odt_execute.py RLMQuoteProposalExtract --record-id 0Q0XXXXXXXXXXXXAAA --target-org dev-scratch
python3 skills/document-generation/scripts/docgen_odt_inspect_hierarchy.py RLMQuoteProposalExtract --target-org dev-scratch
```

## Deep References

- `document-generation/references/extract-engine-reference.md` — formula catalog, filter
  mechanics, hierarchy semantics, depth-uniformity rule, redundant join pattern
- `document-generation/references/data-mapper-authoring.md` — programmatic ODT creation via
  REST API, cloning patterns, shell escaping pitfalls
- `document-generation/references/dynamic-images.md` — dynamic image rendering contract
- `document-generation/references/quote-line-attributes-and-rep-access.md` — extracting the virtual
  `QuoteLineItemAttribute` object, picklist labels, and what is known about a rep's empty or blank output

## Examples

### Minimal Extract ODT (2 objects, 1 field mapping each)

```json
{
  "name": "MyExtract",
  "type": "Extract",
  "items": [
    {
      "type": "object_query",
      "inputObjectName": "Quote",
      "inputObjectQuerySequence": 1,
      "outputFieldName": "Quote",
      "outputObjectName": "Quote",
      "inputFieldName": "Id",
      "filterGroup": "Id = ':recordId'"
    },
    {
      "type": "field_mapping",
      "inputFieldName": "Quote:Name",
      "outputFieldName": "QuoteName",
      "outputObjectName": "Quote"
    }
  ]
}
```
