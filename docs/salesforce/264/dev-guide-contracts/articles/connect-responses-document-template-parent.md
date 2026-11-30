---
page_id: connect-responses-document-template-parent
title: Document Template Parent
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-document-template-parent.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-responses
legacy_page_id: connect_responses_document_template_parent.htm
fetched_at: 2026-11-29
---

# Document Template Parent

Output representation of the document template parent record.

| Property Name | Type | Description | Filter Group and Version | Available Version |
| --- | --- | --- | --- | --- |
| `hasMoreVersions` | Boolean | Indicates whether the document template parent record has more draft and archive versions (`true`) or not (`false`). | Small, 60.0 | 60.0 |
| `isActive` | Boolean | Indicates whether the the document template parent record is currently active (`true`) or not (`false`). | Small, 60.0 | 60.0 |
| `lastModifiedDate` | String | Last modified date of the document template parent record. | Small, 60.0 | 60.0 |
| `name` | String | Name of the document template parent record. | Small, 60.0 | 60.0 |
| `namespace` | String | Namespace associated with the document template parent record. | Small, 60.0 | 60.0 |
| `type` | String | Type of the document template parent record. | Small, 60.0 | 60.0 |
| `usageType` | String | Usage type of the document template parent record. | Small, 60.0 | 60.0 |
| `versions` | [Document Template Child](./connect-responses-document-template-child.md)[] | List of versions associated to the document template parent record. | Small, 60.0 | 60.0 |

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-document-template-parent.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
