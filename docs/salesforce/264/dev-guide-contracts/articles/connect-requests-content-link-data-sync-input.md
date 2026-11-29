---
page_id: connect-requests-content-link-data-sync-input
title: Content Link Data Sync Input
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-requests-content-link-data-sync-input.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-requests
legacy_page_id: connect_requests_content_link_data_sync_input.htm
fetched_at: 2026-11-29
---

# Content Link Data Sync Input

Input representation of the entire request to synchronize token data from a document to sObjects.

## Properties

| Name | Type | Description | Required or Optional | Available Version |
| --- | --- | --- | --- | --- |
| `contentLink​DetailsList` | [Content Link Details Input](./connect-requests-content-link-details-input.md)[] | List of content link records with their IDs and updated values. Each object includes a `contentLinkId` and a `contentValue` property value. | Required | 65.0 |
| `isBulk​Request` | Boolean | Indicates whether fields associated with the same object ID are grouped and fetched together in a single bulk request (`true`) or not (`false`). | Optional | 66.0 |
| `partialCommit` | Boolean | Indicates whether successful records should be committed in case of partial errors (`true`) or not (`false`). The default value is `false`. | Optional | 65.0 |
| `reference​ObjectId` | String | ID of the target Salesforce object that must be updated, such as a Contract record. | Optional | 65.0 |

## JSON Example

```
{
  "referenceObjectId": "069xx0000004CsCAAU",
  "partialCommit": "false",
  "isBulkRequest": "false",
  "contentLinkDetailsList": [
    {
      "contentLinkId": "6UPVW00000003CQ4AY",
      "contentValue": "Contract Description for JSON"
    },
    {
      "contentLinkId": "6UPxx0000004CCGGA2",
      "contentValue": "3"
    }
  ]
}
```

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-requests-content-link-data-sync-input.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
