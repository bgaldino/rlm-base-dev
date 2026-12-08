---
page_id: connect-resources-external-document-save
title: External Documents Save
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-external-document-save.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: connect-resources-external-document-resources
legacy_page_id: connect_resources_external_document_save.htm
fetched_at: 2026-11-29
---

# External Documents Save

Save external documents.

## Resource

```
/connect/external-document/save
```

## Available Version

58.0

## Example for PUT

```
https://YOUR_INSTANCE.salesforce.com/services/data/v58.0/connect/external-document?externalDocumentId=${externalDocumentId}&isAsync=false
```

## HTTP Methods

PUT

## Request Body for PUT

**JSON Example**

```
{
    "externalDocumentId" : "id",
    "isAsync" : "false", 
    "metadata": {
        "sections" : [
            {
                "guid": "guid1",
                "name": "test1",
                "isReadonly": false
            },
            {
                "guid": "guid2",
                "name": "test2",
                "isReadonly": false
            }
        ],
        "objectReferences" :[
            {
                "objectType": "clause",
                "objectId": "clauseid1",
                "usages": {
                    "sectionIds": [
                        "guid1",
                        "guid2"
                    ],
                    "usedInDocument": true
                }
            },
            {
                "objectType": "clause",
                "objectId": "clauseid2",
                "usages": {
                    "sectionIds": [
                        "guid1",
                        "guid2"
                    ],
                    "usedInDocument": false // points to if this object is used in document as well without sections
                }
            }
        ]
    }
}
```

**Properties**

| Name | Type | Description | Required or Optional | Available Version |
| --- | --- | --- | --- | --- |
| `externalDocumentId` | String | ID of an external document. | Required | 58.0 |
| `isAsync` | Boolean | Is Async | Required | 58.0 |
| `metadata` | [External Document Metadata](./connect-requests-external-document-metadata.md) | Metadata | Optional | 58.0 |

## Response Body for PUT

[Save External Document Representation](./connect-responses-save-external-document.md)

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-external-document-save.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
