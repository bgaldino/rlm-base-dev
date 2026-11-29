---
page_id: connect-responses-content-link-data-sync-output
title: Content Link Data Sync
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-content-link-data-sync-output.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-responses
legacy_page_id: connect_responses_content_link_data_sync_output.htm
fetched_at: 2026-11-29
---

# Content Link Data Sync

Output representation that contains the details of data synchronization with success and failure information.

## Properties

| Property Name | Type | Description | Filter Group and Version | Available Version |
| --- | --- | --- | --- | --- |
| `failedContent​LinkDataList` | [Content Link Data Sync Detail](./connect-responses-content-link-data-sync-detail.md)[] | List of content links that failed to update, including error details. | Small, 65.0 | 65.0 |
| `reference​ObjectId` | String | ID of the sObjects that were updated. | Small, 65.0 | 65.0 |
| `saveCommitted` | Boolean | Indicates whether successful transactions were committed to the database (`true`) or not (`false`). | Small, 65.0 | 65.0 |
| `successContent​LinkDataList` | [Content Link Data Sync Detail](./connect-responses-content-link-data-sync-detail.md)[] | List of content links that were successfully updated. | Small, 65.0 | 65.0 |

## JSON Example

```
{
  "failedContentLinkDataList": [
    {
      "contentLinkId": "6UPxx0000004CCGGA2",
      "failureReason": "Contract Term: value not of required type: 3",
      "isSuccess": false,
      "value": "3"
    }
  ],
  "referenceObjectId": "069xx0000004CsCAAU",
  "saveCommitted": false,
  "successContentLinkDataList": [
    {
      "contentLinkId": "6UPxx0000004C92GAE",
      "isSuccess": true,
      "value": "Contract Description for JSON"
    }
  ]
}
```

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-content-link-data-sync-output.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
