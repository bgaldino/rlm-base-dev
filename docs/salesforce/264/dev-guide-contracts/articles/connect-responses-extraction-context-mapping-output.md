---
page_id: connect-responses-extraction-context-mapping-output
title: Extraction Context Mapping
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-extraction-context-mapping-output.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-responses
legacy_page_id: connect_responses_extraction_context_mapping_output.htm
fetched_at: 2026-11-29
---

# Extraction Context Mapping

Output representation of extraction context mapping.

## Properties

| Property Name | Type | Description | Filter Group and Version | Available Version |
| --- | --- | --- | --- | --- |
| `context​Attribute​Mapping` | [Context Attribute Mapping[]](./connect-responses-extraction-context-attribute-mapping.md) | List of extraction context attribute mappings.. | Small, 61.0 | 61.0 |
| `context​UseCase​Mapping` | [Extraction Context Use Case Mapping](./connect-responses-extraction-context-use-case-mapping.md) | Details of extraction context use case mapping. | Small, 61.0 | 61.0 |
| `context​UseCase​Mapping​Id` | String | Record ID of the context use case mapping. | Small, 61.0 | 61.0 |
| `isSuccess` | Boolean | Indicates whether the retrieval of mapping was successful (`true`) or not `false`. | Small, 61.0 | 61.0 |

## Sample Response

```
{
  "contextUseCaseMapping": {
    "templateName": "ContractExtractionTemplate",
    "targetObject": "Contract",
    "recordType": "CLM",
    "contextDefinitionName": {
      "id": "11Oxx0000007MnhEAE",
      "developerName": "David Taylor",
      "name": "Dav"
    },
    "contextMapping": {
      "id": "11Oxx0000007MnhEAE",
      "name": "David Taylor"
    },
    "additionalUseCaseInput": "{\"ModelName\":\"OpenAI\"}"
  },
  "contextAttributeMapping": [
    {
      "attributeName": "ContractName",
      "attributeId": "11nxx000001hOozAAE",
      "targetObjectField": "Contract",
      "description": "extract startDate from the document",
      "isCustom": false
    },
    {
      "attributeName": "ContractCustomField",
      "attributeId": "11nxx000001hOozAAE",
      "targetObjectField": "Contract",
      "description": "extract startDate from the document",
      "isCustom": true
    },
    {
      "attributeName": "Description",
      "attributeId": "11nxx000001hOozAAE",
      "targetObjectField": "Contract",
      "description": "extract startDate from the document",
      "isCustom": false
    }
  ],
  "isSuccess": true,
  "contextUseCaseMappingId": "ContextUseCaseMappingId"
}
```

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-extraction-context-mapping-output.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
