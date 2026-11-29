---
page_id: connect-requests-extraction-context-attribute-mapping-input
title: Extraction Context Attribute Mapping Input
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-requests-extraction-context-attribute-mapping-input.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-requests
legacy_page_id: connect_requests_extraction_context_attribute_mapping_input.htm
fetched_at: 2026-11-29
---

# Extraction Context Attribute Mapping Input

Input representation of attribute mappings used in the extraction context.

## Properties

| Name | Type | Description | Required or Optional | Available Version |
| --- | --- | --- | --- | --- |
| `attribute​Id` | String | ID of the context attribute mapping required for update. | Required | 61.0 |
| `description` | String | Description of what the attribute maps to. | Optional | 61.0 |

## JSON Example

```
{
  "contextAttributeMapping": [
    {
      "attributeId": "11nxx000001hOozAAE",
      "description": "extract startDate from the document"
    },
    {
      "attributeId": "11nxx000001hOozAAV",
      "description": "extract startDate from the document"
    },
    {
      "attributeId": "11nxx000001hOozAAR",
      "description": "extract startDate from the document"
    }
  ]
}
```

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-requests-extraction-context-attribute-mapping-input.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
