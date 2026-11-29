---
page_id: connect-requests-envelope-void-reques
title: Envelope Void Input
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-requests-envelope-void-reques.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-requests
legacy_page_id: connect_requests_envelope_void_reques.htm
fetched_at: 2026-11-29
---

# Envelope Void Input

Input to get void envelope related details.

## Properties

| Name | Type | Description | Required or Optional | Available Version |
| --- | --- | --- | --- | --- |
| `senderEmail` | String | Refers to the email of the user who initiated the voiding. | Optional | 56.0 |
| `voidedReason` | String | Reason for which the envelope is being voided. | Required | 56.0 |

## JSON Example

```
{
    "voidedReason": "",//required
    "senderEmail": ""
}
```

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-requests-envelope-void-reques.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
