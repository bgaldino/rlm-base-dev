---
article_id: ind.dpe_configure_rowlock.htm
title: Manage Row Locks with Related Record Writeback
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_configure_rowlock.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_salesforce_object_as_wb_datacloud.htm
fetched_at: 2026-12-17
---

# Manage Row Locks with Related Record Writeback

Use Related Record Writeback in Data Processing Engine (DPE) to reduce row lock errors when writing large volumes of child records. This feature is only applicable for definitions having Data 360 runtime.

REQUIRED EDITIONS
View supported editions.
What Is Row Lock?

DPE uses Salesforce Bulk API 2.0 to write records in parallel. When multiple concurrent batches attempt to insert or update child records that reference the same parent record, Salesforce locks the parent record to maintain data integrity.

How the Related Record Writeback Setting Works

Only one batch can acquire the lock at a time. If other batches containing child records for that same parent can't acquire the lock within 10 seconds, the batch fails. These failures lead to inconsistent write outcomes and limited scalability. The Related Record Writeback setting automatically groups and processes data sequentially to avoid parent-level locking issues.

Optimize For Row Lock Flag: Applies parent-based partitioning before the writeback when the Optimize writeback to prevent row lock errors flag is true.
Parent ID Grouping: Processes data of all children of a parent in the same Bulk API 2.0 job by grouping data by parent.
10,000 Record Limit: Limits batch jobs to 10,000 records. Bulk API 2.0 processes batches of this size in a single thread, which prevents internal splits that cause row locks.
Sequential and Parallel Batch Run:
Same parent: Processes partitions of the same parent records sequentially. If a parent has more than 10,000 records, the next batch begins only after the previous one completes.
Different parents: Processes independent parent record groups in parallel across multiple threads to maintain high throughput.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_configure_rowlock.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
