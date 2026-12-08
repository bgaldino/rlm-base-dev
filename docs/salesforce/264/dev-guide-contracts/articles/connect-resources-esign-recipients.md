---
page_id: connect-resources-esign-recipients
title: E-signature Recipients
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-esign-recipients.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: connect-resources-docgen-resources
legacy_page_id: connect_resources_esign_recipients.htm
fetched_at: 2026-11-29
---

# E-signature Recipients

Get list of e-signature recipients.

## Resource

```
/connect/e-sign/recipients
```

## Available Version

56.0

## HTTP Methods

GET

## Example

```
https://YOUR_INSTANCE.salesforce.com/services/data/v56.0/connect/e-sign/recipients?sourceObjectId=<sourceObjectId>&recipientSelector=<recipientCustomClassName>
```

## Request Parameters for GET

| Parameter Name | Type | Description | Required or Optional | Available Version |
| --- | --- | --- | --- | --- |
| `recipientSelector` | String | Create a list of recipients that receive the DocuSign envelope for signing or viewing for a custom object. | Optional | 56.0 |
| `sourceObjectId` | String | Object Id of the document. | Optional | 56.0 |

## Response Body for GET

[Recipient List Response](./connect-responses-recipient-list-respons.md)

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-esign-recipients.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
