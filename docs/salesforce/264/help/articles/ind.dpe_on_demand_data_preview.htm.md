---
article_id: ind.dpe_on_demand_data_preview.htm
title: Validate On-Demand Definitions with Data Preview
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_on_demand_data_preview.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_on_demand.htm
fetched_at: 2026-12-17
---

# Validate On-Demand Definitions with Data Preview

Use Data Preview to inspect and validate node-level data transformations in an on-demand definition before you activate and run it. Data Preview for on-demand definitions follows the same workflow as standard Data Processing Engine Data Preview.

REQUIRED EDITIONS
View supported editions.

To generate a preview, open an on-demand definition in the Data Processing Engine builder, configure input variables and data source filters, and click Generate Data Preview. Click each node on the canvas to review the transformed results. For detailed steps and settings, see Validate Definition Design on the Data Processing Engine Builder with Data Preview.

Data Preview Limitations for On-Demand Definitions

A few node types aren't supported in Data Preview for on-demand definitions. These nodes don't appear in the builder when you're in Data Preview mode:

Context data source nodes
Data source subtype nodes
Composite writeback nodes

The limitations that apply to standard Data Processing Engine Data Preview also apply to on-demand definitions. For the full list, see the Data Preview Considerations and Limitations section in Validate Definition Design on the Data Processing Engine Builder with Data Preview.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_on_demand_data_preview.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
