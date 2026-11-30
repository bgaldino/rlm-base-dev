---
page_id: connect-requests-extraction-context-mapping-input
title: Extraction Context Mapping Input
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-requests-extraction-context-mapping-input.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-requests
legacy_page_id: connect_requests_extraction_context_mapping_input.htm
fetched_at: 2026-11-29
---

# Extraction Context Mapping Input

Input representation of a extraction context mapping.

## Properties

| Name | Type | Description | Required or Optional | Available Version |
| --- | --- | --- | --- | --- |
| `context​AttributeMapping` | [Extraction Context Attribute Mapping Input[]](./connect-requests-extraction-context-attribute-mapping-input.md) | List of attributes and their mappings. | Yes | 61.0 |
| `context​UseCase​Mapping` | [Extraction Context Use Case Mapping Input](./connect-requests-extraction-context-use-case-mapping-input.md) | Details of the use case for which the mapping is defined. | Yes | 61.0 |

## JSON Example

```
{
  "ContextUsecaseMapping": {
    "templateName": "ContractExtractionTemplate",
    "contextDefinitionDeveloperName": "ContractExtractionContextDefinition",
    "mappingName": "ContractExtractionMappingName",
    "targetObject": "Contract",
    "recordType": "CLM",
    "additionalUseCaseInput": "{\"ModelName\":\"OpenAI\"}"
  },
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

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-requests-extraction-context-mapping-input.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
