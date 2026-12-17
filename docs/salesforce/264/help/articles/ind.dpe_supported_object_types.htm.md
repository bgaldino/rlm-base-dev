---
article_id: ind.dpe_supported_object_types.htm
title: Supported Objects and Fields for Data Processing Engine
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_supported_object_types.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_learn_explore.htm
fetched_at: 2026-12-17
---

# Supported Objects and Fields for Data Processing Engine

Data Processing Engine (DPE) works with a broad range of Salesforce object and field types. Use this reference to confirm whether DPE supports an object for Data 360 ingestion, CRM Analytics (CRMA) data sync, and Bulk API 2.0 operations. Knowing the support boundaries up front helps you design transformations that read and write back data reliably.

REQUIRED EDITIONS
View supported editions.
Supported Objects and Fields

Support for these objects and fields varies by runtime platform. This table shows where DPE supports each one.

SUFFIX	COMPONENT OR OBJECT TYPE	SUPPORTED FOR DATA 360 INGESTION	SUPPORTED FOR CRMA DATA SYNC	SUPPORTED FOR BULK API 2.0 UPLOAD	ALLOWED BULK API 2.0 OPERATIONS	DETAILS AND WORKAROUNDS
__s	Custom Address Component or Geolocation Component	No	Yes	Yes	insert, update, upsert	

Data 360 doesn't support custom address or geolocation components.

For Bulk API 2.0, use a separate CSV column for each field.


__pc	Person Account Custom Field	Yes	Yes	Yes	insert, update, upsert	

Data 360 ingests them through the standard Account stream.

DPE doesn't yet support them for writeback because they need special handling.

Bulk API 2.0 writes to them only when you target the Account object directly and supply the correct person account Record Type ID.


__pr	Person Account Relationship	Yes	Yes	Yes	insert, update, upsert	

DPE doesn't yet support them for writeback because they need special handling.

Bulk API 2.0 supports them only for linking records by external ID with dot notation (for example, Field__pr.ExternalID__c).


__e	Platform Event	Yes	No	No	None	Data 360 captures them live through streaming ingestion, but CRMA and Bulk API 2.0 require static database rows.
__mdt	Custom Metadata Type	Yes	Yes	No	None	

Custom metadata types provide read-only reference data for analytics and data lake platforms.

Bulk API 2.0 can't write to them because updates modify setup metadata, so use the Metadata API or CLI instead.


__b	Big Object	No	No	Yes	insert	

Big objects store high-scale raw data.

Bulk API 2.0 supports insert only. To update, overwrite records through the composite index. To delete, use Apex (deleteImmediate).


__share	Sharing	No	No	No	None	Salesforce calculates these security tables and blocks them from replication syncs and asynchronous bulk writes.
__history	History	Yes	Yes	No	None	

Field history tables hold system audit trails.

Both data platforms ingest historical rows for change-tracking analysis, but you can't create or rewrite historical entries through Bulk API 2.0.


__feed	Chatter	No	No	Yes	insert, delete	Bulk API 2.0 lets you upload raw collaborative posts or purge feed programmatically.
__ChangeEvent	Change Data Capture	Yes	No	No	None	

Change events from a real-time system log stream.

Data 360 captures changes instantly through streaming connectors, while CRMA data sync and Bulk API 2.0 handle only batched data.


__ka	Knowledge Article	No	No	No	None	The knowledge article acts as an abstract virtual parent wrapper, so you can't query or write data rows directly to it.
__kav	Knowledge Article Version	Yes	Yes	Yes	insert, update, upsert	The table stores text content, translations, and publication states. Acts like a standard or custom object.
__Tag	Tags	No	No	No	None	Salesforce uses these internal index tables only to render tags in the core Salesforce UI.
SEE ALSO
Overview of Salesforce Objects and Fields

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_supported_object_types.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
