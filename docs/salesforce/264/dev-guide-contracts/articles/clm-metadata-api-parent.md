---
page_id: clm-metadata-api-parent
title: Salesforce Contracts Metadata API Types
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/clm-metadata-api-parent.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-intro
legacy_page_id: clm_metadata_api_parent.htm
fetched_at: 2026-11-29
---

# Salesforce Contracts Metadata API Types

Metadata API enables you to access some types and feature settings that you can customize in the user interface. For more information about Metadata API and to find a complete reference of existing metadata types, see **[Metadata API Developer Guide](https://developer.salesforce.com/docs/atlas.en-us.api_meta.meta/api_meta/)**.

- 

**[ClauseCatgConfiguration](./meta-clausecatgconfiguration.md)**

Represents the configuration about the library category that can be used by a user in their response document.

- 

**[ContextUseCaseMapping](./meta-contextusecasemapping.md)**

Represents the setup object that stores configuration details for the context service for Salesforce Contracts.

- 

**[ContractType](./meta-contracttype.md)**

A contract type is used to group contracts so that they exhibit similar characteristics. For example, the lifecycle states, the people who access, the templates and clauses used. This type extends the Metadata metadata type and inherits its `fullName` field.

- 

**[DocumentTemplate](./meta-documenttemplate.md)**

Represents the document template definitions that enable dynamic document generation from templates within Salesforce organizations.

- 

**[ESignatureConfig](./meta-esignatureconfig.md)**

Represents the settings for integrating with external eSignature providers.

- 

**[ESignatureEnvelopeConfig](./meta-esignatureenvelopeconfig.md)**

Represents the notification-specific settings for integrating with external eSignature providers.

- 

**[ExternalDocStorageConfig](./meta-externaldocstorageconfig.md)**

Represents configuration, which admin makes in setup to specify the drive, path, and named credential to be used for storing documents on external drives.

- 

**[Flow for Salesforce Contracts](./clm-flow-metadata-api.md)**

Represents the metadata associated with a flow. With Flow, you can create an application that navigates users through a series of screens to query and update records in the database. You can also execute logic and provide branching capability based on user input to build dynamic applications.

**See Also**

- [*Metadata API Developer Guide*: Understanding Metadata API](https://developer.salesforce.com/docs/atlas.en-us.api_meta.meta/api_meta/meta_intro.htm)

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/clm-metadata-api-parent.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
