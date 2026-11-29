---
page_id: connect-resources-data-true-up-resources
title: Data True-Up Resources
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-data-true-up-resources.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-resources
legacy_page_id: connect_resources_data_true_up_resources.htm
fetched_at: 2026-11-29
---

# Data True-Up Resources

Keep contract documents and Salesforce records perfectly aligned by synchronizing token values between them. From the Microsoft 365 add-in, you can pull the latest data from Salesforce into the document or push the document changes back to the Salesforce record. This simple, two-way process ensures that your information is always consistent across both locations, preventing data mismatches.

The available resource is:

| Resource | Description |
| --- | --- |
| [`/connect/content-link/load`](./connect-resources-contentlink-load.md) | Fetches the content data for a specified reference ID or set of content link IDs. |
| [`/connect/content-link/data-sync`](./connect-resources-contentlink-data-sync.md) (POST) | Synchronize and save the updated values for a specified reference ID and a set of content link IDs. |

- 

**[Content Link Load (POST)](./connect-resources-contentlink-load.md)**

Fetches the content data for a specified reference ID or set of content link IDs.

- 

**[Data Sync (POST)](./connect-resources-contentlink-data-sync.md)**

Synchronize and save the updated values for a specified reference ID and a set of content link IDs.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-data-true-up-resources.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
