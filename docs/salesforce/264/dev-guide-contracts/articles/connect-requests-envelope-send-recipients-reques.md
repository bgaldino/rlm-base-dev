---
page_id: connect-requests-envelope-send-recipients-reques
title: Envelope Recipients Input
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-requests-envelope-send-recipients-reques.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-requests
legacy_page_id: connect_requests_envelope_send_recipients_reques.htm
fetched_at: 2026-11-29
---

# Envelope Recipients Input

Input to get different recipients list.

## Properties

| Name | Type | Description | Required or Optional | Available Version |
| --- | --- | --- | --- | --- |
| `carbonCopies` | [Envelope Send ​Recipient​ Detail Request[]](./connect-requests-envelope-send-recipient-detail-reques.md) | Carbon copy user details. | Optional | 56.0 |
| `certifiedDeliveries` | [Envelope Send ​Recipient​ Detail Request[]](./connect-requests-envelope-send-recipient-detail-reques.md) | Certificate deliveries details. | Optional | 56.0 |
| `inPersonSigners` | [Envelope Send ​Recipient​ Detail Request[]](./connect-requests-envelope-send-recipient-detail-reques.md) | In person signer details. | Optional | 56.0 |
| `signers` | [Envelope Send ​Recipient​ Detail Request[]](./connect-requests-envelope-send-recipient-detail-reques.md) | Array of signer details. | Required | 56.0 |

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-requests-envelope-send-recipients-reques.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
