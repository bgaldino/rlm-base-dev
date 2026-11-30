---
page_id: apex-class-ind-docgen-api-envelopestatusscheduler
title: EnvelopeStatusScheduler Class
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/apex-class-ind-docgen-api-envelopestatusscheduler.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: apex-namespace-ind-docgen-api
legacy_page_id: apex_class_ind_docgen_api_EnvelopeStatusScheduler.htm
fetched_at: 2026-11-29
---

# EnvelopeStatusScheduler Class

The `ind_docgen_api.EnvelopeStatusScheduler` class schedules Envelope Status updates.

## Namespace

[ind_docgen_api](./apex-namespace-ind-docgen-api.md)

## Example

```
ind_docgen_api.EnvelopeStatusScheduler envelopeScheduler = new ind_docgen_api.EnvelopeStatusScheduler();
System.schedule('Update Docusign Envelope Job 1', '0 0 * * * ?', envelopeScheduler);
System.schedule('Update Docusign Envelope Job 2', '0 15 * * * ?', envelopeScheduler);
System.schedule('Update Docusign Envelope Job 3', '0 30 * * * ?', envelopeScheduler);
System.schedule('Update Docusign Envelope Job 4', '0 45 * * * ?', envelopeScheduler);
```

- **[EnvelopeStatusScheduler Methods](#envelopestatusscheduler-methods)**

## EnvelopeStatusScheduler Methods

The following are methods for `EnvelopeStatusScheduler`.

- 

**[execute(ctx)](#executectx)**

Executes the scheduled Apex job for Envelope Status Updates.

### execute(ctx)

Executes the scheduled Apex job for Envelope Status Updates.

#### Signature

`public void execute(System.SchedulableContext ctx)`

#### Parameters

***ctx***

Type: [System.SchedulableContext](https://developer.salesforce.com/docs/atlas.en-us.apexref.meta/apexref/apex_interface_system_schedulablecontext.htm)

Contains the job ID.

#### Return Value

Type: void

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/apex-class-ind-docgen-api-envelopestatusscheduler.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
