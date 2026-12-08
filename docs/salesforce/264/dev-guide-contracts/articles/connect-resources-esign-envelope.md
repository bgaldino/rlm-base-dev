---
page_id: connect-resources-esign-envelope
title: E-signature Envelope
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-esign-envelope.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: connect-resources-docgen-resources
legacy_page_id: connect_resources_esign_envelope.htm
fetched_at: 2026-11-29
---

# E-signature Envelope

Send document envelope to vendor for e-signature.

## Resource

```
/connect/e-sign/signature-requests/$SOURCE_OBJECT_ID/envelope/send
```

## Available Version

56.0

## HTTP Methods

POST

## Example

```
https://YOUR_INSTANCE.salesforce.com/services/data/v56.0/connect/e-sign/signature-requests/{sourceObjectId}/envelope/send
```

## JSON Example

```
{
    "emailSettings" :  { // API: required, UI: required
        "emailSubject": "",// API: required,
        "emailBody": ""
    },
    "vendor": "Docusign",// API: required,
    "recipients": {// API: required,
        "signers": [{// API: required,
                "name": "",// API: required,
                "email": "",// API: required,
                "routingOrder": "",// API: required,
                "recipientId": "",// API: required,
                "signerRole": "",// API: required,
                "recipientType": "",// API: required,
                "recipientLocale": "",
                "phone": "",
                "emailNotification": {
                    "emailSubject": "",
                    "emailBody": "",
                    "supportedLanguage": ""
                }
            }
        ],
        "inPersonSigners": [{
                "name": "",
                "email": "",
                "routingOrder": "",
                "recipientId": "",
                "signerRole": "",
                "emailNotification": {
                    "emailSubject": "",
                    "emailBody": "",
                    "supportedLanguage": ""
                }
            }
        ],
        "certifiedDeliveries": [{
                "name": "",
                "email": "",
                "routingOrder": "",
                "recipientId": "",
                "signerRole": "",
                "emailNotification": {
                    "emailSubject": "",
                    "emailBody": "",
                    "supportedLanguage": ""
                }
            }
        ],
        "carbonCopies": [{
                "name": "",
                "email": "",
                "routingOrder": "",
                "recipientId": "",
                "signerRole": "",
                "emailNotification": {
                    "emailSubject": "",
                    "emailBody": "",
                    "supportedLanguage": ""
                }
            }
        ]
    },
    "documents": [{ // API: required
            "name": "",// API: required,
            "sourceId": "",// API: required,
            "fileExtension": "",// API: required,
            "sourceType": "",// API: required,
            "documentId": ""// API: required,
        }
    ],
    "notificationSettings": {
        "useAccountDefaults": "", 
        "reminders": {
            "reminderEnabled": "",
            "reminderDelay": "",
            "reminderFrequency": ""
        },
        "expirations": {
            "expireEnabled": "",
            "expireAfter": "",
            "expireWarn": ""
        }
    }
}
```

## Properties

| Name | Type | Description | Required or Optional | Available Version |
| --- | --- | --- | --- | --- |
| `documents` | [Envelope Send​ Documents Request[]](./connect-requests-envelope-send-documents-reques.md) | Array of documents to send. | Required | 56.0 |
| `emailSettings` | [Envelope Send ​Email Settings Request](./connect-requests-envelope-send-email-settings-reques.md) | Email settings. | Required | 56.0 |
| `notificationSettings` | [Envelope Send​ Notification Request](./connect-requests-envelope-send-notification-reques.md) | Notification settings. | Optional | 56.0 |
| `parentId` | String | ID of the parent object. | Optional | 56.0 |
| `recipients` | [Envelope Send ​Recipients Request](./connect-requests-envelope-send-recipients-reques.md) | Map of different recipients. | Required | 56.0 |
| `vendor` | String | Vendor name. | Required | 56.0 |

## Request Parameters for POST

| Parameter Name | Type | Description | Required or Optional | Available Version |
| --- | --- | --- | --- | --- |
| `envelope` | Object | E-signature envelope containing information of the document. | Required | 56.0 |

## Response Body for POST

[Envelope Send Response](./connect-responses-envelope-send-respons.md)

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-esign-envelope.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
