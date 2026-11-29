---
page_id: connect-resources-document-recipient
title: Document Recipient (GET)
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-document-recipient.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: connect-resources-customer-community-user
legacy_page_id: connect_resources_document_recipient.htm
fetched_at: 2026-11-29
---

# Document Recipient (GET)

Fetch recipient status for contract document versions to monitor e-signature progress and identify decline reasons.

## Resource

```
/connect/clm/cc/documentRecipient
```

## Example

```
https://YOUR_INSTANCE.salesforce.com/services/data/v68.0/connect/clm/cc/documentRecipient?contractDocumentVersion=11nxx000001hOozAAE
```

## Available Version

61.0

## HTTP Methods

GET

## Request Parameters for GET

| Parameter Name | Type | Description | Required or Optional | Available Version |
| --- | --- | --- | --- | --- |
| `contract​Document​VersionId` | String | Record ID of the contract document version. | Required | 61.0 |

## Response Body for GET

[Document Recipient Status](./connect-responses-document-recipient-status-c-c.md)

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-document-recipient.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
