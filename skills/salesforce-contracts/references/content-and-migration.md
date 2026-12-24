# CLM Content and Migration

Read current-release Help articles for authoring steps and the dedicated
Salesforce Contracts guide for CLM object/API details. For Release 264, start
with the [Clause Library overview](../../../docs/salesforce/264/help/articles/ind.sf_contracts_document_clause.htm.md),
the [`clm_developer_guide` index](../../../docs/salesforce/264/dev-guide-contracts/index.md),
and its [DocumentClause object](../../../docs/salesforce/264/dev-guide-contracts/articles/sforce-api-objects-documentclause.md)
and [DocumentTemplate object](../../../docs/salesforce/264/dev-guide-contracts/articles/sforce-api-objects-documenttemplate.md)
pages.

The Release 264 clause migration walkthrough and validation constraints are in
the separate Revenue Management Developer Guide deliverable:
[Clause Migration Considerations](../../../docs/salesforce/264/dev-guide/articles/deployment-contracts-clause-migration.md)
and [Clause Validations and Migration Constraints](../../../docs/salesforce/264/dev-guide/articles/deployment-contracts-clause-validation-migration-constraints.md).
Keep those corpora distinct. The 264 captures of these two pages omit the
preview-release caveat of the earlier capture; still check current
Salesforce availability and release guidance before applying them.

## Clause library

The library has three configuration/content levels: clause category
configuration, document clause set, and document clause. Verify names,
language, version, status, main/alternate hierarchy, and file/content references
before building a plan. Do not treat a clause as ordinary mutable text:

- New clauses are created in Draft; imports also require Draft status.
- Active and Archived clause changes are constrained. Check the release guide's
  exact status and version rules before proposing an update.
- A clause set must exist before its clauses. Preserve the one-main-clause and
  alternate-clause constraints documented for the target release.
- Salesforce's migration sequence is category configuration, clause set, clause,
  then clause content token. Category configuration is deployed as metadata;
  clause sets, clause records and clause content tokens are data. Each content
  token belongs to a parent clause (DocumentClause), so migrate tokens after
  their parents and resolve the clause references to target-org IDs first.
- Microsoft 365 template migration resolves clause references by clause-set
  name, clause name, version, and language rather than carrying source record
  IDs. Ensure exact matching target records exist before migrating templates.
  If a clause contains clause content tokens, those tokens must also exist in
  the target org, and template migration stops when a clause or token is missing.
- Keep source and target clause data stable between clause export and template
  migration. Follow the release-matched migration guide if the docs change.

### Where clauses show up after authoring

- **Associated Clauses on a contract version.** After a Microsoft 365 document is checked in, the Associated
  Clauses window lists all clauses tied to the version. Each row shows its source: Marked Clause, Contracts AI
  or Clause Library [Help: `ind.sf_contracts_view_associated_clauses_`]. Whether clauses a template inserts
  through Clause Library tokens are listed there is [Open: build a template with only Clause Library tokens,
  generate, check out and in, and read Associated Clauses; repeat after inserting one clause during
  check-out.]
- **Quote special terms.** Reps search the Document Clause Library and add an active clause to a quote as a
  Quote Special Term. Only active clauses with placeholder tokens or no tokens can be added
  [Help: `ind.qocal_add_a_special_term_to_a_quote`]. The same clause cannot be added twice to
  one quote. A rich-text clause, with default values and HTML tags, is capped at 131,000 characters. The quote
  document shows the terms through a template with repeating tokens mapped to them
  [Help: `ind.qocal_add_a_special_term_to_a_quote`].

### Quote clauses (Special Terms) setup

[Measured: 2026-12-15 to 2026-12-16, 264.15.3, ent-r1 harness build]
- A QuoteClause needs a DocumentClauseId and is unique per quote.
- One main clause per clause set per language, so each clause that must appear separately needs its own set.
- A clause category configuration must exist for the clause's category.
- A rep needs the Clause User permission set, the Clause Management User license, and Read sharing on the clauses
  and sets.
- Editing clause content on the quote: open the QuoteClause edit form by URL (`/edit`).


### Contracts AI Risk Analysis

Contracts AI Risk Analysis is a Word add-in redline review; it does not review supplier PDFs.
[Help: release 264 Contracts AI guide, checked 2026-12-16]

### Clause lifecycle writes

[Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]
- Insert every `DocumentClause` as `Draft`. Inserting `Active` fails with "You can only create a clause in a
  draft status."
- `DocumentClauseSet.Status` is not createable or updatable (Apex `s.Status` does not compile; a dynamic `put`
  fails with "Field Status is not editable"). A new set is `Draft` and becomes `Active` by itself when its first
  clause is activated. A set never needs to be put back to `Draft`.
- Insert and activation can run in one transaction, including into an already-`Active` set.
- To add a clause to an `Active` set, insert it as `Draft` and activate it. The set stays `Active`.
- An `Active` clause cannot be edited ("Clauses with an active status can't be edited. To edit it, change the
  clause status to draft."), and while a Draft version exists, setting it back to Draft fails with "Only one
  active and one draft status are allowed per clause version." Changed wording goes in a new version of the same
  clause: Create New Version on an `Active` clause makes a `Draft` version, and activating it archives the previous
  version [Help: `ind.sf_contracts_create_document_clause_version`]. An `Active` clause can also be set back to
  `Draft` with no other field changed [Dev guide: deployment-contracts-clause-validation-migration-constraints]. Prefer the version route: a
  different clause (a new record) loses the lineage and breaks `LatestClauseTemplateIdentifier` references. The
  validation page blocks inserting a clause while a Draft version of it exists, so edit that Draft version instead
  [Dev guide: deployment-contracts-clause-validation-migration-constraints].
- `ClauseCatgConfiguration` metadata with a `<language>` element fails to deploy ("Element ... language invalid
  at this location"). Omit it. After the deploy the set `Category` picklist holds the category's record Id.
- `DocumentClauseContentToken.TokenType` is `Merge` or `Placeholder`. An `Active` clause with a `Merge` token has
  `IsEligibleForTerms = false`; an `Active` clause with a `Placeholder` token, or with no token, has
  `IsEligibleForTerms = true`. `IsEligibleForTerms` is read-only. Activation fails when a content `{{token}}` has no
  token record ("Tokens found in clause content but have no matching token records") or a token record is not
  used in the content.
- An autolaunched flow at API 68.0 can run Get Records and Create Records on `QuoteClause` (Create needs `Name` and
  `ClauseContent` as well as `QuoteId` and `DocumentClauseId`); no Apex wrapper is required.
- Read back each clause write. `SELECT Id, Name, Status, Version, Language, IsAlternateClause, IsEligibleForTerms,
  Content, DocumentClauseSet.Name, DocumentClauseSet.Status FROM DocumentClause WHERE DocumentClauseSetId = '<id>'`:
  `Status` is what the write set (`Draft` after a Draft insert, `Active` after activation; the set is `Active` once a
  clause in it is), `Content` equals the text written, and `IsEligibleForTerms` follows its token type.
  `SELECT Id, Name, TokenType, DefaultValue, DocumentClauseId FROM DocumentClauseContentToken WHERE DocumentClauseId = '<id>'`
  returns one row per content token whose `Name` and `DefaultValue` equal what was written.
  `SELECT Id, Name, ClauseContent, QuoteId, DocumentClauseId FROM QuoteClause WHERE QuoteId = '<id>'` returns one row
  per clause on the quote with the `Name` and `ClauseContent` written. After a category deploy,
  `SELECT DeveloperName, MasterLabel, UsageType FROM ClauseCatgConfiguration` shows the category.
- `QuoteClause`'s content field is `ClauseContent` in the org describe (`DocumentClause`'s is `Content`); the 264
  dev-guide `QuoteClause` page names it `Content`. The describe wins.
- [Observed once, cause not isolated] Creating a `Placeholder` token in Apex returned `UNKNOWN_EXCEPTION`, and the
  token record existed afterwards (the REST insert, `sf data create record`, reports success). Query
  `DocumentClauseContentToken` for the token before retrying, or the retry duplicates it.

## Data True-Up

Data True-Up (DT) compares token values in a generated contract document with the record and updates either
side [Help: `ind.sf_contracts_datatrueup_overview`]. Tokens can read related records one level deep [Help:
`ind.sf_contracts_datatrueup_nestedtokens`] and line items [Help: `ind.sf_contracts_datatrueup_lineitems`]. DT
values are locked and can be edited only through Edit Value in the Microsoft 365 add-in. Reviewers must accept
or reject existing document changes before updating a value, and a locked field cannot be edited in the Edit
Value window; the copy option syncs the record value instead [Help:
`ind.sf_contracts_datatrueup_limitations`]. A section lock is the setting that stops users without access from
editing or deleting a section and the marked or standard clauses in it [Help:
`ind.sf_contracts_lock_section`]. A user the section lock excludes cannot open Edit Value on a DT token in
that section; fetching values is not gated [Platform behaviour, traced]. The profiles selected in the lock
keep edit access to the section, and a contract author with DocGen Designer can unlock and edit a section
locked for their profile during authoring [Help: `ind.sf_contracts_lock_section`]. [Open: the Help requires
pending changes to be accepted or rejected first; what the add-in does if a DT value is updated with a tracked
change left pending (refuses, or discards it); try it in a document.]

## Document templates

Confirm the template-generation mechanism before editing: Salesforce Contracts
Microsoft Word templates, Design Document Templates, and this repository's
DocumentTemplate/ODT generation each have different tooling and metadata. Do not
apply ODT token or metadata instructions to Microsoft 365 CLM templates without
evidence that the target template uses that mechanism.

For repo-managed document generation, use `document-generation` for `.docx`
assets and the DocumentTemplate lifecycle, and `odt-authoring` for Extract and
Transform definitions. Check template status/version, related ContentDocument,
tokens, record access, and the source context before generation. For Microsoft
365 integration, use the applicable Salesforce Help setup and migration articles
for Azure, SharePoint, Named Credentials, external document storage, and the Word
add-in.

## Migration checklist

1. Inventory source/target release, enabled feature, org-specific configuration,
   clause sets, clauses, templates, files, and integration requirements.
2. Compare fields and relationships using target-org describes; don't assume IDs
   or field-level schema align across orgs/releases.
3. Migrate clause category configuration, then sets, then clauses, then clause
   content tokens (after their parent clauses). Preserve
   versions, languages, status rules, hierarchy, and content/file access.
4. Verify clause identity attributes used by the target template before moving
   template data. Resolve missing or mismatched clauses before template migration.
5. Migrate and validate templates and related files using the template's actual
   mechanism. Generate a representative document in a sandbox and inspect output.
6. Report what was verified and what still needs a live-org or business-owner
   check. Do not migrate sensitive contract text into the public repository.
