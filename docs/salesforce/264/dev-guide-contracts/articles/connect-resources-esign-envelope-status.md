---
page_id: connect-resources-esign-envelope-status
title: E-signature Envelope Status
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-esign-envelope-status.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: connect-resources-docgen-resources
legacy_page_id: connect_resources_esign_envelope_status.htm
fetched_at: 2026-11-29
---

# E-signature Envelope Status

Update e-signature envelope status.

## Resource

```
/connect/e-sign/signature-requests/$SOURCE_OBJECT_ID/envelopes/status
```

## Available Version

56.0

## HTTP Methods

PATCH

## Example

```
https://YOUR_INSTANCE.salesforce.com/services/data/v56.0/connect/e-sign/signature-requests/{sourceObjectId}/envelopes/status
```

## Response Body for PATCH

[Envelope Status List Response](./connect-responses-envelope-status-list-respons.md)

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-esign-envelope-status.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
