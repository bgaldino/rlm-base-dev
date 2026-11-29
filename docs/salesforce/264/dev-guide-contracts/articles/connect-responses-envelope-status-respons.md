---
page_id: connect-responses-envelope-status-respons
title: Envelope Status
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-envelope-status-respons.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-responses
legacy_page_id: connect_responses_envelope_status_respons.htm
fetched_at: 2026-11-29
---

# Envelope Status

Output representation of the envelope status record.

| Property Name | Type | Description | Filter Group and Version | Available Version |
| --- | --- | --- | --- | --- |
| `envelopeId` | String | The ID of the envelope for which the e-signature status is updated. | Small, 56.0 | 56.0 |
| `error` | String | Error code corresponding to the envelope ID. | Small, 56.0 | 56.0 |
| `errorMessage` | String | Error message corresponding to the envelope ID. | Small, 56.0 | 56.0 |
| `status` | String | Updated envelope status. | Small, 56.0 | 56.0 |
| `success` | Boolean | Indicates whether the envelope is successfully updated (`true`) or not (`false`). | Small, 56.0 | 56.0 |

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-envelope-status-respons.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
