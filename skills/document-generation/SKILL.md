---
name: document-generation
description: >-
  Create, modify, and troubleshoot Salesforce OmniStudio .docx templates and
  DocumentTemplate lifecycle operations. Use for token mapping, template activation,
  document generation, or output verification; use odt-authoring for deep
  OmniDataTransform mapper work.
metadata:
  area: transactions
  title: "Document Generation"
  router: "Create/modify `.docx` templates + DocumentTemplate lifecycle"
  writes_org: "true"
  min_door: "knowledge"
  full_doors: "build"
  org_needs: "docgen-bundle"
---

# OmniStudio Document Generation

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone with the build toolchain (the `toolchain` skill). Paths outside this folder: <https://github.com/bgaldino/rlm-base-dev/tree/main/> (the current release line).
<!-- END GENERATED: needs -->

<!-- BEGIN GENERATED: org needs -->
**Org needs.** This skill's commands and scripts read, call or depend on each thing below, so check them before the first one runs. Each query is a read and runs with plain `sf data query` (no Tooling API flag).

| Need | Query | When present | Where it comes from |
|---|---|---|---|
| the document generation permission set | `SELECT Name FROM PermissionSet WHERE Name = 'RLM_DocGen'` | 1 row | Revenue Cloud Base Foundations: the optional document generation bundle (`unpackaged/post_docgen`) |

Fewer rows than shown, or `IsActive` false: the need is not met. Say which need and where it comes from, and do not run the steps that use it until the person chooses. A query that fails: could not tell; say so, and do not count it as present. Unless a row says otherwise, the queries were measured as an admin user; as another user, treat an empty result as could not tell. A met need shows the thing exists, not that the skill will work.
<!-- END GENERATED: org needs -->

Use this skill when creating, modifying, or troubleshooting Salesforce OmniStudio
document templates (`.docx`) and DocumentTemplate lifecycle operations.

## Quick Rules

1. **Template needs two ODT names** — DocumentTemplate must reference one Extract
   and one Transform ODT by name.
2. **Token syntax** — use `{{FieldName}}` for scalars, `{{#Section}}...{{/Section}}`
   for repeating rows, and `{{IMG_name}}` for images.
3. **Use canonical template scripts** — `docgen_template_*` is the only public
   command surface for template build, token extraction, lifecycle, and generation.
4. **Deactivate before mutable edits** — set template to Draft before binary or
   metadata updates; reactivate only after changes are complete.
5. **Generate to verify behavior** — use `docgen_template_generate.py` for
   end-to-end smoke tests after template or mapper updates.
6. **Keep Context Service input separate from runtime Context API input.** For a
   Context Service DocumentGenerationProcess, set `DocGenAdditionalInputType`
   to `ContextService` and pass the root entity ID as the plain
   `DocGenAdditionalInput` value. The runtime `{"inputData": ...}` shape does
   not belong in that DGP field.
7. **Keep template and mapper changes in sync** — if token structure changes,
   confirm Extract/Transform output alignment before reactivation.
8. **Route ODT deep work to ODT skill** — hierarchy design, mapper structure,
   filter semantics, and array-depth debugging live in `../odt-authoring/SKILL.md`.
9. **Dynamic image contract is strict** — `IMG_*:src` must resolve to
   ContentDocument (`069`) plus width/height; see `references/dynamic-images.md`.


## DO NOT

- **DO NOT** use dot notation in Extract `InputFieldName` — use colons
  (`Invoice:PaymentTerm:Name`, not `Invoice.PaymentTerm.Name`).
- **DO NOT** leave `OutputObjectName` null on any OmniDataTransformItem — this
  causes a runtime NPE that silently produces empty output.
- **DO NOT** create duplicate object query items — duplicates can cause the entire
  Extract to fail silently, producing no data.
- **DO NOT** pass a ContentVersion Id (`068`) or file Title to `IMG_token:src` —
  only ContentDocument Id (`069`) works; others crash the engine.
- **DO NOT** omit `width` or `height` from `IMG_` token objects — the image
  silently fails to render if either dimension is missing.
- **DO NOT** edit `TargetOutputFileName` or `MapperOmniDataTransformName` while the
  DocumentTemplate or ODT is Active — deactivate first.
- **DO NOT** use the SObject REST API to create/edit/delete ODTs in shared,
  production, or customer orgs — the official docs say these records are "for
  internal use only." Use Metadata API XML instead.

## Entry Conditions

| Task | Use this skill? |
|------|-----------------|
| Create a new `.docx` invoice/quote/contract template | Yes |
| Wire up Extract + Transform ODTs for a template | Use `../odt-authoring/SKILL.md` |
| Add fields/tokens to an existing template | Yes |
| Troubleshoot blank output or generation errors | Yes |
| Add dynamic images to a template | Yes — see `references/dynamic-images.md` |
| Size a large document or a large quote, or plan a move off package templates | Yes — see `references/large-files-and-limits.md` |
| Print configurator attributes on a quote line, or fix a rep's generation | Yes — see `references/quote-line-attributes-and-rep-access.md` |
| Create ODT items programmatically via API | Use `../odt-authoring/SKILL.md` |

## Where the depth lives

| Task | Read |
|---|---|
| List, replace, create or download a template; execute an Extract or Transform; lint or diff ODTs; generate end to end; helper scripts; Context Service DGP fields | [template-lifecycle-and-testing.md](references/template-lifecycle-and-testing.md) |
| Stage-by-stage data flow; token syntax (scalar, section, IF_, IMG_, HYP_, RTB_); page-break rules | [architecture-and-tokens.md](references/architecture-and-tokens.md) |
| Extract and Transform item fields; the DocumentTemplate record | [item-types-and-template-record.md](references/item-types-and-template-record.md) |
| Blank or wrong output, engine errors, Extract architecture pitfalls | [troubleshooting.md](references/troubleshooting.md) |
| Create Extract and Transform ODTs through the API, cloning patterns, shell escaping | [data-mapper-authoring.md](references/data-mapper-authoring.md) |
| Formula catalog, filter mechanics, hierarchy and array semantics, Preview API | [extract-engine-reference.md](references/extract-engine-reference.md) |
| Dynamic images (`IMG_` tokens) | [dynamic-images.md](references/dynamic-images.md) |
| Print configurator attributes on a quote; print lines in Sort Order; a rep's generation fails or prints blanks | [quote-line-attributes-and-rep-access.md](references/quote-line-attributes-and-rep-access.md) |
| Hourly and file size limits, outputs over 10 MB, table of contents, quotes with thousands of lines, managed package templates beside core ones | [large-files-and-limits.md](references/large-files-and-limits.md) |
| What the Salesforce Help says about server-side DocGen: Context Service mapping, context filters (one per template, AND only, up to 5 conditions; live shape and operators: `data-processing-engine/references/context-service-transforms.md`), context transformations (DPE), transform plug-ins | `docs/salesforce/264/help/articles/ind.sf_docgen_*` (the `docgen` preset); DPE itself is `ind.dpe_*` |
| Format currency (or other values) in Context Service tokens with an Apex transform plug-in (`ind_docgen_api.OpenInterface`), with a tested example | `examples/RLM_DocGenCurrencyTransform.cls`, `examples/RLM_DocGenCurrencyTransformTest.cls`; contract in `skills/data-processing-engine/references/context-service-transforms.md` |

## Validation Checks

### Before generation

1. Both ODTs are Active (`IsActive: true`); keep them Active, although a 264.15.6 generation with them inactive succeeded (see `references/template-lifecycle-and-testing.md`)
2. DocumentTemplate references correct ODT names (exact match, case-sensitive)
3. No items with null `OutputObjectName`:
   ```sql
   SELECT Id, OutputFieldName FROM OmniDataTransformItem
   WHERE OmniDataTransformationId = '<id>' AND OutputObjectName = null
   ```
4. No duplicate object query items (same Seq + OutputFieldName + FilterValue)
5. All object queries have `InputFieldName` and `FilterGroup` set
6. Field mapping paths use colons, not dots

Offline: `python scripts/docgen/docgen_template_extract_tokens.py <template.docx>` lists the tokens a
`.docx` carries, headers and footers included, before anything is uploaded.

### Read the generated output, not the status

With a Context Service template, a section that renders **empty while the process reports `Success`** is the
failure signature: a transformation that joined nothing, a section name the transformed JSON does not carry,
or a token that does not match the node. Download the document and read it, and compare the row counts with a
SOQL count. To see what the template actually receives, point a throwaway `ind_docgen_api.OpenInterface`
plug-in at the template and return the token data as text (its `invokeMethod` must return `Boolean`; DML in it
fails silently). See `data-processing-engine/references/context-service-transforms.md`.

`docgen_template_manage.py create/upload/replace` create and verify the `DocumentTemplateContentDoc` link;
`update` on an active template needs `--reactivate` (it deactivates, edits and reactivates, since an active
template's fields are read-only); `status` shows the context fields.

### Org read-back

Use the SF CLI alias (`<sf_alias_or_username>`) for `--org` and `--target-org`. The script's own
success line is not the check.

- **Template create, replace or activate** (`docgen_template_manage.py create|replace|upload|update|activate`).
  For a Context Service template, `create` and `update` also take `--context-definition`, `--context-mapping`,
  `--context-filter`, `--context-transformation` and `--custom-class`; `update` needs the template deactivated first.
  Wait for: none (synchronous). Run
  `python scripts/docgen/docgen_template_manage.py status <name> --org <sf_alias_or_username>`: `IsActive`
  and `Status` are what you set, `Extract ODT` and `Transform ODT` equal the names you passed
  (exact, case-sensitive), `Tokens` is the count you expect. After `create`, `upload` or `replace` the top `ContentVersion` is newer
  than your write with a size near the new file; `update` and `activate` write no file, so there the top
  `ContentVersion` is the one `status` showed before. For a file write, `download --template <name> --org <sf_alias_or_username> -o <out.docx>`
  and compare it with the source: `cmp` for identical bytes, or `docgen_template_extract_tokens.py` on both and
  diff the token lists.
- **Template deploy or redeploy** (`sf project deploy start` of `.dt` files). Wait for: none (synchronous).
  `SELECT Id, Name, UniqueName, VersionNumber, Status, IsActive FROM DocumentTemplate WHERE Name = '<name>' ORDER BY VersionNumber`:
  Record the rows before the deploy (N rows). Afterwards expect either the same N rows unchanged, or N+1 rows
  with the new version `Draft`, `IsActive` false and the earlier rows untouched. Activating the new version with
  `docgen_template_manage.py activate <name> --org <alias> --template-id <Id of N+1>` (the name matches several versions after a redeploy; the measured path, which sets `IsActive` and `Status`) makes N+1
  `Active`/true and N `Archived`/false; `activate_docgen_templates` (`activateDocgenTemplates.apex` sets only
  `IsActive`) is [Open: activate the new version with the Apex and read back `Status` and the previous version]. The gating check is the binary: get `<069>` with `SELECT ContentDocumentId, LatestContentVersionId FROM DocumentTemplateContentDoc WHERE DocumentTemplateId = '<2dt>'` (fields confirmed by describe on a 264.15.6 org; `UniqueName` on `DocumentTemplate` returned in the query above)
  (or the `status` output), then `SELECT Checksum FROM ContentVersion WHERE ContentDocumentId = '<069>' AND IsLatest = true`
  must equal the MD5 of the `.dt` file; a mismatch fails the read-back. See `references/template-lifecycle-and-testing.md`.
- **ODT create, edit or re-toggle** (Metadata deploy, `docgen_odt_create.py`, `IsActive` false then true).
  Wait for: none. `sf data query --target-org <sf_alias_or_username> -q "SELECT Name, Type, IsActive FROM OmniDataTransform WHERE Name IN ('<extract>','<transform>')"`
  must return one row each with `IsActive` true, then `python scripts/docgen/docgen_odt_validate.py <odt> --org <sf_alias_or_username>`
  reports no null or duplicate items. The lint reads the org only and does not compare items with
  the repo file: for a deploy, retrieve the ODT (*Deployment & Repo Integration* below) and diff it with the file under
  `unpackaged/post_docgen/omniDataTransforms/`; to compare two ODTs in the same org use `docgen_odt_compare.py` (it takes one `--org`, not two).
- **`prepare_docgen`** (deploy, ODT seed, template activation, binary fix, context apply). Wait for:
  none. Also run `python scripts/context_service/definition/diff_context.py --target-org <sf_alias_or_username> --plan-file datasets/context_plans/DocGen/manifest.json` (no `-` rows, no unexplained `~` rows) and
  `SELECT PermissionSet.Name, Assignee.Username FROM PermissionSetAssignment WHERE PermissionSet.Name = 'RLM_DocGen'` for the build user (and the sales rep persona user once `prepare_personas` has run). Run the template and ODT checks above for each template and ODT the flow ships; the
  `fix_document_template_binaries` step is read back by the `download` comparison above: it
  uploads a repo binary only where the latest checksum differs, reads the checksum back after each upload, and fails when a `.dt` matches no template or an upload does not read back (why it
  exists: *Deployment & Repo Integration* below).
- **Generation** (`docgen_template_generate.py`). Wait for: the script polls the Document
  Generation Process, and treats `Success` and `Failure`/`Blocked` as terminal, with a 120 s timeout that returns
  nothing. Timeout is not a result: query
  `SELECT Id, Status, ResponseText FROM DocumentGenerationProcess WHERE Id = '<id>'` until `Success`, or `Failure` or
  `Blocked` (failure; the 264 picklist is `Blocked`, `Failure`, `InProgress`, `Success`, `Waiting`, per
  `scripts/erd/schema_diff/264-clm-schema.json`; `Waiting` and `InProgress` are still running), give up after about 5 minutes (a failure), and read `ResponseText`. Download the output `.docx` (`download --version-id`)
  and confirm the filled token values equal the quote or record data, not blank: an empty PDF can come
  back as Success (*Runtime permissions*).

## Platform Behavior Reference

Verified on Release 262, API v67.0; not re-verified on the active release. These are the key concepts; read
[`extract-engine-reference.md`](references/extract-engine-reference.md) when designing or debugging complex
Extracts (hierarchy semantics, array patterns, Preview API).

### Critical Rules (quick reference)

| Rule | Detail |
|------|--------|
| **Internal ≠ Output paths** | Object query `OutputFieldName` (join scope) is decoupled from field mapping `OutputFieldName` (JSON shape). They share colon syntax but are independent namespaces. |
| **Depth uniformity** | ALL field mappings for the same output array must read from the same internal hierarchy depth. Mixed depths → parent entries leak into child array. |
| **Redundant join for parent fields** | To get a parent's field at child level without leaking grantless parents, re-join the parent object at the child level (Seq N filtering by child FK). |
| **Section-as-conditional** | `{{#FieldName}}...{{/FieldName}}` acts as truthy/falsy gate — renders when non-empty string/array/object; skips when absent, null, false, or empty. |
| **FilterGroup = OR** | Multiple FilterGroups are UNION ALL — on nested sequences this causes N×M×G cartesian explosion. Use only on root queries. |
| **Literals must be quoted** | `FilterValue: "'Active'"` not `FilterValue: "Active"`. Unquoted literals generate no WHERE clause. |
| **No subqueries** | Cannot filter "only parents with children." Use child-first hierarchy + redundant join pattern. |
| **Transform formulas are scalar** | `FormulaResultPath` cannot target per-array-element paths. Use section-as-conditional instead. |

### Runtime permissions (owner decision, 2026-11-25)

A sales rep cannot hold `DocGenRuntimeUser` without the `DocGenDesignerPsl` licence, whichever permission set
carries it; the platform refuses the permission otherwise. `RLM_QuantumBit_Sales_Representative` therefore does
not carry it by design, and a rep who generates documents needs a separately licensed DocGen set (`DocGenUser`,
which the persona group adds). Without it `DocumentTemplate` is not visible. Do not move `DocGenRuntimeUser` into
the rep set to "fix" this.

A generating user also needs Omnistudio runtime access (Omnistudio User, `OmniStudioExecution`, with its
licence) to read the data mapper when its definition is not cached. Without it the run reports Success with an
empty PDF [Measured: 2026-11-30, 264, fresh default scratch build]. A warm cache hides this, so test cold:
[quote-line-attributes-and-rep-access.md](references/quote-line-attributes-and-rep-access.md).

### Formula Quick Reference

Supported: `IF`, `ISBLANK`, `CONCAT`, `SUBSTRING`, `LIST`, `FUNCTION`,
arithmetic, comparisons, `AND`/`OR`/`NOT`, `ABS`/`ROUND`/`FLOOR`/`CEILING`/`MAX`/`MIN`.

**Not supported** (saves silently, produces no output): `CASE`, `LEN`,
`UPPER`/`LOWER`, `TEXT`, `FORMAT`, `VALUE`, `MOD`, `POWER`.

### ODT Naming

Alphanumeric only (no underscores/spaces). Use camelCase: `RLMQuoteExtractBasic`.

## Examples

A complete Extract + Transform pipeline with all items, through the API: `references/data-mapper-authoring.md`.

### Adding a new field to an existing template

1. **Template**: Add `{{NewField}}` token in the `.docx`
2. **Extract**: Add field mapping item — `InputFieldName: "Object:FieldApiName"`,
   `OutputFieldName: "NewField"`, `OutputObjectName: "json"`
3. **Transform**: Add pass-through — `InputFieldName: "NewField"`,
   `OutputFieldName: "NewField"`, `OutputObjectName: "json"`
4. **If field is on a new object**: Add object query item first (with proper
   Seq, InputFieldName, FilterValue, FilterGroup)
5. **Re-toggle** both ODTs (`IsActive` false → true)
6. **Upload** new `.docx` (deactivate template → replace file → reactivate)

## Deployment & Repo Integration

For the full deployment guide, see **`docs/guides/docgen-setup.md`**.

- **Metadata path**: `unpackaged/post_docgen/omniDataTransforms/*.rpt-meta.xml`
- **Deploy flow**: `cci flow run prepare_docgen --org dev-scratch` (10 steps)
- **Fresh-org bug**: ODT INSERT fails when formula fields referenced in `inputFieldName` don't exist yet.
  Steps 3–5 of `prepare_docgen` pre-deploy the fields and seed stub ODT records as a workaround (setup guide).
- **Binary fix**: `fix_document_template_binaries` uploads the repo `.docx` binary after metadata deploy, as a
  guard against a past wrong-binary deploy. What was seen, and what 264.15.6 does:
  [template-lifecycle-and-testing.md](references/template-lifecycle-and-testing.md#metadata-deploy-versions-and-activation).
- **Feature gate**: All steps gated by `project_config.project__custom__docgen`.
- **Context Service alternative**: `RLM_QuoteProposal_CS` uses Context Service
  instead of ODTs — see the setup guide for that path.

### Retrieve an ODT from a scratch org:

```bash
sf project retrieve start --metadata OmniDataTransform:RLMInvoiceGetDetails --target-org dev-scratch
```

Then move the retrieved `.rpt-meta.xml` to `unpackaged/post_docgen/omniDataTransforms/`.

## Related Skills

- `../odt-authoring/SKILL.md` — ODT architecture, mapper design, and execution patterns
- `expression-sets/SKILL.md` — Expression Set authoring (pricing procedures use
  similar Connect/Metadata API patterns)
- `repo-integration/SKILL.md` — Where to place template metadata in the repo
- `sfdmu-data-plans/SKILL.md` — Loading template/ODT records via data plans
