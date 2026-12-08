---
page_id: connect-responses-extraction-context-mapping
title: Extraction Context Mapping
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-extraction-context-mapping.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-responses
legacy_page_id: connect_responses_extraction_context_mapping.htm
fetched_at: 2026-11-29
---

# Extraction Context Mapping

Output representation of mapping details within an extraction context, used to associate extracted data with specific system entities.

## Properties

| Property Name | Type | Description | Filter Group and Version | Available Version |
| --- | --- | --- | --- | --- |
| `id` | String | ID of the extraction context mapping. | Small, 61.0 | 61.0 |
| `name` | String | Name of the extraction context mapping. | Small, 61.0 | 61.0 |

## Sample Response

```
{
  "id": "a3k5g000000QyRSAA0",
  "name": "Contract Mapping"
}
```

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-extraction-context-mapping.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
