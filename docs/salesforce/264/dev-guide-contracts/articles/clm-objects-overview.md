---
page_id: clm-objects-overview
title: Salesforce Contracts Standard Objects
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/clm-objects-overview.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-intro
legacy_page_id: clm_objects_overview.htm
fetched_at: 2026-11-29
---

# Salesforce Contracts Standard Objects

Use standard objects to work with the Salesforce Contracts application.

- 

**[ClauseCatgConfiguration](./sforce-api-objects-clausecatgconfiguration.md)**

Represents the configuration about the clause category that can be used in a response document by the user.

- 

**[ContextUseCaseMapping](./sforce-api-objects-contextusecasemapping.md)**

Represents the setup configuration details such as the context definition and mapping definitions used to invoke context service APIs. This object is available in API version 61.0 and later.

- 

**[ContractDocumentReview](./sforce-api-objects-contractdocumentreview.md)**

Represents the review process-related details, such as the reference object type and review status.  This object is available in API version 58.0 and later.

- 

**[ContractDocumentVersion](./sforce-api-objects-contractdocumentversion.md)**

Tracks contract document versions through contract lifecycle stages. This object is available in API version 56.0 and later.

- 

**[ContractDocVerContentDoc](./sforce-api-objects-contractdocvercontentdoc.md)**

Associates a contract document version with a content document. This object is available in API version 56.0 and later.

- 

**[ContractDocVersionSection](./sforce-api-objects-contractdocversionsection.md)**

Tracks contract document sections through contract lifecycle stages. This object is available in API version 56.0 and later.

- 

**[ContractExtractionResult](./sforce-api-objects-contractextractionresult.md)**

Represents contract-specific data extracted by the Contracts AI from an uploaded PDF that’s ready for review. For example, account name, owner, start date, contract name, contract record type, contract term, and clauses. Before contract record creation, users can access, review, and modify the temporarily stored information. This object is available in API version 60.0 and later.

- 

**[ContractType](./sforce-api-objects-contracttype.md)**

A sub type that groups contracts with similar characteristics, such as lifecycle states, permissions, and templates and clauses used. This object is available in API version 56.0 and later.

- 

**[ContractTypeConfig](./sforce-api-objects-contracttypeconfig.md)**

The settings that define the characteristics and behavior of all contracts of that type. This object is available in API version 56.0 and later.

- 

**[DocGenerationBatchProcess](./sforce-api-objects-docgenerationbatchprocess.md)**

Represents a grouping of document generation requests associated with the batch document generation ID. Only one batch document generation request can be processed at a time. To create a new batch document generation record, pause or cancel the current record. This object is available in API version 58.0 and later.

- 

**[DocGenBtchStsChgEvent](./sforce-api-objects-docgenbtchstschgevent.md)**

Represents the change in the status of the batch document generation request. A batch document generation request groups multiple document generation requests by associating the individual requests with a batch document generation ID. This object is available in API version 62.0 and later.

- 

**[DocGenProcStsChgEvent](./sforce-api-objects-docgenprocstschgevent.md)**

Represents the change in status of a document generation request. This object is available in API version 62.0 and later.

- 

**[DocumentAuthoredContent](./sforce-api-objects-documentauthoredcontent.md)**

Represents the metadata of the content within the content boundary of a document such as a template or contract document. You can store metadata details of the marked clauses and sections in Salesforce with the document authored content.  This object is available in API version 58.0 and later.

- 

**[DocumentClause](./sforce-api-objects-documentclause.md)**

Represents a clause that can be associated with multiple documents.

- 

**[DocumentClauseContentToken](./sforce-api-objects-documentclausecontenttoken.md)**

Represents a token used in document clause content. Supported token types include merge tokens, which are resolved at run time, and placeholder tokens, which are provided at run time. This object is available in API version 68.0 and later.

- 

**[DocumentClauseSet](./sforce-api-objects-documentclauseset.md)**

Represents a grouping for clauses, which can hold multiple variations of the same clause such as main clause and alternate pre-approved clauses based on language.

- 

**[DocumentEnvelope](./sforce-api-objects-documentenvelope.md)**

The container for a document that is routed for signatures. This object is available in API version 56.0 and later.

- 

**[DocumentGenerationProcess](./sforce-api-objects-documentgenerationprocess.md)**

Supports server-side document generation requests and responses. This object is available in API version 56.0 and later.

- 

**[DocumentGenerationSetting](./sforce-api-objects-documentgenerationsetting.md)**

Represents an org’s settings for automatic document generation from templates. This object is available in API version 54.0 and later.

- 

**[DocumentPlaybook](./sforce-api-objects-documentplaybook.md)**

Represents a set of guidelines used to standardize how a contract is authored, reviewed, and negotiated. This object is available in API version 68.0 and later.

- 

**[DocumentPlaybookAssignment](./sforce-api-objects-documentplaybookassignment.md)**

Represents the assignment of a document playbook to a specific object and record type. This object is available in API version 68.0 and later.

- 

**[DocumentPlaybookVersion](./sforce-api-objects-documentplaybookversion.md)**

Tracks the playbook versions through content updates and revisions. This object is available in API version 68.0 and later.

- 

**[DocumentTemplate](./sforce-api-objects-documenttemplate.md)**

Represents information about dynamic document generation. This object is available in API version 56.0 and later.

- 

**[DocumentTemplateConfig](./sforce-api-objects-documenttemplateconfig.md)**

Represents the shadow object that supports migration of document templates between environments. The Developer field in the shadow object references the UniqueName field in the document template object and is used to retrieve the document template details. For internal use only. This object is available in API version 58.0 and later.

- 

**[DocumentTemplateSection](./sforce-api-objects-documenttemplatesection.md)**

Represents a section in a document template. A document template section can be a clause, image, context, embedded template, or signature. This object is available in API version 52.0 and later.

- 

**[ESignatureConfig](./sforce-api-objects-esignatureconfig.md)**

The settings for integrating with external eSignature providers. This object is available in API version 56.0 and later.

- 

**[ESignatureEnvelopeConfig](./sforce-api-objects-esignatureenvelopeconfig.md)**

The notification-specific settings for integrating with external eSignature providers. This object is available in API version 56.0 and later.

- 

**[ExternalDocStorageConfig](./sforce-api-objects-externaldocstorageconfig.md)**

Represents a collection of fields to configure the external document storage for an object. It includes details such as location, path, and named credentials. For example, OneDrive is defined as an External Document Storage and is associated with the Salesforce Contract object.

- 

**[GeneratedDocumentSection](./sforce-api-objects-generateddocumentsection.md)**

Represents a section of a generated document.  This object is available in API version 60.0 and later.

- 

**[ObjectStateActionDefinition](./sforce-api-objects-objectstateactiondefinition.md)**

Represents the link between the object state definition and object state transition based on a defined action.

- 

**[ObjectStateTransitionAction](./sforce-api-objects-objectstatetransitionaction.md)**

Represents a junction between object state transition and object state action definition. State transition determines the valid transition of an object from one state to another and the state action determines which action triggers which state transition.

- 

**[Obligation](./sforce-api-objects-obligation.md)**

Represents an obligation between parties to fulfill agreed conditions, such as contractual commitments. The obligation commitment assists with a strategy to achieve the desired outcome within a set timeframe and reduce risk with compliance tracking. For example, payment due dates, contract terms, renewals. This object is available in API version 59.0 and later.

- 

**[QuoteClause](./sforce-api-objects-quoteclause.md)**

Represents a clause associated with a quote. The content is copied from a source document clause, so updates to the quote clause remain independent of the source clause. This object is available in API version 68.0 and later.

- 

**[SalesContractLine](./sforce-api-objects-salescontractline.md)**

Stores a contract’s product information, including price, quantity, and components covered. This object is available in API version 56.0 and later.

- 

**[UserEsignVendorIdentifier](./sforce-api-objects-useresignvendoridentifier.md)**

Used for integrating eSignature users. This object is available in API version 56.0 and later.

**See Also**

- [*Object Reference for the Salesforce Platform*: Overview of Salesforce Objects and Fields](https://developer.salesforce.com/docs/atlas.en-us.object_reference.meta/object_reference/sforce_api_objects_concepts.htm)

- [*SOAP API Developer Guide*: Introduction to SOAP API](https://developer.salesforce.com/docs/atlas.en-us.api.meta/api/sforce_api_quickstart_intro.htm)

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/clm-objects-overview.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
