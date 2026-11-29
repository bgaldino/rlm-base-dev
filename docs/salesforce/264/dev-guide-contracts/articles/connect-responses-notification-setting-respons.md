---
page_id: connect-responses-notification-setting-respons
title: E-signature Notification Settings
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-notification-setting-respons.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-responses
legacy_page_id: connect_responses_notification_setting_respons.htm
fetched_at: 2026-11-29
---

# E-signature Notification Settings

E-signature notification settings.

## Properties

| Property Name | Type | Description | Filter Group and Version | Available Version |
| --- | --- | --- | --- | --- |
| `expirations` | [Notification ​Expiration Setting](./connect-responses-notification-expiration-respons.md) | Expirations settings for notification setting. | Small, 56.0 | 56.0 |
| `reminders` | [Notification ​Reminder Setting](./connect-responses-notification-reminder-respons.md) | Reminder settings for notification setting. | Small, 56.0 | 56.0 |
| `useAccountDefaults` | Boolean | Indicates whether the Account defaults for notifications should be used by the envelope [ true | false ]. | Small, 56.0 | 56.0 |

## JSON Example

```
{  
   
    "useAccountDefaults": true,
    "reminders": {
        "reminderEnabled": true,
        "reminderDelay": 4,
        "reminderFrequency": 5
    },
    "expirations": {
        "expireEnabled": true,
        "expireAfter": 4,
        "expireWarn": 5
    }
    
}
```

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-notification-setting-respons.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
