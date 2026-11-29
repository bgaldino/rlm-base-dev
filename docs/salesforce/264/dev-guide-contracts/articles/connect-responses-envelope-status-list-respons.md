---
page_id: connect-responses-envelope-status-list-respons
title: Envelope Status List
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-envelope-status-list-respons.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-responses
legacy_page_id: connect_responses_envelope_status_list_respons.htm
fetched_at: 2026-11-29
---

# Envelope Status List

Output representation of the envelope status update request.

## Properties

| Property Name | Type | Description | Filter Group and Version | Available Version |
| --- | --- | --- | --- | --- |
| `signatureStatus` | [Envelope Status[]](./connect-responses-envelope-status-respons.md) | List of all the envelope IDs with their status. | Small, 56.0 | 56.0 |
| `sourceObjectId` | String | ID of the parent object. | Small, 56.0 | 56.0 |
| `totalEnvelopes​ToBeUpdated` | Integer | Total number of envelopes to be updated. | Small, 56.0 | 56.0 |
| `totalEnvelopes​Updated` | Integer | Actual count of envelopes updated. | Small, 56.0 | 56.0 |

## JSON Example

```
{
   "totalEnvelopesToBeUpdated":"",
   "totalEnvelopesUpdated":"",
   "signatureStatus:{"envelopeId1":{"success":false,"error":"errorcode","message":"errormessage"},
                          "envelopeId2":{"success":true, status:"Completed"}}
}
```

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-envelope-status-list-respons.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
