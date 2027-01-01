# Architecture and Token Reference

Read when mapping a template token to its Transform output, or tracing a generation stage by stage. Parent: [document-generation](../SKILL.md).

> Provenance: content without its own tag comes from this skill's entry point as of 661e50bbb, which stated "Verified on Release 262, API v67.0" [Repo: statement added in 7e1860b35, 2026-07-02]. [Open: that content is not re-verified on the active release; run the check or generation it describes on a current org before relying on it.]

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────┐
│                    DocumentTemplate                          │
│  Name: "RLM_InvoiceTemplate_v2"                             │
│  Type: MicrosoftWord                                        │
│  ExtractOmniDataTransformName: "RLMInvoiceGetDetails"       │
│  MapperOmniDataTransformName: "RLMInvoiceTransformDetails"  │
│  TokenMappingMethodType: "OmniDataTransform"                │
│  UsageType: "Invoice"                                       │
└──────────────┬──────────────────────────┬───────────────────┘
               │                          │
    ┌──────────▼──────────┐    ┌──────────▼──────────┐
    │   Extract ODT       │    │   Transform ODT     │
    │   Type: "Extract"   │    │   Type: "Transform" │
    │   InputType: "JSON" │    │   InputType: "JSON" │
    │   OutputType: "JSON"│    │   OutputType: "JSON" │
    └──────────┬──────────┘    └──────────┬──────────┘
               │                          │
    ┌──────────▼──────────┐    ┌──────────▼──────────┐
    │  OmniDataTransform  │    │  OmniDataTransform  │
    │  Items (2 types):   │    │  Items (3 types):   │
    │  • Object Queries   │    │  • Pass-through     │
    │  • Field Mappings   │    │  • Formula          │
    └─────────────────────┘    │  • Image objects    │
                               └─────────────────────┘
```

**Data flow (live-verified via REST API):**

```
1. TRIGGER: DocumentGenerationProcess record inserted
   Input: {"Id": "<recordId>"}
   (DGP reads DocumentTemplate → resolves Extract + Transform names)

2. EXTRACT: POST /omnistudio/dataraptor/<ExtractName>
   - Receives: {"Id": "<recordId>"}
   - Executes object queries (SOQL) per sequence number
   - Applies filters (FilterValue + FilterOperator + FilterGroup)
   - Maps InputFieldName → OutputFieldName on field mapping items
   - Returns: raw data JSON (nested arrays/objects reflecting hierarchy)

3. TRANSFORM: POST /omnistudio/dataraptor/<TransformName>
   - Receives: Extract output JSON (entire response, as-is)
   - Applies: pass-through renames, formula computations (LIST, IF, CONCAT),
     object builders (IMG_, HYP_), Boolean casts (IF_ conditions)
   - Returns: template-ready JSON (keys = exact token names in .docx)

4. RENDER: Engine merges Transform output with .docx template
   - Scalar tokens: {{TokenName}} → replaced with string value
   - Repeating sections: {{#Array}}...{{/Array}} → one row per array element
   - Conditional sections: {{#IF_x}}...{{/IF_x}} → rendered/hidden by Boolean
   - Dynamic content: IMG_, HYP_, RTB_ → rendered per their contract
   - Output: .docx (intermediate)

5. CONVERT (optional): .docx → .pdf via Microsoft 365 service
   - Only when DGP.Type = "GenerateAndConvert"
   - Output: two ContentVersions (068 IDs) — .docx + .pdf

6. COMPLETE: DGP.Status → "Success", ResponseText = comma-separated 068 IDs
```

**Testable at each stage:**
- Stage 2: `python3 "<skill_dir>/scripts/docgen_odt_execute.py" RLMQuoteProposalExtract --record-id 0Q0XXXXXXXXXXXXAAA --target-org dev-scratch`
- Stage 3: `sf api request rest --method POST --body @extract_output.json /services/data/v68.0/omnistudio/dataraptor/RLMQuoteProposalTransform --target-org dev-scratch`
- Full pipeline: `docgen_template_generate.py`, examples in [template-lifecycle-and-testing.md](template-lifecycle-and-testing.md)

---

## Token Reference

| Token Type | Syntax | Example | Transform Output |
|-----------|--------|---------|-----------------|
| Scalar | `{{Name}}` | `{{InvoiceNumber}}` | `"InvoiceNumber": "INV-001"` |
| Repeating section | `{{#List}}...{{/List}}` | `{{#InvoiceLines}}{{ProductName}}{{/InvoiceLines}}` | `"InvoiceLines": [{...}, ...]` |
| Section as conditional (truthy gate) | `{{#Field}}...{{/Field}}` | `{{#GrantType}}row content{{/GrantType}}` | Same token as a repeating section; see Section-as-conditional in [SKILL.md](../SKILL.md) Critical Rules |
| Condition (boolean) | `{{#IF_x}}...{{/IF_x}}` | `{{#IF_has_discount}}...{{/IF_has_discount}}` | `"IF_has_discount": true` (Boolean only) |
| Inverse condition | `{{^IF_x}}...{{/IF_x}}` | `{{^IF_no_discount}}...{{/IF_no_discount}}` | Shows when value is `false`; hidden when `true` |
| Image | `{{IMG_name}}` | `{{IMG_CompanyLogo}}` | `{"src": "069...", "width": "200", "height": "80"}` (see `dynamic-images.md`) |
| Hyperlink | `{{HYP_name}}` | `{{HYP_PaymentLink}}` | `{"url": "https://...", "text": "label"}` |
| Rich text | `{{RTB_name}}` | `{{RTB_TermsContent}}` | HTML string: `"<b>Bold</b> <a href='...'>link</a>"` |

### Dynamic Content Token Notes

**RTB_ (Rich Text)** — **Confirmed working.** Pass an HTML string directly.
Supports `<b>`, `<i>`, `<ul>/<li>`, `<a href>` (renders clickable links),
and inline images. Best option for hyperlinks (renders with formatting).
- **Limitation:** RTB tokens must NOT be placed within a paragraph (causes
  generation failure). Place them as standalone blocks.
- **Limitation:** Bullets in template surrounding RTB tokens are not supported.
- A rich text (HTML) field passed through the Transform to an `RTB_` token renders as formatted text: `<b>` and
  `<i>` become bold and italic runs and `<li>` becomes a bulleted paragraph. The same field passed to a plain
  `{{token}}` prints the escaped tags (`&lt;p&gt;Hello &lt;b&gt;...`). A plain text field also renders through `RTB_`.
  The RTB token was a standalone paragraph in the template.
  [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]

**IMG_ (Dynamic Images)** — **Confirmed working** with specific requirements:
- `src`: ContentDocument ID (`069` prefix) — **required**
- `width`: pixel string — **required**
- `height`: pixel string — **required**
- Image must be in a Content Library accessible to the Integration User
- See `dynamic-images.md` for full verified contract

**HYP_ (Hyperlinks)** — **Confirmed working.** Requires:
- Field name must be `"url"` (NOT `"src"`) — using `src` causes the "URL is invalid" error
- Template token must be **plain text** — do NOT format as a Word hyperlink (Cmd+K / Ctrl+K)
- `"text"` is optional — if omitted, the URL itself is displayed as the link text
- Alternative: RTB_ with `<a>` tags also works and offers richer formatting control

**IF_ (Conditions)** — Must receive **Boolean values only** (`true`/`false`).
Strings and numbers always evaluate as `true`, causing unexpected rendering.
Use `IF(expression, true, false)` formula in the Transform.

### Page Break and Token Spacing Guidelines

- **DO NOT** place page breaks directly before `{{#IF_` or `{{#Section}}` start
  tokens — creates blank pages when condition is false or section is empty.
- **DO NOT** place page breaks directly after `{{/IF_` or `{{/Section}}` end
  tokens — same blank page issue.
- **DO** place page breaks **between** sections, not adjacent to token markers.
- **Remove empty lines between adjacent conditional tokens** — the engine
  interprets whitespace between tokens as content, creating blank pages.

### Repeating Sections in Tables

Place `{{#SectionName}}` in the first cell of the data row and
`{{/SectionName}}` in the last cell. The engine duplicates the entire row for
each array element:

```
| Product                         | Qty          | Amount                        |
| {{#InvoiceLines}}{{ProductName}}| {{Quantity}} | {{Subtotal}}{{/InvoiceLines}} |
```

### Clause tokens (Document Clause Library)

[Measured: 2026-12-16, 264.15.x (USA1016), ent-r1 harness build]

- A clause token in the .docx resolves only when the generation runs server-side through a
  `DocumentGenerationProcess` with `DocGenApiVersionType` **Advanced**. With Basic or the field
  unset (it defaults to Basic) the token prints `[object Object]`.
- The template needs its `DocumentTemplateToken` rows (the clause tokens, `CL_` rows). A bare record
  insert writes none. Save the token list through the designer or a Connect `document-templates`
  PATCH with `tokenList`; this also sets the template's internal has-clause-token flag. Until then an
  Advanced run leaves the clause tokens blank while ordinary tokens fill.
- Format: `{{CL_<ClauseSetName>_<ClauseName>_<language>}}` for the latest active version, with `_v<N>` added to
  pin one. Copy it from the clause's read-only Latest Clause Template Identifier or Clause Template
  Version Identifier field; an altered token renders blank [Help:
  `ind.sf_contracts_document_clause_and_document_templates_tokens`].
- Limits: templates up to 25 MB, and no large file storage (LFS) templates [Help:
  `ind.sf_contracts_considerations_tokens_contract_authoring_and_document_generation`]. A clause can't
  contain another clause token [Help: `ind.sf_contracts_limitations_for_clause_and_content_tokens`].
- A latest token follows the newly activated clause version; a version-pinned token (`_v1`) keeps the
  old text. A misspelled token renders blank (empty line at Basic) with no design-time error.
- A clause whose text holds `{{Token}}` placeholders needs one content-token record per token to
  activate; activation is refused with "Tokens found in clause content but have no matching token
  records: ...". Help caps content tokens at 10 per clause and 100 unique clause tokens per template
  (not tested). A clause holding a merge token is rejected as a quote term on 264.
- Quote Special Terms (the clause library on a quote) needs the Quote Special Terms related list on
  the Quote layout; the Foundations Quote layouts do not carry it, so add it.

### Dynamic table columns on 266 (`DTAB_`)

[Platform behaviour, traced: 266 only, `@since 266`; not measured, not present on 264]. A `{{#DTAB_<name>}}`
table takes its columns from the data: a `header[]` array, and per-row `cells` keyed by the header
`key`. A column left out of `header[]` is not rendered. Apex is needed to build that JSON (Custom Class,
`FUNCTION()` in a Transform, a Context Service plug-in, or a direct payload; an Integration Procedure
is not one). Server-side .docx only; not .pptx or managed-package generation. The first (label) column
cannot be hidden. On 264, hide an optional column with alternate tables toggled by `IF_` booleans.
