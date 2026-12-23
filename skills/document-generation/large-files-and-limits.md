# Document Generation — Limits, Large Files, Large Quotes and Package Templates

Read this when sizing a document generation design, when an output is over 10 MB or needs a table of
contents, when a quote has thousands of lines, or when an org still has document templates from a managed
package. The facts are from the 264 Help and developer guide; none of them was measured on an org.

## Volume and file size limits

[Help: `ind.sf_docgen_hourly_and_daily_org_limits_eight`]

| Generation | Limit per org | File size |
|---|---|---|
| Standard (Omniscript single request or Apex) | 2,500 documents per hour | up to 10 MB per PDF |
| Batch | 2,500 documents per hour for files under 1 MB; larger files lower the rate | up to 10 MB per PDF |
| Large file size (PDF, DOCX or PPTX) | 50 documents per hour | 10 MB to 200 MB |
| Any, in a sandbox | 300 documents per hour and 7,200 per day | as above |

- License for large file size generation: Help says Revenue Cloud Advanced *and* Revenue Events Starter on the limits
  page, and one *or* the other on the comparison page [Help: `ind.sf_docgen_hourly_and_daily_org_limits_eight`,
  `ind.sf_docgen_comparison_managed_packages_five`]. For the routing field below, the developer guide also names Revenue
  Cloud Billing [Dev guide: `sforce-api-objects-documentgenerationprocess`]. Confirm it on the target org.
- Requests over an hourly or daily limit are blocked, not lost: they stay on the Document Generation
  Processes page and can be retried [Help: `ind.sf_docgen_metering_and_throttling`].

## Large file routing

`DocumentGenerationProcess.ShouldUseLargeFileSizeProc` sends a request to the large file service when `true`.
The default `false` keeps the standard, size-based routing. API 67.0 and later [Dev guide:
`sforce-api-objects-documentgenerationprocess`]. The document generation Lightning component has the same switch,
*Use Large File Size Processing* [Help: `ind.sf_docgen_reference_gendoc_lwc`]. Set it when the output is expected to pass 10 MB, and plan for
50 per hour. [Open: generate one output over 10 MB with the field `false` and again with it `true`; read `Status`
and `ResponseText` for both]

## Table of contents

- `DocumentGenerationProcess.IsTocUpdateRequired` updates the table of contents of the generated document. The
  default is `false`, it is supported only for documents up to 25 MB, and it needs API 67.0 or later [Dev guide:
  `sforce-api-objects-documentgenerationprocess`]. So a document in the upper part of the large file range
  can't have its table of contents updated this way.
- The document generation Lightning component has the same option, *Update Table of Contents*, default False, with
  the same 25 MB limit [Help: `ind.sf_docgen_reference_gendoc_lwc`].
- For contract documents the switch is the contract type config setting *Is ToC Update Required*, default No [Help:
  `ind.sf_contracts_contract_type_config_settings`].
- Data True-Up (`DT_`) tokens aren't supported inside a table of contents [Help:
  `ind.sf_contracts_datatrueup_limitations`].

## Large quotes

- CLM Document Generation supports quotes with up to 15,000 lines, 1,000 bundles and 5 levels of nested grouping,
  with a Revenue Cloud Growth or Revenue Cloud Advanced license [Help:
  `release-notes.rn_large_txn_generate_documents_for_quotes_with_15_000`]. Another 264 release note names Revenue Cloud
  Advanced only [Help: `release-notes.rn_transaction_management_docgen_clm`], so confirm Growth on the target org.
- Add the Document Generation quick action to the Quote layout. The PDF lands in the quote's Quote PDFs related
  list [Help: same page, `ind.qocal_generate_a_quote_document_with_clm_document_generation`].
- Document Builder, another quote option, supports only groups that aren't nested [Help:
  `ind.qocal_choose_a_document_generation_option`].
- The Lightning component's *Context Token Processing Type* has a `Large` value for high volumes of token data across
  many records; the default is `Regular` [Help: `ind.sf_docgen_reference_gendoc_lwc`].
- The line ceiling and the file size tiers are separate limits: check both for a long quote.
- [Open: Help gives no number above 15,000 quote lines, and none for documents generated from a contract record.]

## Managed package templates beside core templates

Core's designer is *Design Document Templates*. Which package combinations can move to it [Help:
`ind.sf_contracts_support_for_designer_in_core_and_ss_document_generation`]:

| Installed | Move to the core designer | What generates server-side |
|---|---|---|
| Omnistudio Standard, no package | Supported | Core templates |
| Omnistudio Standard and the INS or CME package | Supported | Package templates and core templates |
| Omnistudio Standard and the Omnistudio package | Supported | Package templates and core templates; client-side generation also works |
| Omnistudio for Vlocity and the INS or CME package | Not supported | Package templates only |
| Omnistudio Standard with the INS or CME package and the Omnistudio package side by side | Not supported; Help advises against it | Not stated |

- Where the move is supported, existing package templates keep generating, so templates can move one at a time [inferred].
- The Help snapshot describes no tool that converts a package template to a core template; plan to rebuild each one
  in the core designer [inferred]. Export and import moves templates between orgs through a managed package and needs
  the DocGen Designer permission set; it is not a converter [Help:
  `ind.sf_contracts_import_and_export_document_templates_between_salesforce_orgs`].
- When moving Microsoft 365 templates between orgs, first move the clauses, clause versions and profiles they refer to;
  a clause missing in the target org stops the move [Help: `ind.sf_contracts_migrate_ms_templates`].
