---
page_id: connect-requests-envelope-send-notification-reques
title: Envelope Notification Input
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-requests-envelope-send-notification-reques.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-requests
legacy_page_id: connect_requests_envelope_send_notification_reques.htm
fetched_at: 2026-11-29
---

# Envelope Notification Input

Input to get notification information for e-signature.

## Properties

| Name | Type | Description | Required or Optional | Available Version |
| --- | --- | --- | --- | --- |
| `expirations` | [Envelope Send Notification​Expirations Request](./connect-requests-envelope-send-notification-expirations-reques.md) | Expiration settings. | Optional | 56.0 |
| `reminders` | [Envelope Send Notification ​Reminders Request](./connect-requests-envelope-send-notification-reminders-reques.md) | Reminder settings. | Optional | 56.0 |
| `useAccountDefaults` | Boolean | Indicates whether or not the account defaults for notifications must be used by the envelope [ true | false ]. | Optional | 56.0 |

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-requests-envelope-send-notification-reques.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
