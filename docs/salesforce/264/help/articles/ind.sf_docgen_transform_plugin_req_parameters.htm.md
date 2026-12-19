---
article_id: ind.sf_docgen_transform_plugin_req_parameters.htm
title: Required Input and Output Parameters
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_transform_plugin_req_parameters.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_transform_plugin_create.htm
fetched_at: 2026-12-17
---

# Required Input and Output Parameters

Understand the input and output contract for the Context Service transform plug-in.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions
Required Input

Document generation passes token data automatically by using a contract.

INPUT KEY	DESCRIPTION	REQUIRED	NOTES
TokenData	Context Service returns token data as a JSON string.	Yes	

You can’t pass parameters, such as startTime, endTime, flags, or IDs.

All logic derives from values present in the token data.

Required Output

Document generation expects the transform plug-in to return token data in a specific structure.

OUTPUT KEY	DESCRIPTION	REQUIRED	NOTES
TokenData	Transformed token data returns as a JSON string.	Yes	If the plug-in doesn’t return a valid JSON string under the TokenData key, document generation fails.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_transform_plugin_req_parameters.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
