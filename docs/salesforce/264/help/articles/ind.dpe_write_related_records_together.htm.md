---
article_id: ind.dpe_write_related_records_together.htm
title: Write Related Records from Multiple Objects Together
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_write_related_records_together.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_configure_writeback_object_node.htm
fetched_at: 2026-12-17
---

# Write Related Records from Multiple Objects Together

Use the composite writeback node in your Data Processing Engine definition to collate related records from multiple writeback objects. Then write back all the interrelated records together to the target objects, so that you maintain data integrity and avoid any inconsistencies in case of failures.

REQUIRED EDITIONS
View supported editions.
Write Related Records by Using Group By Field

To group records from two or more parent writeback nodes based on a common mapped field, use the Group By field, and then write back the related records together by using a composite writeback node.

Specify the Group By field in the Level 1 writeback node.

In the node canvas, click New Node and select Composite Writeback as the node type.
Enter a name for your composite writeback node. The API name automatically populates from the name. Optionally, enter a description.
Save the node. The composite writeback node appears on the node canvas.
On the Configuration tab, in Writeback Sequence, specify a whole number to indicate the processing order for the composite writeback node when the definition is run.
Select Edit Configuration. The Create Composite Writeback Flow page appears.
Under Start of the Flow, click the plus sign () to add a Level 1 writeback node.
In the Level 1 node, select a writeback node in Writeback Node and select a group by field in Group By Field. Click Confirm to save the Level 1 node.
The Group By field is optional if you have only one Level 1 node.
Repeat step 6 again to add another Level 1 writeback node.
In the Level 1 node, select a writeback node in Writeback Node and select a reference field in Reference Field. Click Confirm to save the Level 1 node.
To add one or more writeback nodes at the same level, repeat steps 6 and 7.
Click Done to save the composite writeback flow.
Save the composite writeback node.
Write Related Records by Using Relationship Name

To write back related records of two or more writeback nodes that have a parent-child relationship, use the relationship name in the child writeback node of your composite writeback configuration.

Specify the source node field, relationship name, parent object, and target field in the Related Field Mapping section of the child writeback node.

In the node canvas, click New Node and select Composite Writeback as the node type.
Enter a name for your composite writeback node. The API name automatically populates from the name. Optionally, enter a description.
Save the node. The composite writeback node appears on the node canvas.
On the Configuration tab, in Writeback Sequence, specify a whole number to indicate the processing order for the composite writeback node when the definition is run.
Select Edit Configuration. The Create Composite Writeback Flow page appears.
Under Start of the Flow, click the plus sign () to add a Level 1 writeback node.
In the Level 1 node, select the parent writeback node in Writeback Node and select a group by field in Group By Field. Click Confirm to save the Level 1 node.
The Group By field is optional if you have only one Level 1 node.
Click the plus sign () under the parent writeback node at Level 1 to add a child writeback node at Level 2.
In the Level 2 node, select the child writeback node in Writeback Node and select the relationship name in Relationship. Click Confirm to save the Level 2 node.
If you need to add child writeback nodes at Level 3 or Level 4, repeat steps 8 and 9.
Click Done to save the composite writeback flow.
Save the composite writeback node.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_write_related_records_together.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
