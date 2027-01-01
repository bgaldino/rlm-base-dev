# Document Generation Setup

This document covers the automated setup of Salesforce Revenue Cloud Document Generation (DocGen) in RLM environments, including both OmniDataTransform and Context Service template approaches, deployment quirks, and the post-deploy binary fix.

> **Working with a coding agent?** Use the [document-generation](../../skills/document-generation/SKILL.md) skill. Each skill's "Needs" line says what its
> steps ask of your setup, and [setup-tiers](../../skills/setup-tiers/SKILL.md) checks what
> yours has.

The CumulusCI tasks on this page need a clone with the build toolchain (`build`).

---

## Overview

Document Generation allows Quote and Invoice PDFs to be generated from Word `.docx` templates. The system supports two token-mapping approaches:

| Approach | Task Class | Template | Token Population |
|---|---|---|---|
| OmniDataTransform | `RLMQuoteExtractBasic` + `RLMQuoteTransformBasic` | `RLM_QuoteProposal` | OmniStudio DataRaptor extract + transform |
| Context Service | `RLM_QuoteDocGenContext` | `RLM_QuoteProposal_CS` | Context Service connect API |
| Invoice (Server-Side) | `BillingDocumentGenerationGetInvoiceDetails` | `RLM_InvoiceTemplate` | OmniDataTransform (billing-managed) |

The repository also ships a fourth template, `RLM_Sales_Proposal_Document` (OmniDataTransform pair `RLMQuoteProposalExtract` / `RLMQuoteProposalTransform`, usage type `Revenue_Lifecycle_Management`; `unpackaged/post_docgen/documentTemplates/RLM_Sales_Proposal_Document_1.dt-meta.xml`). It has no seller tokens and is not described further here.

Both Quote templates above use the same Quick Action (`Quote.RLM_Create_Proposal`) and flow (`RLM_Quote_Doc_Gen_wAttachments`). The user picks the desired template from the flow's template selector.

With the `mfg_docgen` flag on, `prepare_manufacturing` adds two templates for the manufacturing demo, `RLM_MFG_Sales_Proposal_Document`, whose usage type that flow lists, and `RLM_MFG_Price_Contract`, whose usage type it does not: see [their README](../../unpackaged/post_manufacturing_docgen/README.md) and the [runbook](manufacturing-documents-runbook.md).

---

## Deployment Flow: `prepare_docgen`

```
1.  create_docgen_library            → Creates "Docgen Document Template Library" ContentWorkspace and
                                        gives runtime users read-only access to it (see below)
2.  enable_document_builder_toggle   → Enables Document Builder, Design Document Templates
                                        and Document Templates Export in the browser
3.  deploy_docgen_seller_fields      → Pre-deploys Quote formula fields (RLM_Seller_*__c,
                                        RLM_Account_Name__c, RLM_Sales_Rep_Name__c) before ODTs
4.  deploy_docgen_qli_fields         → Pre-deploys QuoteLineItem.RLM_ProductName__c before ODTs
5.  deploy_docgen_odt_seed           → Seeds minimal ODT stubs to work around fresh-org INSERT bug
6.  deploy_post_docgen               → Deploys all metadata under unpackaged/post_docgen/
7.  activate_docgen_templates        → Activates the latest version of each RLM_ template (Apex)
8.  fix_document_template_binaries   → Uploads correct DOCX binary to each template (see below)
9.  apply_context_docgen             → Creates RLM_QuoteDocGenContext via Context Service API
10. assign_permission_sets           → Grants read access to formula fields (RLM_DocGen permset)
```

All steps are gated by `project_config.project__custom__docgen`.

**Steps 3–5** exist to work around two Salesforce platform bugs on fresh orgs: the ODT deploy validates that formula fields referenced in `inputFieldName` exist at INSERT time (steps 3–4 pre-deploy them), and the platform rejects ODT INSERT when those fields are present (`-692085439`), requiring stub records to exist so the full deploy runs as UPDATE (step 5). All three steps are idempotent.

---

## Template Library Access

Document generation reads the template's file, a ContentVersion in the `DocgenDocumentTemplateLibrary` library, **as the user who generates**. Library files are visible only to library members, and the build admin who creates the library is its only member. Without more, every other user's generation fails, for every template in the library: the Create Proposal flow shows "The document generation process ended with status Failure." and the user's `DocumentGenerationProcess.ResponseText` reads:

```
Could not generate document: Could not Enqueue to Kafka for Generate And Convert. The contentVersion with ID : {0} is either deleted/non-existent or the user does not have access to it.
```

Salesforce Help ("Create a Document Template Library", `docs/salesforce/264/help/articles/ind.sf_contracts_create_and_add_users_to_document_template_library.htm.md`) says to add the users as library members, or grant access to a group and add the users to the group. `create_docgen_library` (`scripts/apex/createDocgenTemplateLibrary.apex`) does the group form, each part find-or-create:

| Record | Value |
|---|---|
| Library | `DocgenDocumentTemplateLibrary` (ContentWorkspace) |
| Library permission | `RLM DocGen Template Viewer` (ContentWorkspacePermission, every permission flag off) |
| Public group | `RLM_DocGen_Template_Users`, seeded with **All Internal Users** while it has no members |
| Library member | the group, with that permission |

Why this shape:

- **A library takes only users and public groups as members.** Adding All Internal Users directly is refused ("You can only add individual users or public groups as library members"), so the public group carries it.
- **All internal users, through `RLM DocGen Template Viewer`: a library permission with every permission flag off.** Everyone who generates a document must read its template, and templates hold no record data. What a member can do was measured on 264 (2026-11-26): the sales rep persona read every template file in the library and generated quote documents as itself, and its attempt to add a new version of a library file was refused (`INSUFFICIENT_ACCESS_ON_CROSS_REFERENCE_ENTITY`). No per-user Salesforce CRM Content User permission is needed: the sales rep persona does not have it (`UserPermissionsSFContentUser` false) and generated, and a Standard User without it read the template's versions through the group (check-only test, 264, 2026-11-26). The membership grants nothing beyond the library: generating also needs create access on `DocumentGenerationProcess` and access to the record.
- **Members also need Access Libraries.** Reading a library file takes the **Access Libraries** user permission (`ContentWorkspaces`) as well as membership (measured on 264 for the `DefaultInvoiceTemplate` file, evidence in `docs/references/revenue-cloud-permissions.md` → *Billing personas and invoice documents*). The Standard User profile and the RLM persona profiles have it; Minimum Access does not. Users of the `RLM_Billing_Admin` and `RLM_Billing_Operations` groups get it from `RLM_BillingInvoiceDocuments` (see [Invoice Documents for Billing Personas](#invoice-documents-for-billing-personas)); give it to any user whose profile and sets lack it.
- **One membership covers the templates in the library.** On a fresh 264 build (`DocumentTemplateContentDoc`, measured 2026-11-26), 12 of the 13 DocumentTemplates have their file in this library: the four `RLM_` templates from `unpackaged/post_docgen/documentTemplates/`, the billing templates (`DefaultInvoiceTemplate`, `DefaultInvoicePreviewTemplate`, `DefaultAccStmtTemplate` and their `sample*` sources) and the collections notices (`FinalDebtRecoveryNoticeAndLegalWarning`, `OverdueAccountCollectionNotice`). The rep read all of them. New versions of a template file need nothing more: the rep read the second version of each template file. Salesforce Help says the library stores the document templates you create, so templates made later in the designer should land there too `[inferred: not measured]`.
- **The exception is `Order_Form`.** The platform creates it, inactive, when the org is created, before this library exists, and its file has no library (the rep cannot read it). To offer it to users, move its file into the library first.

Measured on 264 scratch orgs (2026-11-26): a run where nothing existed yet created the library, the permission, the group, the group's All Internal Users member and the library membership in one transaction, with no mixed-DML error, and a rerun changed nothing (each step logs "already exists" or "left as is"). On an org where the library already existed (created by the build admin), the same run created the other four.

**Who can rerun it.** A library is visible only to its members, directly or through a group, and that holds for a System Administrator too. Measured on 264 in a check-only test run as a newly created System Administrator: while `RLM_DocGen_Template_Users` (All Internal Users) is a member of the library, that admin finds the library, the permission, the group and the group's membership, so a rerun by any internal admin inserts nothing; with the group taken out of the library (inside the test, rolled back), the same admin finds no library, with or without sharing, and creating one with the same unique name fails with `DUPLICATE_VALUE` ("Another library already has this name."). So the first run must be made by a member of the library, normally the admin who creates it. If someone else created it, the step stops with a message naming the running user: add that user as a Library Administrator (Salesforce Classic, Libraries, `/sfc/#workspaces`) and run it again. A library's name and its unique name must each be unique, and a clash on either fails the same way (`DUPLICATE_VALUE`, "Another library already has this name.", no field named; measured on 264 for the name alone, the unique name alone and both). So when the insert clashes, the step looks for a library it can see with the name "Docgen Document Template Library": if there is one, it reports that library's unique name and asks to set it to `DocgenDocumentTemplateLibrary` or rename the library, and adds that if the unique name turns out to be taken, a library the user cannot see holds it (a member of that one adds the user, or it is renamed); if not, the clashing library is one the running user cannot see, and the message covers both cases (join it, or rename it or set its unique name).

Editions: the `docgen` flag is on by default and neither the `pde` nor the `trial` flag turns it off (the PDE profiles that `build_pde_dev_r1.sh` builds override only `pde` and `billing_ui`), so `create_docgen_library` also runs on Partner Development Environment and trial builds. It was measured on 264 scratch orgs, and the step also passed in a build with `pde` on from the `dev-r1` shape [Measured: 2026-12-24, 264 (USA1016), dev-r1 harness build; the library was not read back there]. A run on an org from the `tfid-pde` snapshot (its build stops before this step) or on a trial org is not recorded `[not measured]`. Unlike the earlier version of the script, which logged errors and carried on, this one fails the step on any error, so a problem on those editions stops the build instead of leaving a library only the admin can read.

To narrow access, replace the group's members (for example with specific users or roles). A rerun leaves a group that has members, and an existing library membership, as they are. A rerun also **restores access an admin took away** in either of the other two ways: running `create_docgen_library` again (alone, or through `prepare_docgen` or `prepare_rlm_org`) re-seeds All Internal Users into an empty group and re-adds the group's library membership if it was removed. So to revoke access durably, replace the group's members rather than emptying the group or removing it from the library, or do not rerun the step on that org. After narrowing, whoever reruns the step (alone, or through `prepare_docgen` or `prepare_rlm_org`) must still be a library member, directly or by staying in the group: a library is invisible to anyone else, System Administrators included, so the rerun cannot find it, its insert clashes with `DUPLICATE_VALUE`, and the step stops the build (see Who can rerun it). Otherwise skip the step on that org. On an org built before this fix, run `cci task run create_docgen_library --org <alias>` once.

Partner (community) users are not internal users, so the seed does not cover them. Whether partner users generate documents through this flow, and whether adding them to the group is then enough, was not checked `[inferred: not measured]`.

---

## Templates

### `RLM_QuoteProposal` — OmniDataTransform

- **Token mapping:** OmniDataTransform pair (`RLMQuoteExtractBasic` / `RLMQuoteTransformBasic`)
- **Meta file:** `unpackaged/post_docgen/documentTemplates/RLM_QuoteProposal_1.dt-meta.xml`
- **Binary:** `unpackaged/post_docgen/documentTemplates/RLM_QuoteProposal_1.dt`
- **Token list:** `AccountName`, `BillingStreet`, `BillingCity`, `BillingState`, `BillingPostalCode`, `SalesRep`, `QuoteNumber`, `CreatedDate`, `ExpirationDate`, `Line:ProductName`, `Line:Quantity`, `Line:ListPrice`, `Line:Discount`, `Line:NetUnitPrice`, `Line:NetTotalPrice` (including nested `CQL` and `CQL2` repeating sections), `GrandTotal`, `SellerCompanyName`, `SellerStreet`, `SellerCity`, `SellerState`, `SellerPostalCode`, `SellerPhone`, `SellerFax`, `SellerEmail`, `SellerWebsite`, `SellerCountry`

### `RLM_QuoteProposal_CS` — Context Service

- **Token mapping:** `RLM_QuoteDocGenContext` / `QuoteDocGenMapping` (Context Service)
- **Meta file:** `unpackaged/post_docgen/documentTemplates/RLM_QuoteProposal_CS_1.dt-meta.xml`
- **Binary:** `unpackaged/post_docgen/documentTemplates/RLM_QuoteProposal_CS_1.dt`
- **Token list:** the same rendered Quote/Line attributes as the OmniDataTransform version, populated via Context Service instead of DataRaptor. `SellerCompanyName` is mapped for parity but is not consumed by the current branded binary.

### `RLM_InvoiceTemplate` — Billing

- **Token mapping:** `BillingDocumentGenerationGetInvoiceDetails` (billing-managed OmniDataTransform)
- **Meta file:** `unpackaged/post_docgen/documentTemplates/RLM_InvoiceTemplate_1.dt-meta.xml`
- **Usage type:** `Invoice`

### Invoice Documents for Billing Personas

Billing generates invoice PDFs from the template chosen in Billing Settings (by default the platform's `DefaultInvoiceTemplate`), in a batch from an Invoice Batch Run (**Generate Invoice Documents**) or for one invoice (**Generate Invoice Document**). A user of the `RLM_Billing_Admin` or `RLM_Billing_Operations` persona group needs (measured on 264, evidence in `docs/references/revenue-cloud-permissions.md` → *Billing personas and invoice documents*):

- the **DocGen Designer** permission set license (`DocGenDesignerPsl`) with the **`DocGenUser`** and **`DocGenDesigner`** permission sets, **assigned next to the group** by an admin. `DocGenUser` alone does not allow the batch: the batch process record cannot be created without the **DocGen Designer** user permission, which `DocGenUser` lacks and `DocGenDesigner` carries. A persona kept on a minimal profile cannot start a batch anyway (see the Minimum Access limitation below); whether on-demand generation needs `DocGenDesigner` was not isolated. `DocGenDesigner` also grants create and edit on `DocumentTemplate` and `DocumentTemplateContentDoc` (template authoring), so the persona also gets that. It also carries Context Service Admin, which both managed billing role sets already have. The sets stay out of the groups because existing holders of the billing groups may lack the license, and a group gaining a set whose license a holder lacks fails to deploy;
- `RLM_BillingInvoiceDocuments`, which `RLM_Billing_Admin` and `RLM_Billing_Operations` include: Invoice Batch Run read with View All (the managed Billing Admin set has no access to the run), Access Libraries for the template file, and the reads the invoice data mappers make as the generating user: Product2 and UnitOfMeasure, and the Account billing address, shipping address and phone. Without those reads generation still reports Success, but the PDF is empty (template frame only) or has no addresses;
- membership of the template library, which `create_docgen_library` gives every internal user. That step runs under the `docgen` flag, the two groups under `personas`;
- the Lightning Experience User user permission and an app it can see: to use the UI buttons, a persona opens the Invoice Batch Run and Invoice records in Lightning from an app it can see (supplied in the live run, not isolated). The build's own sets in the billing groups grant neither, and the build creates no billing persona users, so the profile and any app set are the admin's step (the live run used a separate set); whether the managed Billing Admin and Billing Operations sets carry them was not checked.

**Even with the reads above, a persona's first invoice PDF can be empty, with Success status. The cause is not known.** A Standard User persona's PDF was the template frame only before any administrator had generated an invoice document on the build, and again after the Extract data mapper was edited. Each time it was complete after an administrator had generated one [Measured: 2026-11-30, 264 scratch org, Login As persona, on demand, UI button]. The workaround is in *Known Limitations* below, row "A user's first document from a data mapper template can be empty".

The managed **Omnistudio User** set (`OmniStudioExecution`), with its **OmniStudio** permission set license (`OmniStudioDesigner`), is not in the list above. Help gives it, together with DocGen User, as a permission needed to generate PDF documents [Help: ind.billing_setup_document_generation], so an admin with the license to spare assigns it next to the group. Two things were measured that Help does not say. Personas also got complete PDFs without it, in runs that did not control for the data mapper cache [Measured: 2026-11-26, 264, scratch, Login As persona, UI buttons; on demand on Minimum Access, batch on Standard User]. And it is not a general fix for the empty PDF. With it, the Standard User persona's PDF was complete right after an edit of the Extract data mapper [Measured: 2026-11-30, 264 scratch org, Login As persona, on demand, UI button]. For a sales rep on the quote data mappers, in requests through the API, it did not help [Measured: 2026-12-26, 264, Enterprise scratch build]. The set needs that license, so it cannot go in `RLM_BillingInvoiceDocuments`, and it stays out of the groups for the same reason as the DocGen sets. Measurements, and what is inferred, are in `docs/references/revenue-cloud-permissions.md` → *Billing personas and invoice documents*.

A live run as an `RLM_Billing_Admin` persona (Login As personas, UI buttons) found the empty-PDF gap those data reads close. The re-run with the shipped sets plus a test app-visibility set (app and tab visibility and Lightning Experience User only) was done: on-demand generation on a Minimum Access persona and batch generation on a Standard User persona both gave complete PDFs; those runs did not control for the data mapper cache (todo 556). `RLM_Billing_Operations` was not run live (headless checks only). **Batch generation does not start for a persona on the Minimum Access profile, even with the shipped sets plus that app-visibility set.** A later bisection (todo 513, measured on 264, 2026-11-30) added the user and object permissions Standard User has over Minimum Access, in sets and on a minimal custom profile, and none of them started it; the same user moved to the Standard User profile completed. Standard User is the only non-admin profile measured to work, but it also brings broad CRM permissions unrelated to invoicing (for example Export Reports, Mass Email, and Account and Contact create and edit). So it is not recommended for a billing persona: keep the persona on its minimal profile, where on-demand generation works and batch generation does not start; the cause is not isolated. On the same date, on a fresh default build's sample standalone invoices, a Standard User persona's PDFs, on demand and batch, were the template frame only, while an admin's on-demand PDF of a sibling invoice was complete. For the on-demand PDF, the cause was not standalone invoices: no admin had generated an invoice document on that build yet, and after an admin's run the same invoice's PDF was complete (todo 556). Omnistudio User was tested separately, after a mapper edit (see its row in `docs/references/revenue-cloud-permissions.md`). The batch PDFs, all generated before the first admin generation, are taken to be the same case `[inferred: batch not re-run]`; whether the persona's access matters for batch generation, whose files the admin user creates, was not measured.

The 264 developer guide (`docs/salesforce/264/dev-guide/articles/actions-obj-generate-batch-invoice-documents.md`, `connect-resources-invoice-batch-docgen.md`) names Billing Operations User or Billing Admin "along with the Docgen Designer and Docgen Designer Standard User permission sets". The org has no set by the second name; `DocGenUser` (label DocGen User) is the user set under the DocGen Designer license, so it is taken to be that set `[inferred: name mapping]`.

The full table, the measured platform messages and what is still unmeasured are in `docs/references/revenue-cloud-permissions.md` → *Billing personas and invoice documents*.

---

## Dynamic Seller Info

Both Quote Proposal templates (`RLM_QuoteProposal` and `RLM_QuoteProposal_CS`) include a document header with seller contact details. These values are now populated dynamically from the Quote Owner's associated Account record rather than being hardcoded.

### Token Source

| Token | Source | Formula Field |
|---|---|---|
| `AccountName` | `Quote.QuoteAccount.Name` | `RLM_Account_Name__c` |
| `SalesRep` | `Quote.Owner.FirstName + LastName` | `RLM_Sales_Rep_Name__c` |
| `SellerCompanyName` | `Quote.Owner.Account.Name` | `RLM_Seller_CompanyName__c` |
| `SellerStreet` | `Quote.Owner.Account.BillingStreet` |
| `SellerCity` | `Quote.Owner.Account.BillingCity` |
| `SellerState` | `Quote.Owner.Account.BillingState` |
| `SellerPostalCode` | `Quote.Owner.Account.BillingPostalCode` |
| `SellerPhone` | `Quote.Owner.Account.Phone` |
| `SellerFax` | `Quote.Owner.Account.Fax` |
| `SellerEmail` | `Quote.Owner.Email` (User record) |
| `SellerWebsite` | `Quote.Owner.Account.Website` |
| `SellerCountry` | `Quote.Owner.Account.BillingCountry` |

### Implementation

**ODT template (`RLM_QuoteProposal`):** The `RLMQuoteExtractBasic` ODT reads the 10 `RLM_Seller_*__c` formula fields directly from the Quote object (`Quote:RLM_Seller_*__c`). No new query sequences are required because formula fields are resolved at the platform level before the DataRaptor reads them. `RLMQuoteTransformBasic` passes the values through unchanged.

**CS template (`RLM_QuoteProposal_CS`):** The Context Service API does not support relationship traversal in `sObjectField`. Ten formula fields (`RLM_Seller_CompanyName__c` through `RLM_Seller_Country__c`) are deployed on the Quote object under `unpackaged/post_docgen/objects/Quote/fields/`. The `QuoteDocGenMapping` references these as direct `sObjectField` values, so no traversal is needed in the context plan.

The `RLM_DocGen` permission set (deployed in step 6 of `prepare_docgen`, assigned in step 10) grants `readable: true` on all 13 formula fields. Step 10 assigns it to the running user, and `prepare_personas` step 17 assigns it to the sales rep persona user when `personas` is on. Give it to anyone else who generates quote documents.

**Field access of the generating user.** The extract mappers of `RLM_QuoteProposal` and `RLM_Sales_Proposal_Document` read with the field access of the user who generates: a field that user cannot read comes out as an empty token, with no error (measured on 264). The sales rep persona set `RLM_QuantumBit_Sales_Representative` therefore grants read on `Quote.GrandTotal` and `QuoteLineItem.RLM_ProductName__c`, which the rep's `RLM_Sales_Representative` group does not. It does not grant the Quote formula fields, because they ship in `unpackaged/post_docgen` (the account name in `unpackaged/post_approvals` too) and the persona set also deploys with `docgen` off: the rep reads those through `RLM_DocGen`. When a mapper starts reading a new field, check that the rep can read it, and grant a field that ships only in `post_docgen` in `RLM_DocGen`.

### Address Format

The document header renders seller address as three lines:

```
{{SellerStreet}}
{{SellerCity}}, {{SellerState}}
{{SellerPostalCode}}, {{SellerCountry}}
```

### Partner vs. Internal Context

For users operating in a Partner Community context, `Owner.AccountId` resolves to their company's Account — seller fields populate from the partner Account.

For internal (non-portal) users, `Owner.AccountId` is null. The Account-based formula fields fall back to `$Organization.*` (the org's Company Information from Setup → Company Information), so generated documents always show valid seller data. Only `SellerWebsite` has no `$Organization` fallback (`$Organization.Website` is not a valid formula merge field) — it renders blank for internal users whose Account has no Website set. `SellerCountry` uses `$Organization.Country` as its fallback and is always populated.

The priority is: **Partner Account** → **`$Organization`** (Account fields) / **`Owner:User.Email`** (email, always populated).

> **Scratch org note:** Fresh scratch orgs have a blank `Organization` record (Name = org alias, all address/phone/fax fields null), so the `$Organization` fallback produces blank seller tokens on new scratch builds. If you need non-blank seller fields when generating documents as an internal (non-portal) user, populate the org's Company Information first — via **Setup → Company Information**, or anonymous Apex that updates the `Organization` record's Name/Phone/Fax/Street/City/State/PostalCode/Country.

### Logo

Template logos cannot be updated dynamically post-deploy because logo image bytes are embedded inside the DOCX ZIP binary. A `PatchDocumentTemplateLogos` CCI task is planned (see `tasks/rlm_docgen.py` TODO) to fetch the org's active BrandingSet logo and patch the template binaries automatically during `prepare_docgen`.

---

## Metadata API Batch-Deploy Binary Guard

### The Earlier Bug

In or before March 2026 (the task landed in commit 4566619a7, 2026-03-13; the release is not recorded and the cause was not isolated) [Repo: commit 4566619a7], when multiple `DocumentTemplate` records were deployed in a single Metadata API request, templates were left with the wrong binary, matching the first one processed (alphabetically `RLM_InvoiceTemplate`); the cause was not isolated. The repo's `RLM_QuoteProposal` and `RLM_QuoteProposal_CS` ContentDocuments then held invoice-template DOCX content, and generated documents rendered with invoice layout and tokens. The deploy succeeded and the templates activated, so the failure was silent.

[Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]
A single deploy of four throwaway templates, built from copies of the four shipped `.dt` files under other names (30542, 3908059, 3907383 and 44812 bytes), left each template with its own binary: the ContentVersion `Checksum` of each equals the MD5 of its source file. A two-template deploy with different binaries also kept each binary. The shipped `deploy_post_docgen` run on this org is below.

[Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]
`cci task run deploy_post_docgen` (without `fix_document_template_binaries`) completed on a harness-built org whose four shipped templates were already at version 1 and Active. It added no new version (see the Open note under *Idempotency*), and each template's latest ContentVersion `Checksum` equals the MD5 of its `.dt` file (30542, 3908059, 3907383 and 44812 bytes). Because the earlier build already ran the full flow and the redeploy added no version, this run does not isolate a fresh batch deploy; the four-template throwaway deploy above does.

The earlier bug's platform cause was never isolated: the repo's own `RLM_QuoteProposal_1.dt` was also once wrong (see "Why the `.dt` Binary in the Repo Matters").

### The Fix: `fix_document_template_binaries`

**Task:** `fix_document_template_binaries`
**Class:** `tasks.rlm_docgen.FixDocumentTemplateBinaries`

In `prepare_docgen` it runs after `activate_docgen_templates`. `prepare_manufacturing` runs it for its own templates before their activation, while they are in Draft: a wrong file put on a Draft template was replaced, and the document generated after the activation came from the right one [Measured: 2026-12-25, 264, scratch org]. This task:

1. Finds the `DocgenDocumentTemplateLibrary` ContentWorkspace
2. For each `.dt` file in `templates_dir`, by default `unpackaged/post_docgen/documentTemplates/` (excluding macOS temp files starting with `~`). If that folder is missing, or holds no `.dt` file, the task fails with `TaskOptionsError` naming the path, before it queries the org, because nothing would be checked:
   - Reads the template `<name>` from the corresponding `.dt-meta.xml`
   - Queries the most recently created ContentDocument in the library with that title
   - Queries the ContentDocument's latest `ContentVersion` and compares its `Checksum` with the MD5 of the `.dt` file
   - Creates a new `ContentVersion` uploading the `.dt` binary only when the checksums differ
3. After every file is handled, fails and lists each `.dt` it could not check: no `.dt-meta.xml`, no `<name>` in it, or no ContentDocument of that title in the library. The remaining templates are still processed first, so a failed run does not stop at the first one.

The `.dt` file format is a standard DOCX ZIP with embedded fonts. Uploading it as a ContentVersion makes each template's file the repo's binary, so the task guards against that earlier wrong-binary result; on 264.15.6 a deploy keeps each binary, so the task finds the checksums equal and uploads nothing (the four-template deploy above; the shipped `deploy_post_docgen` run did not isolate it).

### Idempotency

Running `deploy_post_docgen` → `activate_docgen_templates` → `fix_document_template_binaries` multiple times is safe:
- A deploy of a throwaway template adds a new DocumentTemplate version (v1, v2, … vN) every time, changed or not, through `sf project deploy start` and the CCI `deploy` task; the shipped `deploy_post_docgen` rerun on a harness-built org added none [Open: the condition that decides this for the four shipped templates was not isolated]. For the two manufacturing templates, an unchanged redeploy added none while version 1 was Active, and one Draft version each time once version 1 was Archived [Measured: 2026-12-25, 264, scratch org]
- `activate_docgen_templates` activates the highest version per template name
- `fix_document_template_binaries` uploads a repo `.dt` only when it differs from the latest ContentVersion of the latest ContentDocument with that title, so a rerun adds no file version when the binaries already match. [Measured: 2026-12-18, 264.15.6 (USA1016), ent-r1 harness build]: the four shipped templates (each at 2 ContentVersions from the earlier unconditional upload) ended at 2 after a run that reported "0 uploaded, 4 already matched"; for a template whose latest checksum differed, the first run created one version and the second created none.

### Why the `.dt` Binary in the Repo Matters

The `RLM_QuoteProposal_1.dt` file in the repo **must** be the correct Quote template DOCX (with embedded fonts, ~3.9MB). The repo originally contained the wrong binary (invoice content at the same size), requiring a manual fix after every deploy. The committed binary was sourced from the org's active template after a manual Document Builder correction.

---

## Context Service Template: `RLM_QuoteProposal_CS`

### Why Context Service

The Context Service approach decouples token population from OmniStudio DataRaptors. Instead of `extractOmniDataTransformName` + `mapperOmniDataTransformName`, the template uses a `ContextDefinition` (`RLM_QuoteDocGenContext`) and a `ContextMapping` (`QuoteDocGenMapping`) to supply field values at generation time.

### Context Definition: `RLM_QuoteDocGenContext`

**Deployed by:** `apply_context_docgen` (step 9 of `prepare_docgen`)
**Plan file:** `datasets/context_plans/DocGen/manifest.json`
**Task class:** `tasks.rlm_context_service.ManageContextDefinition`

#### Node Structure

```
RLM_QuoteDocGenContext
├── Quote  (root node)
│   ├── AccountName       STRING   INPUTOUTPUT
│   ├── BillingStreet     STRING   INPUTOUTPUT
│   ├── BillingCity       STRING   INPUTOUTPUT
│   ├── BillingState      STRING   INPUTOUTPUT
│   ├── BillingPostalCode STRING   INPUTOUTPUT
│   ├── SalesRep          STRING   INPUTOUTPUT
│   ├── QuoteNumber       STRING   INPUTOUTPUT
│   ├── CreatedDate       DATE     INPUTOUTPUT
│   ├── ExpirationDate    DATE     INPUTOUTPUT
│   ├── GrandTotal        CURRENCY INPUTOUTPUT
│   ├── SellerCompanyName STRING   INPUTOUTPUT
│   ├── SellerStreet      STRING   INPUTOUTPUT
│   ├── SellerCity        STRING   INPUTOUTPUT
│   ├── SellerState       STRING   INPUTOUTPUT
│   ├── SellerPostalCode  STRING   INPUTOUTPUT
│   ├── SellerPhone       STRING   INPUTOUTPUT
│   ├── SellerFax         STRING   INPUTOUTPUT
│   ├── SellerEmail       STRING   INPUTOUTPUT
│   ├── SellerWebsite     STRING   INPUTOUTPUT
│   └── SellerCountry     STRING   INPUTOUTPUT
└── Line (child of Quote)
    ├── ParentReference (auto-created relationship attribute)
    ├── ProductName   STRING   INPUTOUTPUT
    ├── Quantity      NUMBER   INPUTOUTPUT
    ├── ListPrice     CURRENCY INPUTOUTPUT
    ├── Discount      PERCENT  INPUTOUTPUT
    ├── NetUnitPrice  CURRENCY INPUTOUTPUT
    └── NetTotalPrice CURRENCY INPUTOUTPUT
```

#### Mapping: `QuoteDocGenMapping` (default)

| Context Node | Attribute | SObject | Field |
|---|---|---|---|
| Quote | AccountName | Quote | RLM_Account_Name__c |
| Quote | SalesRep | Quote | RLM_Sales_Rep_Name__c |
| Quote | BillingStreet | Quote | BillingStreet |
| Quote | BillingCity | Quote | BillingCity |
| Quote | BillingState | Quote | BillingState |
| Quote | BillingPostalCode | Quote | BillingPostalCode |
| Quote | QuoteNumber | Quote | QuoteNumber |
| Quote | CreatedDate | Quote | CreatedDate |
| Quote | ExpirationDate | Quote | ExpirationDate |
| Quote | GrandTotal | Quote | GrandTotal |
| Quote | SellerCompanyName | Quote | RLM_Seller_CompanyName__c |
| Quote | SellerStreet | Quote | RLM_Seller_Street__c |
| Quote | SellerCity | Quote | RLM_Seller_City__c |
| Quote | SellerState | Quote | RLM_Seller_State__c |
| Quote | SellerPostalCode | Quote | RLM_Seller_PostalCode__c |
| Quote | SellerPhone | Quote | RLM_Seller_Phone__c |
| Quote | SellerFax | Quote | RLM_Seller_Fax__c |
| Quote | SellerEmail | Quote | RLM_Seller_Email__c |
| Quote | SellerWebsite | Quote | RLM_Seller_Website__c |
| Quote | SellerCountry | Quote | RLM_Seller_Country__c |
| Line | ProductName | QuoteLineItem | RLM_ProductName__c |
| Line | ParentReference | QuoteLineItem | QuoteId |
| Line | Quantity | QuoteLineItem | Quantity |
| Line | ListPrice | QuoteLineItem | ListPrice |
| Line | Discount | QuoteLineItem | Discount |
| Line | NetUnitPrice | QuoteLineItem | UnitPrice |
| Line | NetTotalPrice | QuoteLineItem | TotalPrice |

`AccountName` and `SalesRep` use formula fields (`RLM_Account_Name__c` = `QuoteAccount.Name`, `RLM_Sales_Rep_Name__c` = `Owner:User.FirstName + LastName`) rather than relationship traversal. The Context Service connect API does not support relationship traversal in `sObjectField`, so formula fields are the correct approach for cross-object lookups in this context.

`ParentReference` is automatically added when `Line` is created under `Quote`. It must map to `QuoteLineItem.QuoteId`; without this parent lookup, Context Service cannot associate hydrated line records with their quote and the `{{#Line}}` section cannot repeat reliably.

#### Generation Request Contract

For a Context Service `DocumentGenerationProcess`, set `DocGenAdditionalInputType` to `ContextService` and set `DocGenAdditionalInput` to the root Quote ID as a plain string. Do **not** pass the Context Service runtime `{"inputData": ...}` payload in this field. That runtime shape belongs to the Context API, while DocGen resolves the definition and mapping from the selected template.

#### Plan File Location

```
datasets/context_plans/DocGen/
  manifest.json                    → lists contexts/quote_docgen.json
  contexts/
    quote_docgen.json              → full create plan with nodes, attributes, mappings, tags
```

The plan uses `"create": true`, so `ManageContextDefinition` creates the context definition if it does not exist. On re-runs, the existing definition is updated (attributes/tags/mappings are added idempotently).

---

## Context Service Utility Changes

The `ManageContextDefinition` task (`tasks/rlm_context_service.py`) supports the DocGen use case through the following capabilities used by `apply_context_docgen`:

### New-Context Creation (`"create": true`)

When the plan declares `"create": true`, the task:
1. Creates the `ContextDefinition` via `POST /connect/context-definitions`
2. Creates nodes declared in `contextNodeDefinitions` (supports `parentNodeName` for child nodes)
3. Creates `contextMappings` (via the create payload, not update flow)
4. Re-fetches the definition to get node and mapping IDs
5. Applies attributes, mapping rules, and tags in the standard update flow
6. Activates if `"activate": true`

This differs from the update flow used by `extend_context_*` tasks, which assume the context already exists as a standard context extension.

### `contextNodeDefinitions` vs `contextNodes`

New-context plans use `contextNodeDefinitions` (an array) instead of `contextNodes` (the update form). Each entry supports `parentNodeName` to reference a previously created node:

```json
"contextNodeDefinitions": [
  { "name": "Quote",  "label": "Quote" },
  { "name": "Line",   "label": "Quote Line Item", "parentNodeName": "Quote" }
]
```

### `contextMappings` Block

In the create plan, the `contextMappings` block creates named mappings before mapping rules are applied. The `isDefault: true` mapping becomes the template's default mapping:

```json
"contextMappings": {
  "contextMappings": [
    { "name": "QuoteDocGenMapping", "description": "QuoteDocGenMapping", "isDefault": true }
  ]
}
```

This differs from `contextMappingUpdates` used in update plans.

---

## Flow: `RLM_Quote_Doc_Gen_wAttachments`

The Quote Proposal generation flow (`unpackaged/post_docgen/flows/RLM_Quote_Doc_Gen_wAttachments.flow-meta.xml`) launched by Quick Action `Quote.RLM_Create_Proposal`:

1. **Template selection** — displays active `DocumentTemplate` records filtered by `UsageType = Revenue_Lifecycle_Management`
2. **Attachment selection** — datatable of product-linked ContentDocuments (via `RLM_DocGen_Get_Product_Attachments` sub-flow)
3. **File upload** — optional manual attachment uploads
4. **Generate** — calls `RLM_DocumentGenerationCreate` Apex invocable → creates `DocumentGenerationProcess`
5. **Status polling** — `rlmDocStatusMonitor` LWC subscribes to the `DocGenProcStsChgEvent` platform event and also re-reads the process status every 2 seconds from the moment it is on the page, plus once more as soon as the subscription is live (so a status that lands while the subscription is being set up is not missed). The flow moves on at the first `Success` or `Failure`. The process status and the event also take `Waiting` and `Blocked` (264 picklist and developer guide); like `InProgress`, those keep the screen waiting, bounded by the 5-minute limit below. Whether either is temporary is `[inferred: not measured]`: no process on the 264 test orgs ever had either status, and the only description found is Salesforce Help's throttling article (`docs/salesforce/264/help/articles/ind.sf_contracts_throttling.htm.md`), which says requests beyond the hourly (1000) or daily (24000) limit are blocked and their details saved, without saying whether they run later. A `Blocked` process that never runs ends in the TimedOut screen, whose advice does not promise a file. The event alone is not enough: a process can finish before the subscription is live (the subscription receives only later events), and the record read happens once unless refreshed. On 264 a quote proposal finished 4 seconds after the process was created and the screen kept spinning after Success. A failed status read is logged to the browser console and the component keeps polling. Polling starts before the subscription, so a subscription that fails, even by throwing instead of rejecting, still leaves the status reads and the 5-minute bound. The component's lifecycle is two methods: `start()` tears down whatever ran before and, once the component is on the page and has a process Id, subscribes and starts polling; `teardown()` clears the poll interval and the navigation timer and releases the subscription, including one that is still being set up. A final status never changes, so the component remembers the one it read for its process: put back on the page after it moved the flow on (or during the 300 ms before it does), it moves the flow on again with that status straight away, without needing a new read. Put back while still waiting, or after a `TimedOut` (which is not a status the process had), it shows the waiting state, starts a fresh wait and reads the status as soon as its subscription is live. After 5 minutes with no `Success` or `Failure` (still `InProgress`, `Waiting` or `Blocked`), the component reports `TimedOut` and the flow shows its error screen with a TimedOut message (see below): the process may still finish, and the platform attaches its output to the quote, so the screen sends the user to the quote's Files, and to generate again or contact an administrator if no file appears, instead of saying generation failed. Measured on 264 (2026-11-26) with requests created through the API as the sales rep persona, no flow running: a `GenerateAndConvert` request left its .docx and .pdf linked to the quote, and a `MergePDF` request (the attachment merge) left the merged PDF linked to the quote. Neither was a request that finished after a screen had timed out; the platform does not know whether a screen is waiting, so the same is expected then `[inferred]`. With the fix deployed, the sales rep persona's Create Proposal reached the preview in seconds (`RLM_QuoteProposal_CS`, 264, 2026-11-26).
6. **PDF extraction** — calls `RLM_ReturnPDFDocument` to get ContentDocumentId/ContentVersionId from the completed DGP
7. **Merge** — calls `RLM_DocumentGenerationMerge` to merge generated PDF with attachments
8. **Preview** — `mulesoft_idp:configEditorPreviewPlayer` renders inline; `rlmDocPreview` LWC (invisible companion, `display:none`) injects a global `<style>` tag into `document.head` targeting `community_content-file-previewer .bodyContainer` to force `height: 100%` (see [Preview Height Fix](#preview-height-fix))

### Errors in the flow

The three docgen Apex invocables run as the signed-in user (`with sharing`, `WITH USER_MODE`, `insert as user`), so a missing permission or an unreadable file surfaces as an exception. Every exception they throw carries a fixed sentence with no class names, request indexes or field API names. That includes a query or insert the platform refuses (a missing permission, a validation rule): the platform's own message goes to the debug log only. `RLM_ReturnPDFDocument` throws `IllegalArgumentException` when the request list is empty or holds a null request, and `PdfNotFoundException` when `ResponseText` is blank or holds no valid id, and when it holds ids but none is a PDF the user can read.

These elements have a fault connector to the `Document_Generation_Error` screen: the three Apex actions (`Create_PDF_File`, `Get_the_PDF_Document_Id`, `Merge_PDF_Documents`), the one ContentVersion lookup (`Get_Multi_Doc_Content_Id`) and the two DocumentGenerationProcess lookups (`Get_New_PDF_Content_Version_ID`, `Get_New_Merge_PDF_Content_Version_ID`). `Delete_Proposal_Doc` is housekeeping after the merged document exists, so its fault goes on to `View_Multi_Documents` instead. The `Get_Product_Attachments` subflow, the template choice set and the screens have no fault route. The two status checks (`Status_Check_Single` and `Merge_Doc_Status`) route their "Not Successful" outcome to the error screen too. The screen shows fixed sentences from three formulas: `forT_ErrorHeading`, `forT_ErrorDetail` and `forT_ErrorAdvice`. They pick the text from the stage, `varT_Step`, and from whether a fault or a status brought the flow there. Assignments set the stage as each stage starts or ends: `Generating` before `Create_PDF_File`, `Generated` once generation ends with Success (`Set_Step_Generated`), `Merging` before `Merge_PDF_Documents`, `Merged` once the merge ends with Success (`Set_Step_Merged`). A status (`Failure`, or `TimedOut` when the status screen stopped waiting after 5 minutes) reaches the error screen through the "Not Successful" outcome of the waiting screen's decision, and that outcome sets the stage of the screen that produced it: `Set_Step_Generation_Not_Successful` sets `Generating` (the status is read from `docStatus`), `Set_Step_Merge_Not_Successful` sets `Merging` (read from `docMergeStatus`). That matters after Previous: a preview's Previous returns to its waiting screen without re-running anything before it, so the stage can still say `Merged` when the merge screen shows again; every exit from a waiting screen passes its decision, so a status is always read with the right stage. `Generated` and `Merged` reach the error screen only through a fault in the lookups that follow them. No element connects backwards, the two waiting screens have no footer, and the template and error screens allow no Back. Every case that can occur:

| Stage and cause | Heading | Detail | Advice | What the user finds on the quote |
|---|---|---|---|---|
| `Generating`, fault (`Create_PDF_File`) | "The document could not be generated." | "A step in the document generation could not be completed." | "Check that you can read the quote document template and that the generated PDF is available to you, then try again. If the problem continues, contact your administrator." | No proposal document. |
| `Generating`, `Failure` | "The document could not be generated." | "The document generation process ended with status Failure." | "Check that you can read the quote document template and that the generated PDF is available to you, then try again. If the problem continues, contact your administrator." | No proposal document when the template could not be read (measured 2026-11-26); for a failure later in the process, for example while converting to PDF, a .docx may remain on the quote `[inferred: not measured]`. |
| `Generating`, `TimedOut` | "The document is taking longer than expected." | "The document generation process was still running after 5 minutes, so this screen stopped waiting for it." | "The document may still finish: check the Files list on the quote in a few minutes. If no file appears, generate it again or contact your administrator." Plus "The files you chose to attach were not added to it." when files were chosen. | The proposal .docx and .pdf if generation finishes; the merge never started. |
| `Generated`, fault (`Get_New_PDF_Content_Version_ID`, `Get_the_PDF_Document_Id`) | "The proposal was generated but could not be shown." | "A step after generating the proposal could not be completed, so this screen cannot show it." | "Generation finished: check the Files list on the quote for the proposal. If no PDF is there or you cannot open it, generate it again or contact your administrator." Plus "The files you chose to attach were not added to it." when files were chosen. | The proposal .docx and .pdf may be there: generation reported Success, but `Get_the_PDF_Document_Id` (`RLM_ReturnPDFDocument`) fails exactly when it finds no PDF the user can read. |
| `Merging`, fault (`Merge_PDF_Documents`) | "The attachments could not be added to the proposal." | "A step in merging the attachments into the proposal could not be completed." | "The proposal document was generated and is in the Files list on the quote, without the files you chose to attach. Check that you can open those files; if you generate the proposal again to merge them, delete the extra proposal files by hand." | The proposal .docx and .pdf, no merged PDF: `RLM_DocumentGenerationMerge` fails before or at its `MergePDF` insert, so no merge runs. |
| `Merging`, `Failure` | "The attachments could not be added to the proposal." | "Merging the attachments into the PDF ended with status Failure." | "The proposal document was generated and is in the Files list on the quote, without the files you chose to attach. Check that you can open those files; if you generate the proposal again to merge them, delete the extra proposal files by hand." | The proposal .docx and .pdf, without the attachments. |
| `Merging`, `TimedOut` | "The document is taking longer than expected." | "Merging the attachments into the PDF was still running after 5 minutes, so this screen stopped waiting for it." | "The merged PDF may still finish: check the Files list on the quote in a few minutes. If no merged PDF appears, generate the proposal again or contact your administrator. The separate proposal PDF stays on the quote; delete it by hand if you do not want it." | The proposal .docx and .pdf and, if the merge finishes, the merged PDF. |
| `Merged`, fault (`Get_New_Merge_PDF_Content_Version_ID`, `Get_Multi_Doc_Content_Id`) | "The merged PDF was created but could not be shown." | "A step after merging the attachments could not be completed, so this screen cannot show the merged PDF." | "The merged PDF is in the Files list on the quote: open it from there, and do not generate the proposal again. The separate proposal PDF also stays on the quote; delete it by hand if you do not want it." | The proposal .docx and .pdf and the merged PDF. |

This error screen deletes nothing: the flow deletes the proposal PDF (`Delete_Proposal_Doc`) only on the success path, after it sees the merge succeed. The screen never shows `$Flow.FaultMessage`, which can name objects, fields and Apex classes; run the flow in debug to see it.

### Preview Height Fix

`mulesoft_idp:configEditorPreviewPlayer` uses `height: 100%` internally but collapses to ~150px because its host element has no explicit height set by the flow screen container.

**Why `querySelector` / `renderedCallback` does not work:** Lightning Web Security (LWS) blocks `shadowRoot` access across namespaces from LWC JavaScript. Attempting to reach into `mulesoft_idp-config-editor-preview-player` from another component's JS is silently denied.

**The fix — global CSS injection:** `rlmDocPreview` is an invisible companion LWC (`display: none`) placed on each preview screen in the flow. Its `connectedCallback` injects a `<style>` tag into `document.head` targeting `community_content-file-previewer .bodyContainer`:

```javascript
connectedCallback() {
    _instanceCount += 1;
    if (!document.getElementById(STYLE_ID)) {
        const style = document.createElement('style');
        style.id = STYLE_ID;
        style.textContent =
            `community_content-file-previewer .bodyContainer { height: ${PREVIEW_HEIGHT} !important; }`;   // PREVIEW_HEIGHT = '100%'
        document.head.appendChild(style);
    }
}
```

This works because `community_content-file-previewer` (the inner renderer used by the preview player) uses **LWC synthetic shadow**, not native shadow DOM. Global CSS rules applied to `document.head` penetrate synthetic shadow boundaries, so `.bodyContainer` inside that component receives the height override. The `STYLE_ID` guard ensures the tag is injected only once even when several instances are mounted. A module-level instance count removes the tag when the last instance disconnects, so it does not affect file previewers on other pages.

---

## Quick Reference

```bash
# Full docgen setup
cci flow run prepare_docgen --org beta

# Individual steps
cci task run create_docgen_library --org beta      # library + read access for runtime users
cci task run deploy_post_docgen --org beta
cci task run activate_docgen_templates --org beta
cci task run fix_document_template_binaries --org beta
cci task run apply_context_docgen --org beta

# Validate context definition only
cci task run manage_context_definition \
  -o plan_file datasets/context_plans/DocGen/manifest.json \
  -o validate_only true \
  --org beta

# Inspect a DGP payload without creating it
python skills/document-generation/scripts/docgen_template_generate.py \
  --record-id 0Q0XXXXXXXXXXXXAAA --template-id 2dtXXXXXXXXXXXXAAA \
  --target-org rlm-base__beta --dry-run
```

---

## Known Limitations

| Issue | Detail |
|---|---|
| Template files are read as the generating user | A user who is not a library member, directly (as the admin who created the library is) or through a group such as `RLM_DocGen_Template_Users`, cannot read the template files, and their generation fails (see [Template Library Access](#template-library-access)). |
| Library members need Access Libraries | A library member whose profile and permission sets lack the **Access Libraries** user permission (`ContentWorkspaces`), as on Minimum Access, did not read the `DefaultInvoiceTemplate` file, so its generation should fail the same way `[inferred: generation not run for such a user]`. `RLM_Billing_Admin` and `RLM_Billing_Operations` users get it from `RLM_BillingInvoiceDocuments`; see [Template Library Access](#template-library-access). |
| Template binary guard | A Metadata API batch deploy seen in or before March 2026 [Repo: commit 4566619a7] left templates with the wrong binary (cause not isolated); a 264.15.6 four-template deploy keeps each binary. `fix_document_template_binaries` uploads a repo binary only when the latest checksum differs, and fails when no `.dt` file is found or a `.dt` cannot be matched to a template. |
| Template versions accumulate | A deploy of a throwaway template adds a new DocumentTemplate version even when unchanged; the shipped `deploy_post_docgen` rerun added none [Open: redeploy an unchanged Active shipped-shape throwaway template and a shipped template on a scratch org to see which condition adds a version]. For the two manufacturing templates, an unchanged redeploy added none while version 1 was Active, and one Draft version each time once version 1 was Archived [Measured: 2026-12-25, 264, scratch org]. `activateDocgenTemplates.apex` activates the highest version. Old versions remain as Archived but do not cause issues. |
| `enable_document_builder_toggle` | Runs in a browser: a Playwright script when `.venv-ui` is installed (`cci task run validate_setup -o auto_fix_ui true`, once per clone and again when the pin in `scripts/setup_ui/requirements.txt` changes), otherwise, for now, a Robot suite, which needs the Robot deps and may fail if the Revenue Settings page is slow. `validate_setup` checks both, and fails without Playwright. |
| Template logo is static | Logo image bytes are embedded inside the DOCX binary and cannot be updated via metadata deploy. A `PatchDocumentTemplateLogos` CCI task is planned to automate this (see `tasks/rlm_docgen.py`). |
| `SellerWebsite` blank for internal users | `$Organization.Website` is not a valid formula merge field. `RLM_Seller_Website__c` returns blank when the Quote Owner's Account has no Website set and there is no org-level fallback available. |
| A user's first document from a data mapper template can be empty | A seller's first document from a template that uses data mappers (`RLM_QuoteProposal`, `RLM_Sales_Proposal_Document`) can come back with no values although the request says Success, until an administrator has generated once from a template that uses the same mappers. The cause is not known. Giving the seller the Omnistudio User permission set and its licence did not cure it, in requests made through the API [Measured: 2026-12-26, 264, Enterprise scratch build]. `RLM_QuoteProposal_CS` uses no data mapper and is not affected. **Workaround, not a fix:** after the build, and after any data mapper is saved or redeployed (a redeploy was not measured), an administrator generates one document for each pair of mappers in use and checks that it has its values: one from each of the two templates above, one from the invoice template and, with `mfg_docgen`, one from `RLM_MFG_Price_Contract` (`RLM_MFG_Sales_Proposal_Document` uses the same mappers as `RLM_Sales_Proposal_Document`). Details: [When the first document is empty](../../skills/document-generation/references/quote-line-attributes-and-rep-access.md#when-the-first-document-is-empty). |
| One-time blank OmniDataTransform documents | On one fresh 264 org, `RLM_QuoteProposal` and `RLM_Sales_Proposal_Document` came out with every token empty for about half an hour of runs, although generation reported Success. This differs from the row above: an administrator's documents were empty too, and the same request gave full ones 13 hours later [Measured: 2026-11-26, 264, fresh scratch build]. It did not reproduce, and whether the two are the same fault is not known. If it happens, check the data with `POST /services/data/v68.0/omnistudio/dataraptor/<extract>` and `{"Id": "<quote Id>"}` (`RLMQuoteExtractBasic` for `RLM_QuoteProposal`, `RLMQuoteProposalExtract` for `RLM_Sales_Proposal_Document`), use `RLM_QuoteProposal_CS` meanwhile, and generate again later. |
