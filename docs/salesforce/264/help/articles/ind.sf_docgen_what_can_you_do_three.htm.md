---
article_id: ind.sf_docgen_what_can_you_do_three.htm
title: What can you do with Salesforce Document Generation?
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_what_can_you_do_three.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_overview_one.htm
fetched_at: 2026-12-17
---

# What can you do with Salesforce Document Generation?

Salesforce Document Generation enables the creation of various documents, such as contracts, proposals, quotes, and reports directly within Salesforce. Templates built in Microsoft Word (.docx) or PowerPoint (.pptx) serve as the foundation, incorporating data from any JSON-based source, including Salesforce objects. The generated documents can be converted into PDF format, and multiple PDFs can be merged into one using the merge feature. Document Generation operates using the standard runtime permission sets.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions
NOTE Note: If you're using the Omnistudio managed package runtime permission sets, see Omnistudio Document Generation.
Salesforce Document Generation
Template Design: Design templates in Microsoft Word and PowerPoint.
Template Migration: Export and import document templates between Salesforce orgs, for deployment across environments. However, export and import isn’t supported with Microsoft 365 add-in.
Template Design Tools: Use the DocGen Designer within Salesforce or leverage the integration with Microsoft 365 for template creation (only with Salesforce Contracts).
Data Mapping, Transformation, and Merging: Automatically populate templates with data from Salesforce records or other JSON sources. Data mapping involves selecting specific data fields from source objects. This mapped data can then undergo transformation, where formulas are applied to modify the data as needed. Finally, data merging automatically populates the document template by replacing designated tokens with the mapped and transformed data. Omnistudio and Omnistudio for managed packages support data mappers for these processes.
Multiple Output Formats: Generate documents in .docx, .pptx, and .pdf formats.
Server-Side Generation: An asynchronous process optimized for generating large, complex documents and handling batch requests. This occurs on Salesforce's Hyperforce infrastructure, and the generated documents are stored back in your Salesforce org. See Hourly and Daily Org Limits.
Batch Processing: Group multiple document generation requests for efficient handling.
Customization: Use sample Omniscript, or Apex classes to automate your document generation steps, or create your own tailored solutions.
Integration with Salesforce Contracts: Designed to manage contract document versions throughout their lifecycle.
NOTE Client-Side document generation isn’t supported.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_what_can_you_do_three.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
