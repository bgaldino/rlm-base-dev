---
page_id: connect-resources-contracts
title: Contracts (PATCH, POST)
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-contracts.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: connect-resources-clm-resources
legacy_page_id: connect_resources_contracts.htm
fetched_at: 2026-11-29
---

# Contracts (PATCH, POST)

Update and create contracts using the object ID.

## Resource

```
/connect/clm/contract
```

## Available Version

56.0

## HTTP Methods

PATCH, POST

## Example for PATCH

```
https://YOUR_INSTANCE.salesforce.com/services/data/v56.0/connect/clm/contract
```

## Example for POST

```
https://YOUR_INSTANCE.salesforce.com/services/data/v56.0/connect/clm/contract
```

## Request Body

**JSON Example for Creating and Updating Contract**

```
{
"sourceObjectId" : "006xx000001a4KaAAI",
"templateName" : "Value1",
"isAutoDocgenRequired" :true/false
}
```

**Properties**

| Name | Type | Description | Required or Optional | Available Version |
| --- | --- | --- | --- | --- |
| `isAutoDocgenRequired` | Boolean | Specifies whether automatic document generation is required or not. | Required | 56.0 |
| `recordTypeName` | String | Contract record type name. | Optional | 56.0 |
| `sourceObjectId` | String | Source record ID. | Required | 56.0 |
| `templateName` | String | Document template name for document generation. | Optional | 56.0 |

## Response Body

[Contract Output Response Representation](./connect-responses-contract-output-response.md)

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-contracts.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
