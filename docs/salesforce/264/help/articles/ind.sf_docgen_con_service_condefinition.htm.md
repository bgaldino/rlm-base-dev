---
article_id: ind.sf_docgen_con_service_condefinition.htm
title: Context Definition for Document Generation
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_con_service_condefinition.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_con_service_docgen_one.htm
fetched_at: 2026-12-17
---

# Context Definition for Document Generation

Define a reusable data structure for document templates by creating context definitions. These definitions organize Salesforce business data into nodes and attributes, capture relationships such as primary and related objects, and map the information into a structured JSON format. The mapped data provides token values used in document generation.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions

For example, to generate a contract document with line items, the context definition must include Contract as the primary node and ContractLine as a child node. Map these nodes to the corresponding Contract and SalesContractLine entities their attributes mapped accordingly. You can also map attributes from related entities, for instance, map the attribute Contract.AccountName to the field Contract.Account.Name, where Account is a reference field on the Contract object. Attributes such as Contract.StartDate, Account.Name, and Contact.Email are defined in the structure and later referenced as tokens in the template.

Create a Context Definition for Document Generation
Map primary and related objects with their attributes. These mappings make Salesforce data available as tokens for document templates.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_con_service_condefinition.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
