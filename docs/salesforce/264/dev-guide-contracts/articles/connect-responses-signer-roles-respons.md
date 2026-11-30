---
page_id: connect-responses-signer-roles-respons
title: Signer Roles Details
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-signer-roles-respons.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-responses
legacy_page_id: connect_responses_signer_roles_respons.htm
fetched_at: 2026-11-29
---

# Signer Roles Details

Details of the e-signature signer roles.

## Properties

| Property Name | Type | Description | Filter Group and Version | Available Version |
| --- | --- | --- | --- | --- |
| `signerRoles` | String[] | Indicates the index or order of the signer in the e-signature. | Big, 56.0 | 56.0 |

## JSON Example

```
{
    "signerRoles": [
                        "signer1",
                        "signer2",
                        "signer3",
                        "signer4",
                        ........
                        "signerN"
                    ]
}
```

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-signer-roles-respons.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
