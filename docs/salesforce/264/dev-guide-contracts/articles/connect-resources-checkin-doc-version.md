---
page_id: connect-resources-checkin-doc-version
title: Check In Contract Document Version
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-checkin-doc-version.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: connect-resources-clm-resources
legacy_page_id: connect_resources_checkin_doc_version.htm
fetched_at: 2026-11-29
---

# Check In Contract Document Version

Check in a contract document version using contract document version ID.

## Resource

```
/connect/clm/contract-document-version/$CONTRACT_DOCUMENT_VERSION_ID/checkIn
```

## Available Version

56.0

## HTTP Methods

PATCH

## Example for PATCH

```
https://YOUR_INSTANCE.salesforce.com/services/data/v56.0/connect/clm/contract-document-version/${contractDocumentVersionId}/checkIn
```

## Response Body for PATCH

[Generic Output Representation](./connect-responses-generic-output.md)

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-checkin-doc-version.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
