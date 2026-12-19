---
article_id: ind.sf_docgen_transform_plugin_requirements.htm
title: Transform Plug-In Requirements
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_transform_plugin_requirements.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_transform_plugin_create.htm
fetched_at: 2026-12-17
---

# Transform Plug-In Requirements

Review required and optional configuration for the context service transform plug-in.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions
Mandatory and Optional Configurations
AREA	REQUIREMENT	MANDATORY	NOTES
Token mapping method	Context Service	Yes	The transform plug-in runs only with context service.
Apex class	Custom Apex class	Yes	Required to implement transformation logic.
Interface	ind_docgen_api.OpenInterface	Yes	Required interface for DocGen invocation.
Method routing	invokeMethod → transformTokenData	Yes	DocGen calls the method by name.
Input key	TokenData	Yes	Pass as a JSON string.
Output key	TokenData	Yes	Requires to return a valid JSON as a string.
Context Filter	Selected filter	No	Filters run before transformation.
Error handling	JSON validation	Recommended	Prevents failures at run time.
Guardrails	Follow recommended limits for tokens, data size, and transformations	No	Salesforce enforces limits to ensure efficient use of shared resources in a multitenant environment. See Execution Governors and Limits.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_transform_plugin_requirements.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
