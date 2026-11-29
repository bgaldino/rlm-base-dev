---
page_id: connect-responses-external-document-review-c-c
title: External Document Review CC
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-external-document-review-c-c.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-responses
legacy_page_id: connect_responses_external_document_review_c_c.htm
fetched_at: 2026-11-29
---

# External Document Review CC

Output representation for external document version review.

## Properties

| Property Name | Type | Description | Filter Group and Version | Available Version |
| --- | --- | --- | --- | --- |
| `content​VersionId` | String | Record ID of content version associated with an external document. | Small, 61.0 | 61.0 |
| `contract​Document​VersionId` | String | Record ID of the contract document version. | Small, 61.0 | 61.0 |
| `external​DocumentId` | String | Record ID of the external document. | Small, 61.0 | 61.0 |
| `isReview​Completed​ByCurrentUser` | Boolean | Indicates whether the current user has completed the review for the document (`true`) or not (`false`). | Small, 61.0 | 61.0 |
| `url` | String | URL of the external document. | Big, 61.0 | 61.0 |

## Sample Response

```
{
  "contentVersionId": "11RSB0000008rQX2AY",
  "externalDocumentId": "11nSB000001as69YAA",
  "contractDocumentVersionId": "a3k5g000000QyRSAA0",
  "url": "https://www.salesforce.com",
  "isReviewCompletedByCurrentUser": "true"
}
```

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-external-document-review-c-c.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
