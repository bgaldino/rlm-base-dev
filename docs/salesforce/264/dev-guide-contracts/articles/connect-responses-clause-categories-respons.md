---
page_id: connect-responses-clause-categories-respons
title: Clause Library Category Response
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-clause-categories-respons.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-responses
legacy_page_id: connect_responses_clause_categories_respons.htm
fetched_at: 2026-11-29
---

# Clause Library Category Response

Output representation of the request to retrieve the clause library category configuration.

## Properties

| Property Name | Type | Description | Filter Group and Version | Available Version |
| --- | --- | --- | --- | --- |
| `clauseCategories` | [Clause Category Response[]](./connect-responses-clause-category-respons.md) | The list of clause category configurations. | Small, 57.0 | 57.0 |

## JSON Example

```
{
  "clauseCategories": [
    {
      "id": "0zMRO000000001s", //not a required response field
      "name": "Confidential",
      "usageType": "Contract Clause Category"
    },
    {
      "name": "Environment",
      "usageType": "Disclosure Category"
    }
  ]
}
```

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-clause-categories-respons.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
