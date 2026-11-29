---
page_id: connect-resources-document-playbook-contents
title: Document Playbook Contents (GET)
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-document-playbook-contents.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: connect-resources-document-playbook-resources
legacy_page_id: connect_resources_document_playbook_contents.htm
fetched_at: 2026-11-29
---

# Document Playbook Contents (GET)

Get the playbook content chunks that match a user query by using vector similarity search.

This resource identifies the playbook mapping and the active playbook version for the specified record, runs a vector similarity search over the playbook content with the query text, and returns the matching content chunks with their metadata. To search against a specific playbook version and bypass the mapping and active-version lookup, pass `documentPlaybookVersionId`.

## Special Access Rules

Playbook must be enabled in your org, and you must have access to at least one playbook.

## Resource

```
/connect/document-playbook/document-playbook-contents
```

## Resource Example

```
https://YOUR_INSTANCE.salesforce.com/services/data/v68.0/connect/document-playbook/document-playbook-contents?recordId=800xx0000004C92GAE&userQueryString=termination+notice+period&chunkLimit=10
```

## Available Version

68.0

## HTTP Methods

GET

## Request Parameters for GET

| Parameter Name | Type | Description | Required or Optional | Available Version |
| --- | --- | --- | --- | --- |
| `recordId` | String | Entity ID of the object. | Required | 68.0 |
| `user​QueryString` | String | Text from the document to query against the playbook chunks. | Required | 68.0 |
| `chunkLimit` | Integer | Total number of matching chunks to fetch. The default value is 10. The maximum value is 100. | Optional | 68.0 |
| `documentPlaybook​VersionId` | String | ID of a specific `DocumentPlaybookVersion` to use for the search. When provided, the record-type, assignment, and active-version lookup chain is skipped and the search runs against this version directly. | Optional | 68.0 |

## Response Body for GET

[Playbook Contents](./connect-responses-playbook-contents-output.md)

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-document-playbook-contents.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
