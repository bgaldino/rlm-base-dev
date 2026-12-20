---
article_id: ind.dpe_platform_event.htm
title: Pause and Resume a Flow After a Data Processing Engine Definition Is Run
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_platform_event.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_run_definitions.htm
fetched_at: 2026-12-17
---

# Pause and Resume a Flow After a Data Processing Engine Definition Is Run

You can design a flow that has elements that are dependent on the results written back by a Data Processing Engine definition that's run in the same flow. Pause a flow using a Wait element when the definition is running and resume the flow after the run is complete.

REQUIRED EDITIONS
View supported editions.

Use the Batch Job Status Change Event to resume a flow after a Data Processing Engine definition run is complete. You can use the event fields to specify the conditions to resume the flow.

IMPORTANT The event is created after the associated Data Processing Engine definition is run in the flow.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_platform_event.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
