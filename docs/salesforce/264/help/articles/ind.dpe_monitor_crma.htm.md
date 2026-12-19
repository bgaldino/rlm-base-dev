---
article_id: ind.dpe_monitor_crma.htm
title: Find Issues with Data Processing Engine Definition Runs in CRM Analytics (CRMA)
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_monitor_crma.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_monitor.htm
fetched_at: 2026-12-17
---

# Find Issues with Data Processing Engine Definition Runs in CRM Analytics (CRMA)

During a definition's run on CRMA, data from the definition's data sources are synced and then a recipe transforms the data in CRMA. When a run fails or the results are incorrect, you can find the reasons behind the issues in CRMA.

Track CRM Analytics (CRMA) Data Sync Status of Definition Runs
When you run a definition, the data sync jobs run to extract data from each Salesforce object that’s selected as a data source. For example, if the definition pulls data from the Opportunity and Account objects, a separate data sync appears for each object. After the data syncs are complete, the definition runs. To view the status of data syncs and Data Processing Engine definitions, use the Monitor tab on Data Manager.
Learn About Issues in Your Data Processing Engine Definition by Using CRM Analytics (CRMA) Recipe
Use the Data Manager to determine why a definition isn’t writing back results.The definition's design or the data available in the org can cause the issues.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_monitor_crma.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
