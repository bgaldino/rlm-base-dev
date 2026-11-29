---
page_id: connect-resources-list-of-contract-actions
title: List of Contract Actions
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-list-of-contract-actions.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: connect-resources-clm-resources
legacy_page_id: connect_resources_list_of_contract_actions.htm
fetched_at: 2026-11-29
---

# List of Contract Actions

Get the list of actions possible for a particular contract.

## Resource

```
/connect/clm/contract/$CONTRACT_ID/contract-actions
```

## Available Version

56.0

## HTTP Methods

GET

## Example for GET

```
https://YOUR_INSTANCE.salesforce.com/services/data/v56.0/connect/clm/contract/${contractId}/contract-actions
```

## Response Body for GET

[Contract Action List Representation](./connect-responses-contract-action-list-respns.md)

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-list-of-contract-actions.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
