---
article_id: ind.sf_docgen_con_service_create_condefinition.htm
title: Create a Context Definition for Document Generation
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_con_service_create_condefinition.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_con_service_condefinition.htm
fetched_at: 2026-12-17
---

# Create a Context Definition for Document Generation

Map primary and related objects with their attributes. These mappings make Salesforce data available as tokens for document templates.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions
USER PERMISSIONS NEEDED
To create Context Definitions:	DocGen Designer
NOTE To add or update nodes, deactivate the context definition first. After making changes, go to the context mapping page and click Update SObject Mapping to refresh the mappings. Then, open the mapping and edit the Input Mapping. Make sure the input mapping names match the attribute names. If they don’t match, data for those attributes won’t be hydrated.
From Setup, in the Quick Find box, find and select Context Definitions.
Create a context definition.
Click New.
Enter a Label and API Name.
Select a Primary Object.
Save your changes.
Add mappings to your context definition:
On the Related tab, create context definition object mappings to define relationships between the primary object and related objects.
For example, Account from Contract.
For each object mapping, add Field Mappings to specify which fields is to be made available in the template.
For example, Account Name, Contract Term.
Save your changes.
The context definition remains inactive until you activate it manually.

After you complete both the context definition and its mapping, go back to the context definition record and activate it. Activate the context definition so that you can select it during document template creation.

SEE ALSO
Context Definitions
Create a Context Definition
Example: Generating a Contract Document by Using Context Service
Example: Generating a Proposal from a Quote by Using Context Service

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_con_service_create_condefinition.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
