---
page_id: connect-resources-document-clause-sets
title: Document Clause Sets
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-document-clause-sets.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: connect-resources-clause-library-resources
legacy_page_id: connect_resources_document_clause_sets.htm
fetched_at: 2026-11-29
---

# Document Clause Sets

Get document clause sets as per specified filters.

## Resource

```
/connect/clause-library/document-clause-sets
```

## Example URI

```
https://YOUR_INSTANCE.salesforce.com/services/data/68.0/connect/clause-library/document-clause-sets
```

## Available Version

57.0

## HTTP Methods

GET

## Query Parameters for GET

| Parameter Name | Type | Description | Required or Optional | Available Version |
| --- | --- | --- | --- | --- |
| `category` | String | The comma-separated category values used for filtering. | Required | 57.0 |
| `defaultLanguage` | String | The comma-separated language values used for filtering. | Required | 57.0 |
| `name` | String | The name of the clause set used for filtering. | Required | 57.0 |
| `status` | String | The comma-separated status values used for filtering. | Required | 57.0 |

## Response Body for GET

[Document Clause Set List Response](./connect-responses-document-clause-set-list-respons.md)

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-document-clause-sets.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
