---
article_id: ind.dpe_best_practice_sync.htm
title: Data Processing Engine Best Practices for Data Sync in CRM Analytics
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_best_practice_sync.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_best_practice.htm
fetched_at: 2026-12-17
---

# Data Processing Engine Best Practices for Data Sync in CRM Analytics

After a batch job is created to run a Data Processing Engine definition with CRM Analytics runtime, new and updated records from since the last run are synced in CRM Analytics. To optimize the data sync process during definition runs, adopt a data sync strategy that works best of your company.

REQUIRED EDITIONS
View supported editions.
Frequency

Based on your org's daily data volumes, you can adopt either of these incremental data sync strategies for objects that are used as data sources in definitions:

FREQUENCY	BEST FOR
Hourly	When more than 2 million records are created or updated every hour.
Daily	When less than 2 million records are created or updated every hour.

During peak business periods, such as festive seasons and financial year-ends, you can run manual full syncs daily or weekly. CRM Analytics also provides the option for scheduled periodic full syncs. Full syncs help ensure data integrity and reduce data drift.

Historical Data Filtering

Based on the data protection and privacy regulations of your region, you may need to store customer data for an extended period of time. To make sure that Data Processing Engine definitions don't consider historical data that isn't eligible for transformation, set up data sync filters for objects to make sure definition runs ignore unnecessary data.

SEE ALSO
Schedule, Run, and Monitor Data Sync
Filter Local Data Synced to CRM Analytics

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_best_practice_sync.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
