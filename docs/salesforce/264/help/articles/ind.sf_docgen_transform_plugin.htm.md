---
article_id: ind.sf_docgen_transform_plugin.htm
title: Transform Token Data with Context Service for Document Generation
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_transform_plugin.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_contracts_document_management_in_salesforce.htm
fetched_at: 2026-12-17
---

# Transform Token Data with Context Service for Document Generation

Reshape and enrich token data before document generation by using a transform plug-in to apply Apex logic. You can build hierarchies, group related records, or perform custom calculations that the context service alone can’t handle. You can use a transform plug-in in conjunction with a context filter. Document generation applies the template’s context filter before running the transform plug-in.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions
When to Use the Transform Plug-In

Use the context service transform plug-in when you want to:

Group related records based on business rules.
Build parent-child hierarchies, such as bundles.
Perform custom calculations on token data.
Reshape token data for template consumption.

Use context filters instead when you only want to filter, sort, or limit records. See Context Filters for Document Generation.

How the Transform Plug-In Works with Document Generation

When you generate a document by using context service, it evaluates the context definition and mapping. If configured, applies the selected context filter, and fetches the token data. Document generation then calls the transform plug-in, which returns transformed token data that document generation uses to populate the template. Filters always apply before transformation. The transform plug-in runs only when the context service is the token mapping method, and document generation uses the transformed output to populate the template.

Scope, Support, and Consideration
Use a transform plug-in only when the context service is the token mapping method.
Associate only one transform plug-in with a document template.
Run transform logic in Apex without modifying Salesforce data.
Configure advanced transformations in code because the template designer UI doesn’t expose transform plug-ins.
Account for Apex governor limits because the transform logic runs in Apex.
Limit token payload size because large payloads can degrade performance or cause document generation to fail.
Build all transformation logic by using token data returned by the context service because transform plug-ins don’t accept custom input parameters.
Control document output through the template and include repeater tokens for each hierarchy level you want to render.
NOTE Omnistudio document generation doesn’t support context service transform plug-ins.
Create a Context Service Transform Plug-In
Build hierarchies, group related records, or perform custom calculations by creating a custom Apex class that transforms token data before document generation.
Associate a Transform Plug-In with a Document Template
Configure a document template to use a custom Apex transform plug-in during document generation. Document generation calls the transform plug-in automatically at run time.
Example Apex Classes for Transforming Token Data with Context Service
Use these sample Apex classes to implement a context service transform plug-in for document generation.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_transform_plugin.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
