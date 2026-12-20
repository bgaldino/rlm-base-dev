---
article_id: ind.dpe_check_definition_issues_recipe.htm
title: Learn About Issues in Your Data Processing Engine Definition by Using CRM Analytics (CRMA) Recipe
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_check_definition_issues_recipe.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_monitor_crma.htm
fetched_at: 2026-12-17
---

# Learn About Issues in Your Data Processing Engine Definition by Using CRM Analytics (CRMA) Recipe

Use the Data Manager to determine why a definition isn’t writing back results.The definition's design or the data available in the org can cause the issues.

REQUIRED EDITIONS
View supported editions.
USER PERMISSIONS
NEEDED
To access Data Manager:	View permissions information.

After the data is synced from your definition's source objects, a recipe is created to process the records.

TIP Any changes that you make to the recipe don’t affect the definition or the run in progress. The recipe is automatically deleted after the run starts writing back results. To save the recipe and triage the issues after the run completes, run the definition in the Save Recipe and its Output Records debug mode.
From the App Launcher, find and select Data Manager.
Switch to the Recipes tab.
The recipes for Data Processing Engine definition runs are named by using this convention: DPE_{ID of the batch job used to run the definition}.
Open the recipe of the definition that you want to investigate.
On the confirmation window, click Yes, Fix It.
Review the records that each node processed. This review can help you determine whether the issue is due to your definition’s design or the org’s data.
EXAMPLE

The oldest Account record in an org was created on March 17, 2020. A filter node in the definition is trying to filter all Account records created before 2019. When the definition is run, no Account records are filtered because none of them match the filter criteria. So, the user looks at the filter node in the recipe. The user recognizes that results aren’t written back because the filter node doesn’t make any Account record available for processing in subsequent nodes.

SEE ALSO
Clean, Transform, and Load Data with Data Prep

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_check_definition_issues_recipe.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
