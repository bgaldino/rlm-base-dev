---
page_id: connect-responses-document-generation-process-status
title: Document Generation Process Status
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-document-generation-process-status.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-responses
legacy_page_id: connect_responses_document_generation_process_status.htm
fetched_at: 2026-11-29
---

# Document Generation Process Status

Status of the document generation process.

| Property Name | Type | Description | Filter Group and Version | Available Version |
| --- | --- | --- | --- | --- |
| `contentDocuments` | [Document Response[]](./connect-responses-content-document.md) | List of generated content document details related to the contract document version. | Big, 56.0 | 56.0 |
| `contractDocument​VersionId` | String | ID of the contract document version. | Small, 56.0 | 56.0 |
| `documentGeneration​ProcessId` | String | ID of the document generation process. | Small, 56.0 | 56.0 |
| `name` | String | Name of the contract document. | Small, 56.0 | 56.0 |
| `responseText` | String | Response text. | Small, 56.0 | 56.0 |
| `status` | String | Status of the document generation process. | Small, 56.0 | 56.0 |

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-document-generation-process-status.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
