# Docgen Script Structure

This directory holds the **template operations** (`docgen_template_*`): `.docx` template build and token
work, DocumentTemplate lifecycle management, and end-to-end generation. The ODT scripts (`docgen_odt_*`) are in the
`document-generation` skill: [toolkit-scripts.md](../../skills/document-generation/references/toolkit-scripts.md).

## Canonical entrypoints

### Template

- `docgen_template_build.py`
- `docgen_template_extract_tokens.py`
- `docgen_template_manage.py`
- `docgen_template_generate.py`

All command logic now lives directly in the canonical entrypoints above
(no wrapper/import indirection).

## Representative Output

Typical successful output patterns:

- `docgen_template_manage.py status ...`:
  - `Template: RLM_QuoteProposal (Status: Active)`
  - `ContentDocument: 069XXXXXXXXXXXXAAA`
- `docgen_template_generate.py`:
  - `DGP Id: a3eXXXXXXXXXXXXAAA`
  - `Status: Completed`
  - `ContentVersion: 068XXXXXXXXXXXXAAA`
  - `--dry-run` prints the DGP payload without creating a process.
