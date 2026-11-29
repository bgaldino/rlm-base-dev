---
page_id: connect-responses-document-generate
title: Document Generate
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-document-generate.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-responses
legacy_page_id: connect_responses_document_generate.htm
fetched_at: 2026-11-29
---

# Document Generate

Output Representation of document generation record.

| Property Name | Type | Description | Filter Group and Version | Available Version |
| --- | --- | --- | --- | --- |
| `contentDocuments` | [Document Response](./connect-responses-content-document.md)[] | List of generated content document details associated to the contract document version. | Big, 56.0 | 56.0 |
| `contractDocument​VersionId` | String | Record ID of contract document version. | Small, 56.0 | 56.0 |
| `contractId` | String | Record ID of contract. | Small, 56.0 | 56.0 |
| `jobId` | String | Job ID of generate document process en-queued after contract document version creation. | Small, 56.0 | 56.0 |

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-document-generate.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
