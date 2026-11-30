---
page_id: connect-responses-failed-content-link-list
title: Failed Content Link List
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-failed-content-link-list.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-responses
legacy_page_id: connect_responses_failed_content_link_list.htm
fetched_at: 2026-11-29
---

# Failed Content Link List

Output representation of the content ID and error details for the failed requests.

## Properties

| Property Name | Type | Description | Filter Group and Version | Available Version |
| --- | --- | --- | --- | --- |
| `failedContent​LinkId` | String | ID of the content link associated with the failure. | Small, 62.0 | 62.0 |
| `failureReason` | String | Reason for the API request’s failure to fetch the content link. | Small, 62.0 | 62.0 |

## JSON Sample

```
{
  "failedContentLinkList": [
    {
      "failedContentLinkId": "0D56A000008yhgTABQ",
      "failureReason": "Access denied"
    }
  ]
}
```

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-failed-content-link-list.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
