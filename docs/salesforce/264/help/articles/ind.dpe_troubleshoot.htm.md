---
article_id: ind.dpe_troubleshoot.htm
title: Troubleshoot Design Errors
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_troubleshoot.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_run_error_analysis.htm
fetched_at: 2026-12-17
---

# Troubleshoot Design Errors

A definition can fail during design or when you activate it. Learn how to resolve common design issues.

REQUIRED EDITIONS
View supported editions.
Fixes for Design Errors
ISSUE	RESOLUTION
Activating a definition, or activating a definition created from a template definition, returns an error.	

You don't have access to one or more objects specified as data sources or writeback objects. Verify these requirements:

The required Setup objects are enabled (for example, from Setup in Order Settings, the Order object must be enabled)
The specified objects are available in your org; and you have Read and Create permissions for the objects.

A definition can't be deactivated.	

This issue occurs when one or more of the definition's runs are in progress. You can't deactivate a definition while one of its runs is in progress.

From Setup, find and select Monitor Workflow Services.
Confirm that the definition's runs are no longer In Process.
Deactivate the definition.

A definition can't be opened because a data source object doesn't exist.	

This issue occurs when someone deletes or renames the Salesforce object, dataset, or Data Lake object that's part of the data source.

To restore a Salesforce object or dataset: add it back to the data source node, and try again.
To restore a Data Lake object: add a Data Lake object with the same name and fields as before, and try again.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_troubleshoot.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
