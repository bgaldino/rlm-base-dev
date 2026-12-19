---
article_id: ind.dpe_slice.htm
title: Slices
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_slice.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_nodes.htm
fetched_at: 2026-12-17
---

# Slices

Slice nodes help you retain fields that you require in subsequent nodes. You can use the multiple slice nodes to create subsets of fields from one source node. Each slice node lets you remove fields from any previously created nodes.

REQUIRED EDITIONS
View supported editions.

After you select a source node, select the fields that you want to keep. The fields that you don't select are dropped from the dataset created by the slice node and the dropped fields aren't available to use in nodes that use the slice node as source.

EXAMPLE An append type node named Location contains the City, State, and Country fields from the Contact object and the Account object. If you don't need the Country field in subsequent nodes, in the slice node, select City and State. The Country field is automatically dropped.
EXAMPLE A formula type node uses fields from multiple objects to calculate the annual commission for sales reps. After the formula node, you can add a slice node to drop fields that were used in the formula but aren't required in subsequent nodes.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_slice.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
