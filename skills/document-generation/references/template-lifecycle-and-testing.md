# Template Lifecycle, Execution and Testing

Read when managing a DocumentTemplate (list, replace, create, download), executing an Extract or Transform on its own, linting or diffing ODTs, or running a full generation to verify output. Parent: [document-generation](../SKILL.md).

> Provenance: content without its own tag comes from this skill's entry point as of 661e50bbb, which stated "Verified on Release 262, API v67.0" [Repo: statement added in 7e1860b35, 2026-07-02]. [Open: that content is not re-verified on the active release; run the check or generation it describes on a current org before relying on it.]

## ODT Context for Template Authors

| Path | Use When | Supportability |
|------|----------|----------------|
| **Metadata API** (`.rpt-meta.xml`) | Committed assets, CI/CD, `prepare_docgen` | Fully supported — official metadata type since API v54.0 |
| **OmniStudio Designer UI** | Prototyping, visual editing | Fully supported |
| **SObject REST API** (`docgen_odt_*`) | Scratch-org repair, rapid iteration, debugging | **Internal use only** — not supported for production |

### Metadata API (Primary)

ODTs are source-controlled as XML in `unpackaged/post_docgen/omniDataTransforms/` (the manufacturing price
contract's two are in `unpackaged/post_manufacturing_docgen/omniDataTransforms/`, deployed by `prepare_manufacturing`):
```
unpackaged/post_docgen/omniDataTransforms/
  RLMQuoteExtractBasic_1.rpt-meta.xml
  RLMQuoteTransformBasic_1.rpt-meta.xml
  BillingDocumentGenerationGetInvoiceDetails_1.rpt-meta.xml
  ...
```

Deploy via `cci flow run prepare_docgen --org dev-scratch`. See
`docs/guides/docgen-setup.md` for the full 10-step deployment sequence
(formula field pre-deploy, ODT seed workaround, binary fix).

### SObject REST API (ODT Experimentation Only)

> **Salesforce official warning** (from [SObject API reference](https://developer.salesforce.com/docs/industries/industries-common-dev/guide/sforce-api-objects-omnidatatransform.html)):
> *"This object and associated records are only for internal use. Don't perform
> any create, edit, or delete operations on this object. Modifying or deleting
> this object's records may result in errors with your implementation."*

The ODT helper scripts (`docgen_odt_*`) use this API for rapid scratch-org
iteration. They are appropriate for:
- Debugging blank output (inspecting/fixing items quickly)
- Cloning an ODT to experiment with variations
- Validating item structure before committing as Metadata API XML
- **Executing Extracts/Transforms** for automated testing (`docgen_odt_execute.py`)
- **Full document generation** end-to-end (`docgen_template_generate.py`)

They are **NOT** appropriate for production deployment.

### Template Lifecycle Management

The `docgen_template_manage.py` script manages the full DocumentTemplate
lifecycle: list, inspect, activate/deactivate, upload/replace binary,
create new templates, and download source or generated files.

An API-created template needs a `DocumentTemplateContentDoc` link to its `ContentDocument` before any
generation will run, and its clause tokens stay blank until the token list is saved (see
[architecture-and-tokens.md](architecture-and-tokens.md#clause-tokens-document-clause-library))
[Measured: 2026-12-16, 264.15.x (USA1016), ent-r1 harness build]. `docgen_template_manage.py create`,
`upload` and `replace` make the link and check it.

```bash
# List all templates in an org
python skills/document-generation/scripts/docgen_template_manage.py list --org dev-scratch

# Show detail for a specific template
python skills/document-generation/scripts/docgen_template_manage.py status RLM_QuoteProposal --org dev-scratch

# Full replace lifecycle (deactivate → upload → reactivate)
python skills/document-generation/scripts/docgen_template_manage.py replace RLM_QuoteProposal template.docx --org dev-scratch

# Download template source .docx
python skills/document-generation/scripts/docgen_template_manage.py download --template RLM_QuoteProposal --org dev-scratch -o out.docx

# Download generated output by ContentVersion ID (from DGP ResponseText)
python skills/document-generation/scripts/docgen_template_manage.py download --version-id 068XXXXXXXXXXXXAAA --org dev-scratch -o out.pdf

# Create new template with ODT wiring (creates a Draft with its content link)
python skills/document-generation/scripts/docgen_template_manage.py create RLM_NewProposal template.docx --org dev-scratch \
  --extract-odt RLMQuoteProposalExtract --transform-odt RLMQuoteProposalTransform \
  --usage-type Revenue_Lifecycle_Management
# save the clause token list if used, and only then:
python skills/document-generation/scripts/docgen_template_manage.py activate RLM_NewProposal --org dev-scratch
```

An active status does not prove that the template can generate: generate a document to check.

Use `--template-id <2dt...>` or `--content-doc-id <069...>` on mutating
commands when disambiguation is needed.

**Key behaviors:**
- DGP `ResponseText` returns 15-char ContentVersion IDs (e.g., `068xxxxxxxxxxxx`);
  the download command accepts both 15- and 18-char IDs.
- Generated `.docx` output is inspectable with `python-docx` (tables, paragraphs,
  token fill values). PDF output is compressed and requires `poppler` for text
  extraction — prefer downloading the `.docx` intermediate for verification.
- To get both `.docx` and `.pdf` from a single DGP run, set
  `"keepIntermediate": true` in `RequestText`.
- `RequestText` must include `templateContentVersionId` (the 068 ID of the
  template binary). Without it, DGP returns `INVALID_INPUT`.

### Metadata deploy, versions and activation

[Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]
- A `.dt` plus `.dt-meta.xml` deploy lands `Status=Draft`, `IsActive=false` even when the meta says
  `<isActive>true</isActive>` and `<status>Active</status>`, and its file is linked into the same content library
  (`ContentDocumentLink.LinkedEntityId` prefix `058`, `ShareType` I, `Visibility` AllUsers) as the shipped templates.
- Deploying two templates, and four templates built from the four shipped `.dt` files, with different `.dt` files in
  one deploy keeps each template's own binary (the ContentVersion `Checksum` of each equals the MD5 of its source
  file). The shipped `cci task run deploy_post_docgen` on a harness-built org added no new version [Open: condition under the next bullet], and each of
  its four templates' latest `Checksum` equals the MD5 of its `.dt` file; that run does not isolate a fresh batch
  deploy. `fix_document_template_binaries` is a guard for a batch deploy seen in or before March 2026 that left templates with the wrong binary [Repo: commit
  4566619a7; cause not isolated]; it finds the checksums equal and uploads nothing.
- Redeploying a throwaway template creates version N+1 as `Draft` (`..._2`) every time, including an unchanged
  redeploy, a redeploy that changes the meta, and a redeploy over an `Active` version N, through `sf project deploy start` and the CCI
  `deploy` task alike. The shipped `deploy_post_docgen` rerun added no version to the four shipped Active templates
  with the same meta shape; the condition that decides this is not isolated [Open: redeploy an unchanged shipped-shape template that is Active on a scratch org, then the shipped template, and compare versions]. For the two manufacturing templates, an unchanged redeploy added no version while version 1 was Active, and one Draft version each time once version 1 was Archived [Measured: 2026-12-25, 264, scratch org]. Version N keeps its status and its file. Activating version N+1 (`IsActive=true`,
  `Status=Active`) sets version N to `Archived`, `IsActive=false`, with no separate deactivation.
- `Status = 'Inactive'` fails with `INVALID_OR_NULL_FOR_RESTRICTED_PICKLIST ... bad value for restricted picklist field:
  Inactive`; the values are `Draft`, `Active` and `Archived`.
- A template activates while its extract and transform ODTs are inactive; the mapper activation order is not enforced
  by the template update. A generation run from a Quote with both ODTs inactive (`IsActive=false`) finished
  `Success` and wrote a `.docx` of the same size as the run with the ODTs active; the *Before generation*
  checklist in `SKILL.md` still asks for Active ODTs.
- A placeholder split over two runs of the same formatting (`{{Plain` + `Text}}`) resolves in the output.
- A hand-built minimal `.docx` (only `document.xml`, content types and rels) fails generation with
  "Cannot read properties of undefined (reading 'asText')"; the same body inside a copy of a shipped `.dt` package
  generates.

### Context Service DGP Contract

When `DocumentTemplate.TokenMappingMethodType` is `ContextService`, the
Document Generation engine resolves the definition and mapping from the template.
Set the DGP fields as follows:

| Field | Required value |
|-------|----------------|
| `ReferenceObject` | Root source-record ID |
| `DocGenAdditionalInputType` | `ContextService` |
| `DocGenAdditionalInput` | The same root source-record ID as a plain string |

Do not put the Context Service runtime API's `{"inputData": ...}` request body in
`DocGenAdditionalInput`. For a hierarchical context, map each auto-created child
`ParentReference` to the child SObject's lookup to its parent (for example,
`QuoteLineItem.QuoteId`) so repeating template sections hydrate correctly.

### OmniStudio REST API (Execution & Testing)

The OmniStudio REST endpoint executes ODTs with standard OAuth (no
Lightning session needed). Works for both Extracts and Transforms:

```bash
# Execute an Extract against a record
python3 "<skill_dir>/scripts/docgen_odt_execute.py" RLMQuoteProposalExtract --record-id 0Q0XXXXXXXXXXXXAAA --target-org dev-scratch

# Execute a Transform (pass Extract output as input)
python3 "<skill_dir>/scripts/docgen_odt_execute.py" RLMQuoteProposalTransform --input extract_output.json --target-org dev-scratch

# Pipeline: Extract → Transform (--json pipes output)
python3 "<skill_dir>/scripts/docgen_odt_execute.py" RLMQuoteProposalExtract --record-id 0Q0XXXXXXXXXXXXAAA --target-org dev-scratch --json > /tmp/e.json
python3 "<skill_dir>/scripts/docgen_odt_execute.py" RLMQuoteProposalTransform --input /tmp/e.json --target-org dev-scratch

# Full end-to-end generation: see the docgen_template_generate.py examples under Helper scripts below
```

Use this for:
- Automated validation of Extract output (entry counts, field presence)
- Phantom-entry detection (compare expected vs actual entry count)
- Transform output verification before wiring to a template
- End-to-end template smoke tests (DGP script triggers generation + polls)

### Static inspection — validate and diff without executing

Two helpers read an ODT's items straight from the org, so they work before you
have a record to execute against:

```bash
# Lint one ODT's items: null fields, duplicate keys, malformed dot notation
python3 "<skill_dir>/scripts/docgen_odt_validate.py" RLMQuoteProposalExtract --target-org dev-scratch

# Diff two ODTs item-by-item — the fastest way to find what a clone lost
python3 "<skill_dir>/scripts/docgen_odt_compare.py" RLMQuoteProposalExtract RLMInvoiceExtract --target-org dev-scratch

# Create an ODT from a JSON spec (--example extract|transform emits a starter spec)
python3 "<skill_dir>/scripts/docgen_odt_create.py" spec.json --target-org dev-scratch
```

`docgen_odt_create.py`'s spec format, cloning patterns, and shell-escaping
pitfalls are in `data-mapper-authoring.md`; `../../odt-authoring/SKILL.md` covers
authoring the mapper itself.

Reach for `docgen_odt_validate.py` when an Extract returns empty or partial
output and you want to rule out the mapper before blaming the data, and for
`docgen_odt_compare.py` when a cloned ODT misbehaves — cloning is the pattern
this skill recommends (see `data-mapper-authoring.md`), and a silent item drop
during a clone is its characteristic failure.

## Adding a new field to an existing template

1. **Template**: Add `{{NewField}}` token in the `.docx`
2. **Extract**: Add field mapping item — `InputFieldName: "Object:FieldApiName"`,
   `OutputFieldName: "NewField"`, `OutputObjectName: "json"`
3. **Transform**: Add pass-through — `InputFieldName: "NewField"`,
   `OutputFieldName: "NewField"`, `OutputObjectName: "json"`
4. **If field is on a new object**: Add object query item first (with proper
   Seq, InputFieldName, FilterValue, FilterGroup)
5. **Re-toggle** both ODTs (`IsActive` false → true)
6. **Upload** new `.docx` (deactivate template → replace file → reactivate)
7. **Generate** as the target persona, then as an administrator, then as the persona again, and read all three
   documents; only the last shows whether the persona can read the new field (*Runtime permissions* in [SKILL.md](../SKILL.md))

A complete Extract + Transform pipeline with all items, through the API: [data-mapper-authoring.md](data-mapper-authoring.md).

## Helper scripts

The template scripts are in `scripts/docgen/`. The ODT scripts are in this skill
([toolkit-scripts.md](toolkit-scripts.md)) and need no requirements file.
Install deps first: `pip install -r skills/document-generation/scripts/requirements.txt`

```bash
# ODT workflows are covered by ../../odt-authoring/SKILL.md (docgen_odt_* commands).

# Extract all mustache tokens from a .docx template
python skills/document-generation/scripts/docgen_template_extract_tokens.py template.docx
python skills/document-generation/scripts/docgen_template_extract_tokens.py template.docx --validate-transform RLMQuoteProposalTransform --org dev-scratch

# Build/modify .docx templates programmatically (requires python-docx)
# NOTE: replace/audit operate on body + tables only — headers/footers NOT searched.
# Use docgen_template_extract_tokens.py for full-template token inventory (includes headers/footers).
python skills/document-generation/scripts/docgen_template_build.py create layout.json --output template.docx
python skills/document-generation/scripts/docgen_template_build.py replace template.docx --tokens '{"Old": "New"}'
python skills/document-generation/scripts/docgen_template_build.py audit template.docx
python skills/document-generation/scripts/docgen_template_build.py --example > layout.json   # generate layout spec

# Full document generation (DGP): Extract → Transform → .docx → PDF
python skills/document-generation/scripts/docgen_template_generate.py --record-id 0Q0XXXXXXXXXXXXAAA --template-id 2dtXXXXXXXXXXXXAAA --org dev-scratch
python skills/document-generation/scripts/docgen_template_generate.py --record-id 0Q0XXXXXXXXXXXXAAA --template-id 2dtXXXXXXXXXXXXAAA --org dev-scratch --no-convert  # .docx only
python skills/document-generation/scripts/docgen_template_generate.py --record-id 0Q0XXXXXXXXXXXXAAA --template-id 2dtXXXXXXXXXXXXAAA --org dev-scratch --title "Custom Name"
python skills/document-generation/scripts/docgen_template_generate.py --record-id 0Q0XXXXXXXXXXXXAAA --template-id 2dtXXXXXXXXXXXXAAA --org dev-scratch --dry-run
```
