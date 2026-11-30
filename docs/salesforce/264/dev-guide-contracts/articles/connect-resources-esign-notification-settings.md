---
page_id: connect-resources-esign-notification-settings
title: E-signature Notification
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-esign-notification-settings.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: connect-resources-docgen-resources
legacy_page_id: connect_resources_esign_notification_settings.htm
fetched_at: 2026-11-29
---

# E-signature Notification

Get e-signature notification settings.

## Resource

```
/connect/e-sign/notification-settings
```

## Available Version

56.0

## HTTP Methods

GET

## Example

```
https://YOUR_INSTANCE.salesforce.com/services/data/v56.0/connect/e-sign/notification-settings?sourceObjectId=<sourceObjectId>
```

## Request Parameters for GET

| Parameter Name | Type | Description | Required or Optional | Available Version |
| --- | --- | --- | --- | --- |
| `sourceObjectId` | String | Object ID of the document. | Required | 56.0 |

## Response Body for GET

[Notification Setting Response](./connect-responses-notification-setting-respons.md)

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-esign-notification-settings.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
