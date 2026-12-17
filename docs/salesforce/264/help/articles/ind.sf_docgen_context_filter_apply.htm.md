---
article_id: ind.sf_docgen_context_filter_apply.htm
title: Apply a Context Filter for Document Generation
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_context_filter_apply.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_context_filters.htm
fetched_at: 2026-12-17
---

# Apply a Context Filter for Document Generation

Apply a filter to a template to control which data the context service fetches each time the template is used to generate a document. A context filter can refine data by applying defined conditions, sort records by a single attribute, or limit the number of records returned after sorting.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions
USER PERMISSIONS NEEDED
To create context filters:	DocGen Designer

Before you begin:

Define the context structure. See Context Definition for Document Generation.
Create a context mapping. See Context Mapping for Document Generation.
Map all attributes that you plan to use in filter conditions or sorting.
Create a context filter.
The filter becomes available automatically to document templates that use the associated context definition. See Context Filter Capabilities and Limits
Apply the context filter to a document template.
Create a Document Template by Using Context Service for Document Generation.
For the token mapping method, select Context Service.
Select the context definition and mapping.
For Context Filter Name, select the filter you previously created.
If a filter references an unmapped attribute, document generation fails at run time.
Save the template.
Document generation applies the filter automatically only during document generation. The filter doesn’t apply during document edits.
SEE ALSO
Context Service for Document Generation
Create a Document Template by Using Context Service for Document Generation
Context Filters

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_context_filter_apply.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
