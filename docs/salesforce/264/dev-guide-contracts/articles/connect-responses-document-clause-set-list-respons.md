---
page_id: connect-responses-document-clause-set-list-respons
title: Document Clause Set List Response
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-document-clause-set-list-respons.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-responses
legacy_page_id: connect_responses_document_clause_set_list_respons.htm
fetched_at: 2026-11-29
---

# Document Clause Set List Response

Output representation for the list of document clause set.

## Properties

| Property Name | Type | Description | Filter Group and Version | Available Version |
| --- | --- | --- | --- | --- |
| `documentClauseSets` | [Document Clause Set Response[]](./connect-responses-document-clause-set-respons.md) | The list of document clause set. | Small, 57.0 | 57.0 |

## JSON Example

```
{
  "documentClauseSets": [
    {
      "id": "123",
      "name": "Governing Law",
      "category": "00x40Axgdg0538F",
      "categoryName": "Confidential",
      "defaultLanguage": "English",
      "status": "Active"
    },
    {
      "id": "124",
      "name": "Governing Market Place",
      "category": "00x40Axgdg0538F",
      "categoryName": "Confidential",
      "defaultLanguage": "English",
      "status": "Active"
    }
  ]
}
```

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-document-clause-set-list-respons.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
