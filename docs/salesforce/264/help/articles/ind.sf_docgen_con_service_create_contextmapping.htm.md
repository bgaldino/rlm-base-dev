---
article_id: ind.sf_docgen_con_service_create_contextmapping.htm
title: Create a Context Mapping for Document Generation
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_con_service_create_contextmapping.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_con_service_contextmapping.htm
fetched_at: 2026-12-17
---

# Create a Context Mapping for Document Generation

Configure a context mapping to link nodes and attributes from your context definition to Salesforce fields and objects. These mappings allow document templates to populate tokens with runtime values from related records.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions
USER PERMISSIONS NEEDED
To create Context Mappings:	DocGen Designer

Prerequisite: Before you create a context mapping, make sure your context definition is complete and saved.

From Setup, in the Quick Find box, find and select Context Mappings.
Select the context definition that you want to add a mapping to.
On the Context Definition Details page, go to the Map Data tab, and click Add Mapping.
Specify the mapping details for hydration mapping.
Give your mapping a name.
Provide a Description. Enter additional details about the context mapping if necessary.
To set this mapping as your default, select Mark as Default.
At least one hydration mapping must be set as default under each context definition.
Click Next.
To determine the mapping type, select Hydration as the mapping intent.
To begin mapping, click Map.
You’re directed to the Context Mapping builder page to begin mapping your nodes and attributes.
To continue mapping, seeAdd Context Mapping.
Save your changes.

After defining your context mapping and its structure, return to the context definition and activate it so it can be used in your document template.

SEE ALSO
Map Context Definitions
Activate a Context Definition
Example: Generating a Contract Document by Using Context Service
Example: Generating a Proposal from a Quote by Using Context Service

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_con_service_create_contextmapping.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
