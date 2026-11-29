---
page_id: connect-resources-extraction-context-mappings-get-delete-patch
title: Extraction Context Mappings (DELETE, GET, PATCH)
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-extraction-context-mappings-get-delete-patch.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: connect-resources-context-mapping-parent
legacy_page_id: connect_resources_extraction_context_mappings_get_delete_patch.htm
fetched_at: 2026-11-29
---

# Extraction Context Mappings (DELETE, GET, PATCH)

Delete extraction context mapping details based on the specified context use case mapping ID. Get extraction context mapping details based on the specified context use case mapping ID. Update extraction context mapping details based on the specified context use case mapping ID.

## Resource

```
/connect/clm/extraction-context-mappings/${contextUseCaseMappingId}
```

## Available Version

61.0

## HTTP Methods

DELETE GET PATCH

## Example for DELETE

```
https://YOUR_INSTANCE.salesforce.com/services/data/v68.0/connect/clm/extraction-context-mappings/11jSB000002XTWjYAO
```

## Example for GET

```
https://YOUR_INSTANCE.salesforce.com/services/data/v68.0/connect/clm/extraction-context-mappings/11jSB000002XTWjYAO
```

## Example for PATCH

```
https://YOUR_INSTANCE.salesforce.com/services/data/v68.0/connect/clm/extraction-context-mappings/11jSB000002XTWjYAO
```

## Response Body for GET

[Extraction Context Mapping](./connect-responses-extraction-context-mapping-output.md)

## Request Body for PATCH

**JSON Example**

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

**Properties**

| Name | Type | Description | Required or Optional | Available Version |
| --- | --- | --- | --- | --- |
| `context​AttributeMapping` | [Extraction Context Attribute Mapping Input[]](./connect-requests-extraction-context-attribute-mapping-input.md) | List of attributes and their mappings. | Yes | 61.0 |
| `context​UseCase​Mapping` | [Extraction Context Use Case Mapping Input](./connect-requests-extraction-context-use-case-mapping-input.md) | Details of the use case for which the mapping is defined. | Yes | 61.0 |

## Response Body for PATCH

[Extraction Context Mappings](./connect-responses-extraction-context-mappings-output.md)

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-extraction-context-mappings-get-delete-patch.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
