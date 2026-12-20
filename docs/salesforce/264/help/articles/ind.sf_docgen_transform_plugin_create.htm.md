---
article_id: ind.sf_docgen_transform_plugin_create.htm
title: Create a Context Service Transform Plug-In
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_transform_plugin_create.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_transform_plugin.htm
fetched_at: 2026-12-17
---

# Create a Context Service Transform Plug-In

Build hierarchies, group related records, or perform custom calculations by creating a custom Apex class that transforms token data before document generation.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions
USER PERMISSIONS NEEDED
To create a transform plug-in:	DocGen Designer

Before you begin:

Define and validate the context definition and mapping. See Context Service for Document Generation.
Understand the JSON structure of the token data returned by the context service.
Make sure that you’ve mapped all referenced attributes.
Create an Apex class that implements ind_docgen_api.OpenInterface.
For invokeMethod, route the the transformTokenData method name.
Read the TokenData value from the input map.
Transform the token data.
Write the transformed TokenData value to the output map.
Deploy your Apex class.

Make sure that the document template uses the context service as the token mapping method. See Associate a Transform Plug-In with a Document Template.

Transform Plug-In Requirements
Review required and optional configuration for the context service transform plug-in.
Required Input and Output Parameters
Understand the input and output contract for the Context Service transform plug-in.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_transform_plugin_create.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
