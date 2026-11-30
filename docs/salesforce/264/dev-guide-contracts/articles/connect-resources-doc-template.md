---
page_id: connect-resources-doc-template
title: Document Template
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-doc-template.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: connect-resources-clm-resources
legacy_page_id: connect_resources_doc_template.htm
fetched_at: 2026-11-29
---

# Document Template

Get the list of configured templates for a usage type.

## Resource

```
/connect/clm/document-template
```

## Available Version

56.0

## HTTP Methods

GET

## Example for GET

```
https://YOUR_INSTANCE.salesforce.com/services/data/v56.0/connect/clm/document-template?usageType=<usageType>&isActive=<true/false>&type=<>
```

## Request Parameters for GET

| Parameter Name | Type | Description | Required or Optional | Available Version |
| --- | --- | --- | --- | --- |
| `contractId` | String | ID of the contract document. | Optional | 55.0 |
| `isActive` | Boolean | Status of the template. | Required | 55.0 |
| `type` | String | Format of the contract document. For example, `MicrosoftWord`. | Required | 55.0 |
| `usageType` | String | Usage type. For example, `Contract_Life_Cycle_Management`. | Required | 55.0 |

## Response Body for GET

[Template List Representation](./connect-responses-template-list.md)

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-doc-template.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
