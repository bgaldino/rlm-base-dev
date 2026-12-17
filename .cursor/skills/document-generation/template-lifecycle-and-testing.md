# Template Lifecycle, Execution and Testing

Read when managing a DocumentTemplate (list, replace, create, download), executing an Extract or Transform on its own, linting or diffing ODTs, or running a full generation to verify output. Parent: [document-generation](SKILL.md).

> Provenance: moved unchanged from this skill's entry point as of 661e50bbb, which stated "Verified on Release 262, API v67.0" [Repo: statement added in 7e1860b35, 2026-07-02]. [Open: not re-verified on the active release; run the check or generation it describes on a current org before relying on it.]

## ODT Context for Template Authors

| Path | Use When | Supportability |
|------|----------|----------------|
| **Metadata API** (`.rpt-meta.xml`) | Committed assets, CI/CD, `prepare_docgen` | Fully supported — official metadata type since API v54.0 |
| **OmniStudio Designer UI** | Prototyping, visual editing | Fully supported |
| **SObject REST API** (`docgen_odt_*`) | Scratch-org repair, rapid iteration, debugging | **Internal use only** — not supported for production |

### Metadata API (Primary)

ODTs are source-controlled as XML in `unpackaged/post_docgen/omniDataTransforms/`:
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
[Measured: 2026-12-16, 264.15.x (USA1016), ent-r1 harness build]. `docgen_template_manage.py create`
makes no content link; check for one after create.

```bash
# List all templates in an org
python scripts/docgen/docgen_template_manage.py list --org dev-scratch

# Show detail for a specific template
python scripts/docgen/docgen_template_manage.py status RLM_QuoteProposal --org dev-scratch

# Full replace lifecycle (deactivate → upload → reactivate)
python scripts/docgen/docgen_template_manage.py replace RLM_QuoteProposal template.docx --org dev-scratch

# Download template source .docx
python scripts/docgen/docgen_template_manage.py download --template RLM_QuoteProposal --org dev-scratch -o out.docx

# Download generated output by ContentVersion ID (from DGP ResponseText)
python scripts/docgen/docgen_template_manage.py download --version-id 068XXXXXXXXXXXXAAA --org dev-scratch -o out.pdf

# Create new template with ODT wiring (creates a Draft; no content link is made)
python scripts/docgen/docgen_template_manage.py create RLM_NewProposal template.docx --org dev-scratch \
  --extract-odt RLMQuoteProposalExtract --transform-odt RLMQuoteProposalTransform \
  --usage-type Revenue_Lifecycle_Management
# then link the file (DocumentTemplateContentDoc), save the clause token list if used, and only then:
python scripts/docgen/docgen_template_manage.py activate RLM_NewProposal --org dev-scratch
```

`create --activate` reports "Status: Active" without a content link, so it does not prove the template can generate.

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

### Authoring a Context Service template

Checklist for a new `ContextService` template (or one ported from another
document tool). Each item is a trap that fails silently or late.

1. **No inline format switches.** Format modifiers such as `\# Currency`,
   `\@ date`, `:currency` or `| currency` render **blank** under Context
   Service. Formatting must arrive in the data: map a STRING attribute to a
   Text formula field that formats the value (`TEXT()`, `"$" & TEXT(...)`,
   date part concatenation). Decide this per token before building the plan,
   because changing an attribute's type later means rebuilding the definition
   (item 5).
2. **Attributes map to fields on the node's own SObject.** `sObjectField` cannot
   traverse relationships, so surface parent/related values (account name,
   contact name, partner address, product family) as formula fields on that
   SObject, and grant them read FLS in the permission set the generating user
   holds. A missing FLS grant yields a blank, not an error.
3. **Check formula limits before relying on a field.** Some standard rollups
   (for example `Quote.GrandTotal`, `QuoteLineItem.TotalPrice`) and long text
   areas cannot be referenced in formulas; derive from fields that can
   (`Subtotal`, `UnitPrice * Quantity`) and record the approximation (such as
   header-level discounts not being reflected) in the template's doc section.
4. **Creating the DocumentTemplate.** For a repo-shipped template, add a `.dt` +
   `.dt-meta.xml` pair under `unpackaged/post_docgen/documentTemplates/` (deploys
   as Draft), then let `activate_docgen_templates` and
   `fix_document_template_binaries` activate it and upload the real binary. For
   a one-off or experiment, `docgen_template_manage.py create <name> <file>
   --mapping-method ContextService --context-definition <def> --context-mapping
   <map>` creates it directly (both context flags are required with
   `ContextService`, and rejected without it; the platform refuses a Context
   Service template without them); `update` takes the same two flags
   to re-point an existing template. Use `replace` for later binary-only
   iterations, and copy the final docx back over the repo `.dt` so the two stay
   identical.
5. **Changing an attribute on an active definition is blocked** (a `DataType`
   PATCH fails with `Cannot modify/delete an active context definition`; see the
   active-version matrix in
   [context-service authoring-and-lifecycle](../context-service/authoring-and-lifecycle.md)).
   To change an attribute's type on a definition you own, deactivate and delete it
   with `scripts/context_service/definition/delete_context.py --developer-name
   <name> --deactivate-first --delete-definition --confirm-delete`, then rerun
   `apply_context_docgen`. The template binds by definition/mapping name, so it
   keeps working once the definition is recreated. Never do this to a
   definition other templates or customers depend on.
6. **Optional blocks use section-as-conditional** keyed on a scalar token
   (`{{#AgencyName}}...{{/AgencyName}}`), not an inline format switch.
7. **Blank output usually means an unset source field, not a token bug.**
   When a token renders empty, query the source record first (for example an
   unset lookup behind a formula) before editing the template or plan. Seed
   demo records with every field the template reads.
8. **Binary-fix scope.** `fix_document_template_binaries` re-uploads a new
   ContentVersion for *every* repo template by default. While iterating on one
   template, pass `-o template_names <Name>[,<Name>...]` (the `.dt-meta.xml`
   `<name>`) to touch only those; an unknown name fails the task. Run it
   unfiltered only after a batch deploy, where the wrong-binary bug applies.
9. **Porting from another tool's template.** Map each source token to a
   context attribute, drop columns/fields that have no source rather than
   inventing custom fields, and edit the docx with a run-preserving tool (keep
   the formatting of the existing run) rather than retyping paragraphs.
   Preserve headers/footers and images; `docgen_template_build.py replace`
   does not search headers/footers. Generated PDFs may use a fallback font if
   the template's fonts are not on the renderer; check output, not just the
   docx.

### OmniStudio REST API (Execution & Testing)

The OmniStudio REST endpoint executes ODTs with standard OAuth (no
Lightning session needed). Works for both Extracts and Transforms:

```bash
# Execute an Extract against a record
python scripts/docgen/docgen_odt_execute.py RLMQuoteProposalExtract --record-id 0Q0XXXXXXXXXXXXAAA --org dev-scratch

# Execute a Transform (pass Extract output as input)
python scripts/docgen/docgen_odt_execute.py RLMQuoteProposalTransform --input extract_output.json --org dev-scratch

# Pipeline: Extract → Transform (--json pipes output)
python scripts/docgen/docgen_odt_execute.py RLMQuoteProposalExtract --record-id 0Q0XXXXXXXXXXXXAAA --org dev-scratch --json > /tmp/e.json
python scripts/docgen/docgen_odt_execute.py RLMQuoteProposalTransform --input /tmp/e.json --org dev-scratch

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
python scripts/docgen/docgen_odt_validate.py RLMQuoteProposalExtract --org dev-scratch

# Diff two ODTs item-by-item — the fastest way to find what a clone lost
python scripts/docgen/docgen_odt_compare.py RLMQuoteProposalExtract RLMInvoiceExtract --org dev-scratch

# Create an ODT from a JSON spec (--example extract|transform emits a starter spec)
python scripts/docgen/docgen_odt_create.py spec.json --org dev-scratch
```

`docgen_odt_create.py`'s spec format, cloning patterns, and shell-escaping
pitfalls are in `data-mapper-authoring.md`; `odt-authoring/SKILL.md` covers
authoring the mapper itself.

Reach for `docgen_odt_validate.py` when an Extract returns empty or partial
output and you want to rule out the mapper before blaming the data, and for
`docgen_odt_compare.py` when a cloned ODT misbehaves — cloning is the pattern
this skill recommends (see `data-mapper-authoring.md`), and a silent item drop
during a clone is its characteristic failure.

## Helper scripts

Scripts in `scripts/docgen/` support document generation workflows.
Install deps first: `pip install -r scripts/docgen/requirements.txt`

```bash
# ODT workflows are covered by ../odt-authoring/SKILL.md (docgen_odt_* commands).

# Extract all mustache tokens from a .docx template
python scripts/docgen/docgen_template_extract_tokens.py template.docx
python scripts/docgen/docgen_template_extract_tokens.py template.docx --validate-transform RLMQuoteProposalTransform --org dev-scratch

# Build/modify .docx templates programmatically (requires python-docx)
# NOTE: replace/audit operate on body + tables only — headers/footers NOT searched.
# Use docgen_template_extract_tokens.py for full-template token inventory (includes headers/footers).
python scripts/docgen/docgen_template_build.py create layout.json --output template.docx
python scripts/docgen/docgen_template_build.py replace template.docx --tokens '{"Old": "New"}'
python scripts/docgen/docgen_template_build.py audit template.docx
python scripts/docgen/docgen_template_build.py --example > layout.json   # generate layout spec

# Full document generation (DGP): Extract → Transform → .docx → PDF
python scripts/docgen/docgen_template_generate.py --record-id 0Q0XXXXXXXXXXXXAAA --template-id 2dtXXXXXXXXXXXXAAA --org dev-scratch
python scripts/docgen/docgen_template_generate.py --record-id 0Q0XXXXXXXXXXXXAAA --template-id 2dtXXXXXXXXXXXXAAA --org dev-scratch --no-convert  # .docx only
python scripts/docgen/docgen_template_generate.py --record-id 0Q0XXXXXXXXXXXXAAA --template-id 2dtXXXXXXXXXXXXAAA --org dev-scratch --title "Custom Name"
python scripts/docgen/docgen_template_generate.py --record-id 0Q0XXXXXXXXXXXXAAA --template-id 2dtXXXXXXXXXXXXAAA --org dev-scratch --dry-run
```
