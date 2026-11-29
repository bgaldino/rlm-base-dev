---
page_id: connect-responses-recipient-output
title: Recipients Response
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-recipient-output.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-responses
legacy_page_id: connect_responses_recipient_output.htm
fetched_at: 2026-11-29
---

# Recipients Response

Output representation of a recipient’s personal and status information in a contract document’s signing process.

## Properties

| Property Name | Type | Description | Filter Group and Version | Available Version |
| --- | --- | --- | --- | --- |
| `declined​Reason` | String | Declined reason for the signature. | Small, 61.0 | 61.0 |
| `email` | String | Email address of the recipient. | Small, 61.0 | 61.0 |
| `final​StatusDate​Time` | String | Final date and time of the current status. | Small, 61.0 | 61.0 |
| `name` | String | Name of the recipient. | Small, 61.0 | 61.0 |
| `status` | String | Status of the recipient. | Small, 61.0 | 61.0 |
| `type` | String | Type of the recipient. | Small, 61.0 | 61.0 |

## Sample Response

```
{
  "Name": "Rishyv Misrep",
  "email": "rishyv@salesforce.com",
  "status": "Signed",
  "finalStatusDateTime": ""
}
```

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-recipient-output.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
