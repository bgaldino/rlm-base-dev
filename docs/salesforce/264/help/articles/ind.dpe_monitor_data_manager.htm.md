---
article_id: ind.dpe_monitor_data_manager.htm
title: Track CRM Analytics (CRMA) Data Sync Status of Definition Runs
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_monitor_data_manager.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_monitor_crma.htm
fetched_at: 2026-12-17
---

# Track CRM Analytics (CRMA) Data Sync Status of Definition Runs

When you run a definition, the data sync jobs run to extract data from each Salesforce object that’s selected as a data source. For example, if the definition pulls data from the Opportunity and Account objects, a separate data sync appears for each object. After the data syncs are complete, the definition runs. To view the status of data syncs and Data Processing Engine definitions, use the Monitor tab on Data Manager.

REQUIRED EDITIONS
View supported editions.
USER PERMISSIONS
NEEDED
To view Data Manager:	View permissions information.
NOTE During a definition's run, Data Processing Engine replicates source Salesforce object data into temporary datasets in CRM Analytics so the recipe can process it. These replicated datasets count toward your org's total dataset row limit, even when the definition writes results back to a Salesforce object rather than to a dataset. The replicated datasets are listed as connected data assets named after the source object (for example, Account or Event) and are accessible from the Connections tab in Data Manager under SFDC_LOCAL. The row storage limit applies only to input rows when source data is replicated into CRM Analytics. Output rows written back to a Salesforce object are governed by a separate output limit over a rolling 24-hour window.
From the App Launcher, find and select Data Manager, and then click Data Manager.
Monitor the data sync jobs for each Salesforce object that’s selected as a data source.
Monitor the status of the Data Processing Engine definition.
The Data Processing Engine definition runs after the data sync jobs complete. The Monitor tab shows the definition's run as a Recipe job type. When the run completes, the recipe is removed from the Monitor tab.

To track the status and details of a definition's run, go to Monitor Workflow Services.

SEE ALSO
Run Jobs to Create and Refresh Datasets

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_monitor_data_manager.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
