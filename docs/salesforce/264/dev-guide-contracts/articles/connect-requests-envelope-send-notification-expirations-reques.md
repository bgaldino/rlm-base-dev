---
page_id: connect-requests-envelope-send-notification-expirations-reques
title: Envelope Notification Expiration Input
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-requests-envelope-send-notification-expirations-reques.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-requests
legacy_page_id: connect_requests_envelope_send_notification_expirations_reques.htm
fetched_at: 2026-11-29
---

# Envelope Notification Expiration Input

Input to get notification expiration information.

## Properties

| Name | Type | Description | Required or Optional | Available Version |
| --- | --- | --- | --- | --- |
| `expireAfter` | String | An integer specifying the number of days that a sent envelope remains active before it expires. | Optional | 56.0 |
| `expireEnabled` | String | Indicates whether or not the envelope is no longer available for signing after the specified number of days after it was sent. | Optional | 56.0 |
| `expireWarn` | String | Integer that specifying the number of days before the envelope expires that an expiration warning email is sent to the recipient; if set to 0 (zero), no warning email is sent. | Optional | 56.0 |

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-requests-envelope-send-notification-expirations-reques.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
