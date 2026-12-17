---
article_id: ind.dpe_on_demand_run.htm
title: Run an On-Demand Definition
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_on_demand_run.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_on_demand.htm
fetched_at: 2026-12-17
---

# Run an On-Demand Definition

Run an on-demand Data Processing Engine definition directly from the definition builder, or invoke it through a flow by using invocable action, or the run API for synchronous or asynchronous processing.

REQUIRED EDITIONS
View supported editions.
USER PERMISSIONS
NEEDED
To run definitions on-demand:	

Run Data Processing Engine Definitions On Demand

In orgs that have Financial Services with the On Demand Record Rollup process type or Revenue Management with the Revenue Transaction Management process type, you don't need this user permission to run on demand definitions.

Before you begin, make sure that the definition is active and the processing type is set to On-Demand Processing.

Open the active on-demand definition in the definition builder.
Click Run Definition.
Definitions run synchronously and complete in near real time, or they're queued to run as an asynchronous batch process and can be monitored in Monitor Workflow Services.
To check the run status, from Setup, find and select Monitor Workflow Services.
NOTE Only on-demand definitions that run asynchronously can be monitored in Monitor Workflow Services.
SEE ALSO
Monitor Workflow Services

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_on_demand_run.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
