---
article_id: ind.dpe_custom_node.htm
title: Custom Nodes
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_custom_node.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_nodes.htm
fetched_at: 2026-12-17
---

# Custom Nodes

Custom nodes are pre-built transformation nodes shipped by consuming clouds such as Billing, Manufacturing Cloud, or Revenue Cloud to run domain-specific logic in a Data Processing Engine definition. Each custom node is tied to a specific process type.

REQUIRED EDITIONS
View supported editions.
IMPORTANT You can't create or extend custom nodes by using Python, Apex classes, or external functions. If you need custom processing logic that a custom node doesn't provide, handle it outside of Data Processing Engine, for example, by using a Flow.
INVOICE GENERATION

The Invoice Generation process type includes a Create Billing Period Items custom node. This node processes billing schedule records and generates billing periods for each payment period in the schedule, such as monthly or quarterly installments. Billing Period Items store the payment data for each period and are used downstream to create invoice line items when the billing schedule is invoiced.

Add a Custom Node
Add a custom node to a Data Processing Engine definition to run domain-specific logic tied to the definition's process type.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_custom_node.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
