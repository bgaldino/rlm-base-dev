---
page_id: connect-responses-content-link-detail
title: Content Link Detail
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-content-link-detail.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-responses
legacy_page_id: connect_responses_content_link_detail.htm
fetched_at: 2026-11-29
---

# Content Link Detail

Output representation of the content link details for the specified reference IDs.

## Properties

| Property Name | Type | Description | Filter Group and Version | Available Version |
| --- | --- | --- | --- | --- |
| `content` | String | Data of the fetched content. | Small, 62.0 | 62.0 |
| `content​LinkId` | String | Record ID of the content link data. | Small, 62.0 | 62.0 |

## JSON Sample

```
{
  "contentLinkDataList": [
    {
      "contentLinkId": "0D56A000008yhfSAAQ",
      "content": "Content data here"
    }
  ]
}
```

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-content-link-detail.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
