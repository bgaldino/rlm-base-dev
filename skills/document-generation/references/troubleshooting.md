# Troubleshooting Document Generation

Read when output is blank, wrong, or generation errors. Run the Before generation checks in SKILL.md first. Parent: [document-generation](../SKILL.md).

> Provenance: moved unchanged from this skill's entry point as of 661e50bbb, which stated "Verified on Release 262, API v67.0" [Repo: statement added in 7e1860b35, 2026-07-02]. [Open: not re-verified on the active release; run the check or generation it describes on a current org before relying on it.]

## Common Extract Architecture Pitfalls

| Pitfall | Symptom | Root Cause | Fix |
|---------|---------|------------|-----|
| Cartesian product | N×M rows instead of N+M | Two multi-record sequences at the same nesting level | Nest child under parent via hierarchical OutputFieldName |
| FilterGroup cartesian | Records × groups explosion | Multiple FilterGroups on a nested child sequence | Use separate independent hierarchy instead of OR filters |
| Missing children | Only top-level records' children appear | Parent sequence has restrictive filter (e.g., ParentId = null) | Create separate root query without the restriction |
| Singleton instead of array | One object instead of array | Root-level OutputFieldName or all records collapse to same context | Nest under a parent (e.g., `Quote:MyArray` not just `MyArray`) |
| Null field values | Field silently blank | Relationship traversal without explicit join sequence | Use direct field or add join sequence for intermediate object |
| Output path confusion | Data in wrong JSON location | Using internal hierarchy paths for output field mappings | Use separate top-level output path (e.g., `Line:*` not `Quote:QuoteLineItem:*`) |
| Mixed-depth leakage | Parent + child count entries (e.g., 7+5=10 instead of 5) | Field mappings for same output array read from different hierarchy depths | All mappings must read from same depth — use redundant join for parent fields |
| Grantless parents in array | Empty rows for records without children | No subquery filtering; parent-level mapping includes all parents | Use child-first hierarchy with redundant parent join at child level |

## Symptoms and fixes

| Symptom | Cause | Fix |
|---------|-------|-----|
| All tokens blank | Extract failing (duplicates, NPE) | Check for duplicate object queries, null OutputObjectName |
| Success with an empty (frame-only) document for one user, and no administrator has generated from the same mappers since the build or the last mapper save | Not known | Workaround: an administrator generates once from a template that uses the same mappers. Omnistudio User helped in one case and not in another [Measured: 2026-11-30 and 2026-12-26, 264, scratch builds] ([When the first document is empty](quote-line-attributes-and-rep-access.md#when-the-first-document-is-empty)) |
| Success with an empty document or blank fields for one user, still there after such an administrator's run | Can be a missing read on the source records or fields [Measured: 2026-11-26, 264, scratch] | Check the user's object and field reads, and grant what is missing ([A rep can't generate, or prints blanks](quote-line-attributes-and-rep-access.md#a-rep-cant-generate-or-prints-blanks)) |
| `getOutputObjectName() is null` | Item missing OutputObjectName | Set `OutputObjectName: "json"` on all items |
| "mandatory details missing" in UI | Same as above, or missing InputFieldName on object queries | Add required fields |
| `[object Object]` for images | Org below Release 256 (DocGen 1.0) `[inferred: threshold not in the 264 snapshot]` | Upgrade org; or use RTB_ with HTML `<img>` as fallback |
| IMG_ token consumed, no image | Missing `width`/`height`, or Integration User can't access file | Add both dimensions + add Integration User to Content Library |
| Engine crash: `Cannot read properties of undefined (reading '0')` | `src` has ContentVersion ID (`068`) or file Title | Use ContentDocument ID (`069`) only |
| HYP_ shows red "URL is invalid" error | Wrong field name (`src` instead of `url`) or token formatted as Word hyperlink | Use `"url"` field (not `"src"`); ensure token is plain text in template |
| Template locked for edits | Active status | Deactivate (`IsActive: false, Status: Draft`) first |
| Specific token blank | Field not in Extract or Transform | Trace: is field queried? Is it mapped through both ODTs? |
| Repeating section empty | Formula item missing or wrong ResultPath | Check formula at `OutputCreationSequence: 0` |
| Formula produces no output | Unsupported function (FormulaConverted is null) | Check `FormulaConverted` field — if null, the function isn't supported. See "Formula Function Catalog" in `extract-engine-reference.md` |
| ODT Name rejected on create | Contains underscores or spaces | Use camelCase only — alphanumeric, no special chars |
| More array entries than expected | Field mappings at mixed hierarchy depths | Run `docgen_odt_inspect_hierarchy.py` — all mappings for same output array must be at uniform depth |
| Array is singleton (object, not list) | OutputFieldName at root level | Nest under parent: use `Root:ArrayName` not just `ArrayName` |
| Missing child records in output | Parent sequence has restrictive filter | Child sequences inherit parent scope — create independent hierarchy with broader filter |
| N×M×G explosion in child results | Multiple FilterGroups on nested sequence | Each parent × each FilterGroup evaluated independently — use single FilterGroup or separate hierarchy |

## Read the generated output, not the status

With a Context Service template, a section that renders **empty while the process reports `Success`** is the
failure signature: a transformation that joined nothing, a section name the transformed JSON does not carry,
or a token that does not match the node. Download the document and read it, and compare the row counts with a
SOQL count. To see what the template actually receives, point a throwaway `ind_docgen_api.OpenInterface`
plug-in at the template and return the token data as text (its `invokeMethod` must return `Boolean`; DML in it
fails silently). See `data-processing-engine/references/context-service-transforms.md`.

`docgen_template_manage.py create/upload/replace` create and verify the `DocumentTemplateContentDoc` link;
`update` on an active template needs `--reactivate` (it deactivates, edits and reactivates, since an active
template's fields are read-only); `status` shows the context fields.

For a Context Service template, `create` and `update` also take `--context-definition`, `--context-mapping`,
`--context-filter`, `--context-transformation` and `--custom-class`; `update` needs the template deactivated first.
