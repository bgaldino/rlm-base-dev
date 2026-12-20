---
article_id: ind.dpe_append.htm
title: Appends
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_append.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_nodes.htm
fetched_at: 2026-12-17
---

# Appends

Use the Append node to combine the data from two or more nodes. Add an append node to your Data Processing Engine definition when you need to consolidate data from different data sources or datasets into a single dataset for further processing, analysis, or reporting.

REQUIRED EDITIONS
View supported editions.

You can append nodes that match these criteria.

The field count in each source node must be the same.
The fields names of each source node must be the same.
The fields in each source node must be sequenced to ensure that the data types match.
NOTE An Append node can contain up to 200 fields from two or more source nodes.

If your source nodes don't match one or more of the criteria, select Unique Source Nodes. The result contains all the fields from all the selected source nodes.

EXAMPLE If you have two unique source nodes, such as Contacts and Account, you can append data from the Contact source node to the data from Account source node.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_append.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
