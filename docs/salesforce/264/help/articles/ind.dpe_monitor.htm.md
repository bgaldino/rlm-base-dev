---
article_id: ind.dpe_monitor.htm
title: Monitor Data Processing Engine Definition Runs
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_monitor.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_work_with_dpe.htm
fetched_at: 2026-12-17
---

# Monitor Data Processing Engine Definition Runs

Monitor definition runs to review the status of your definition runs. On Monitor Workflow Services, you can analyze key details of definition runs such as count of records processed and written back, analysis of latest and previous runs, and reasons for the failure of the latest runs.

Workflow of Data Processing Engine Definition Runs
A definition's run consists of different stages. The stages include syncing data sources on the definition's runtime platform, transforming data, and writing back results to target objects. The overall workflow remains the same for definitions on CRM Analytics and Data Cloud. Though there are key differences in the resources used to run definitions of each platform.
Track Data Processing Engine Definition Runs in Monitor Workflow Services
On Monitor Workflow Services, each definition run gets a unique Batch Job record. Use the run's batch job to track every aspect of the run while it is in progress and after the run ends. The batch job provides key insights about data transformed during the run, performance, and issues.
Delete Definition Runs
Delete Data Processing Engine definition runs that are complete, failed, or have been canceled. When you delete a run, its tasks are also deleted.
Find Issues with Data Processing Engine Definition Runs in CRM Analytics (CRMA)
During a definition's run on CRMA, data from the definition's data sources are synced and then a recipe transforms the data in CRMA. When a run fails or the results are incorrect, you can find the reasons behind the issues in CRMA.
SEE ALSO
Data Processing Engine Limits and Considerations

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_monitor.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
