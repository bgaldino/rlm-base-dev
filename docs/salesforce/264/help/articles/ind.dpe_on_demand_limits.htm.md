---
article_id: ind.dpe_on_demand_limits.htm
title: On-Demand Processing Execution Limits
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_on_demand_limits.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_on_demand.htm
fetched_at: 2026-12-17
---

# On-Demand Processing Execution Limits

Salesforce Apex guardrails govern on-demand processing of Data Processing Engine (DPE) definitions and are designed for low to moderate data volumes. Review the processing limits and record caps to determine when to use on-demand mode instead of scheduled batch processing.

REQUIRED EDITIONS
View supported editions.
Execution Limits

On-demand definition run limits depend on whether the run is synchronous (immediate) or asynchronous (batch). The table lists the limits for each mode.

DESCRIPTION	SYNCHRONOUS LIMIT	ASYNCHRONOUS LIMIT
Maximum context JSON output limit	14 MB	14 MB
Maximum processing time in milliseconds	10,000 ms	60,000 ms
Maximum size for an uploaded CSV file	6 MB	12 MB
Total number of input records after filtering	50,000	50,000
Total number of nodes in an on-demand definition	25	25
Total number of CSV file upload data sources in an on-demand definition	5	5
Total number of parallel DPE executions	5	1
Total number of records processed during writeback	10,000	10,000
Total number of records uploaded across all CSV imports	—	50,000
Total number of records uploaded during a single CSV import	—	10,000

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_on_demand_limits.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
