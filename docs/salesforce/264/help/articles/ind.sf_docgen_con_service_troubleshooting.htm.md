---
article_id: ind.sf_docgen_con_service_troubleshooting.htm
title: Troubleshooting for Token Replacement Issues When Using Context Service for Document Generation
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_con_service_troubleshooting.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_con_service_docgen_one.htm
fetched_at: 2026-12-17
---

# Troubleshooting for Token Replacement Issues When Using Context Service for Document Generation

In some cases, documents are generated with missing or partially populated token values. Use the checklist below to identify and resolve common issues related to Context Service token mapping.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions
Common Token Replacement Issues

Use this table to identify common issues with Context Service token mapping, what they mean, and how to fix them.

ISSUE	WHAT IT MEANS	HOW TO FIX IT
Invalid or mismatched entity ID	The input record ID is either missing, doesn’t exist, or belongs to a different object than the one defined in the context mapping. For example, the context is mapped to the Quote object but a Contract ID is passed.	Provide a valid record ID that matches the object defined in the context mapping. Verify the entity type aligns with the mapping configuration in the context definition.
Wrong data mapping method or invalid Data Mapper	The template is linked to Omni Data Transform and not to Context Service.	Make sure the document template uses Context Service for the token mapping method.
Incorrect attribute type in context definition	Tokens linked to attributes that are set to OUTPUT type don’t hydrate data during document generation.	Set attribute types to INPUT or INPUT OUTPUT in the context definition to ensure token values are populated.
No data for certain fields when using a standard context definition	Standard context definitions include attributes such as Status, IsAssociatedWithClm, SourceOpportunityId, SourceOrderId, and SourceQuoteId set as OUTPUT type. These are intended for APIs and don’t hydrate data for document generation.	Clone the standard context definition and change these attributes to INPUT OUTPUT if you plan to use them for token replacement in document templates.
Missing access to entity or related records	If the user generating the document doesn’t have access to the main record or related objects in the mapping, token values aren't populated.	Ensure the user has read access to the entity and all related fields and objects referenced in the context definition.
Attribute name changed but mappings aren't updated	If a context attribute name is changed but the SObject Mapping and Input Mapping still use the old name, that token isn't populated.	Manually update both the SObject Mapping and Input Mapping to use the updated attribute name. Make sure the Input Mapping name exactly matches the context attribute name.
Same token names in parent and child nodes	If a child node uses the same token names as its parent and the child fields are empty, values from the parent maybe used instead.	Use distinct token names for parent and child nodes, or ensure child fields are populated.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_con_service_troubleshooting.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
