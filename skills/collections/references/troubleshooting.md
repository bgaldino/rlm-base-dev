# Collections — Troubleshooting

Read this when something collections-related is empty, zero, refused or missing. Parent:
[SKILL.md](../SKILL.md). Each row: symptom, cause, fix.

| Symptom | Cause | Fix |
|---|---|---|
| Pill reads "Status Unavailable"; "Promises to pay could not be read" | The user cannot read `CollectionPlan` (managed billing role sets do not carry it) [Measured: 2026-11-26, 264, ent-sb0 scratch build] | `RLM_BillingCollectionsRead` beside the group, with Billing Advanced |
| Assigning the specialist permission fails | It needs Billing Advanced; a Billing-only license refuses it [Measured: 2026-11-26, 264, ent-sb0 scratch build] | Assign the Billing Advanced license first |
| A permission set group fails to deploy and keeps its old content | A license-gated permission sits in a group and a holder lacks `BillingAdvancedPsl` [Repo: docs/references/revenue-cloud-permissions.md] | Move it to a standalone set |
| Card shows "Variable does not exist: tmpVar1" | An inline USER_MODE query with a bind on a refused object (Case) [Measured: 2026-11-26, 264, ent-sb0 scratch build] | Catch `Exception` and show Unavailable |
| "sObject type 'X' is not supported" | The user cannot read X [Measured: 2026-11-25 to 2026-11-26, 264, fresh scratch build] | Grant read or show Unavailable |
| "No such column 'CurrencyIsoCode'" | Single-currency org: the field does not exist, not a refusal [Open: is CurrencyIsoCode absent from Invoice and Payment on a single-currency org? Describe both on a single-currency 264 scratch org] | Describe first; drop the currency filter |
| A total reads 0 but data exists | A refused read was coalesced to 0 | Show Unavailable; fix the controller |
| Debit memos total missing | Reading `DebitMemo` needs Manage Debit Memos, not granted ([permissions-and-personas.md](permissions-and-personas.md)) | Label the total as excluding debit memos |
| Dashboard says "Too many records" | A bounded read overflowed | Narrow by account or currency, as the message says |
| Disputed list is empty for a collector | Case OWD is Private; the user sees only owned or shared cases [Measured: 2026-11-26, 264, fresh scratch build] | Share or reassign cases; by design |
| Plan seems absent | USER_MODE cannot tell absent from unshared [Measured: 2026-11-26, 264, fresh scratch build] | Check sharing before concluding |
| Plan Status is null | The picklist has no values on a fresh build ([object-model.md](object-model.md)) | Add values |
| Write-off returns INVALID_API_INPUT | Reason Code picklist empty [Measured: 2026-11-27, 264, fresh scratch build, API 68.0]; with a value it completed ([setup-and-operate.md](setup-and-operate.md) → Write off) | Add a value to the Credit Memo Reason Code |
| Write-off API JSON_PARSER_ERROR "Unrecognized field" | The dev-guide example sends `description` [Dev guide: connect-resources-write-off-invoices]; the call rejects it and the field is `reason` [Measured: 2026-11-27, 264, fresh scratch build, API 68.0] | Send `reason` |
| Late-fee flow creates nothing or errors | The Debit Memo create has no field values [Repo: unpackaged/post_collections/flows/RLM_Create_Late_Fee.flow-meta.xml] | [Open: does the late-fee action create a DebitMemo? Run it as in setup-and-operate.md, Charge a late fee; fix the flow if not] |
| Plan never closes | The close flow ships Draft [Repo: unpackaged/post_collections/flows/RLM_Close_Collection_Plan_and_Associated_Cases.flow-meta.xml] | Activate it or close by hand |
| REST create of a plan with `Name` fails | `Name` is an auto-number [Measured: 2026-11-27, 264, fresh scratch build, API 68.0] | Omit it |
| REST create of `PaymentScheduleItem` rejected | Missing `TargetPaymentProcessingDate` or Status "Pending" [Measured: 2026-11-27, 264, fresh scratch build, API 68.0] | Use `TargetPaymentProcessingDate` and Status Draft |
| Fourth promise item accepted by REST | The three-item limit is the flow's [Measured: 2026-11-27, 264, fresh scratch build, API 68.0] | Enforce in your own code |
| Console app missing for a persona | See [permissions-and-personas.md](permissions-and-personas.md) → Test personas; a bare-role persona did not reach the app even with visibility [Open: assign the app to a bare-role persona and compare with a profile that shows it; no cause found yet] | Use a visible profile; Login As |
| Balance cards missing on an Account page | They sit on `RLM_Collections_Account_Record_Page` inside the Collection Console app only [Repo: templates/applications/conditional/collections/] | Open the account from that app |
| Case Metrics not on any page | Its only target is the home page [Repo: unpackaged/post_billing_ui/lwc/rlmBillingCaseMetrics/rlmBillingCaseMetrics.js-meta.xml], and the collections home page does not include it [Repo: templates/flexipages/standalone/collections/RLM_Collections_Home_Page.flexipage-meta.xml] | Add it to a home page |
| Dashboard tab named but missing | `post_billing_ui` not deployed before `assemble_and_deploy_ux` [Repo: unpackaged/post_billing_ui/README.md] | Deploy the bundle first |
| An invoice PDF is blank for a persona (the template frame only) although its status is Success. Check this first | Can be that no administrator has generated from the same data mappers since the build or the last mapper save. Why that matters is not known. Seen for a billing persona, on a new build and after an edit of the Extract mapper [Measured: 2026-11-30, 264 scratch org, Login As persona, UI button] [Open: before any administrator generates, generate the PDF as a collections persona] | Workaround, not a fix: an administrator generates once from a template that uses the same data mappers, and checks that this PDF is full. If it is, generate again as the persona. If it is empty too, the persona's access is not the reason: see "A persona's first PDF can be empty" in [invoicing.md](../../billing-operations/references/invoicing.md#invoice-documents-and-delivery). What was seen: [Billing personas and invoice documents](../../../docs/references/revenue-cloud-permissions.md#billing-personas-and-invoice-documents) and [When the first document is empty](../../document-generation/references/quote-line-attributes-and-rep-access.md#when-the-first-document-is-empty) |
| The persona's invoice PDF is still blank, or has no addresses, while the administrator's is full | Can be missing reads: Product2 and UnitOfMeasure (blank), or the Account address and phone fields (no addresses). Seen for a billing persona [Measured: 2026-11-26, 264, scratch, Login As persona, UI buttons] [Open: generate the PDF as a collections persona and read which reads are refused] | Check the persona's reads, and grant only the missing ones. `RLM_BillingInvoiceDocuments` carries them for `RLM_Billing_Admin` and `RLM_Billing_Operations`, but also View All on invoice batch runs, and Access Libraries, which reading the template file needs and Minimum Access lacks ([Billing personas and invoice documents](../../../docs/references/revenue-cloud-permissions.md#billing-personas-and-invoice-documents)) |
| Dunning emails do not send | The campaign email path needs Marketing Cloud Growth and Data 360 [Help: ind.billing_collections_dunning_process_setup] | Set up Data 360 and Marketing Cloud Growth, or send from the Collection Plan record page [Help: ind.billing_collections_dunning_process_setup] |
| Any "Open" item above | Not yet measured | Measure it, then tag |

A collections symptom with none of these: describe the object as the user, check sharing, then
read the debug log for the refusal signature
([building-collections-uis.md](building-collections-uis.md)). A build step failing:
`troubleshooting`.
