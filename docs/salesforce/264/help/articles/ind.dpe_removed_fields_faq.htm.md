---
article_id: ind.dpe_removed_fields_faq.htm
title: Why Does a Node Indicate That Removed Fields Are Referenced in a Node after the References Are Removed?
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_removed_fields_faq.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_view_reference_nodes.htm
fetched_at: 2026-12-17
---

# Why Does a Node Indicate That Removed Fields Are Referenced in a Node after the References Are Removed?

When you remove fields from a node, ensure that the removed fields aren't referenced by any other node in the definition. The node in which you've already deleted references to the removed fields is used as a source by another node in which the removed fields are still referenced. To resolve this issue, go to the node in which you've deleted references to the removed fields. Next, find the nodes that use the current node as source and reference the removed field. Go to the nodes that still reference the removed fields, and then delete the references.

REQUIRED EDITIONS
View supported editions.
EXAMPLE

A definition uses Account as the source object and Account Revenue is one of the selected fields. The Annual Revenue field is referenced in a Filter node and is a selected field of a Join node that uses the Filter node as the data source. Here's how an admin can remove all references to the Account Revenue field from the data source node and the nodes that reference the field:

Remove the field from the Account data source node.
Remove the field from the Filter node.
Remove the field from the selected fields list in the Join node.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_removed_fields_faq.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
