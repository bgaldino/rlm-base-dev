---
article_id: ind.dpe_configure_writeback_object_node.htm
title: Add Writeback Object Nodes to Your Definition
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_configure_writeback_object_node.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_work_with_dpe.htm
fetched_at: 2026-12-17
---

# Add Writeback Object Nodes to Your Definition

Add one or more writeback object nodes to your Data Processing Engine definition to write back the transformed results from your data source. Configure your writeback object node to select the appropriate target object based on the runtime where you plan to run your definition.

REQUIRED EDITIONS
View supported editions.

Make sure to add at least one writeback object node in every Data Processing Engine definition.

In the node canvas, click New Node.
Select Writeback Object as the node type.
Enter a name for your writeback object node.
The API name automatically populates from the name. For example, if the writeback object name is Writeback1_Test, the API name autopopulates as Writeback1_Test.
Optionally, enter a description.
Save the node.
The writeback object node appears on the node canvas.

Add more writeback object nodes if required. You are now ready to configure the writeback object nodes in your chosen runtime.

Configure a Writeback Object Node in CRM Analytics (CRMA) Runtime
After you add writeback object nodes to your definition, configure your writeback objects to indicate the target type. In the CRMA runtime, you can write back to Salesforce objects or Analytics datasets.
Configure a Writeback Object Node in Data 360 Runtime
After you add writeback object nodes to your definition, configure your writeback objects to indicate the target type. In the Data 360 runtime, you can write back to a Salesforce object, data lake object, or data model object.
Map Related Fields by Using Einstein
Use Einstein generative AI to simplify the tedious task of manually mapping fields when you configure a writeback node.
Write Related Records from Multiple Objects Together
Use the composite writeback node in your Data Processing Engine definition to collate related records from multiple writeback objects. Then write back all the interrelated records together to the target objects, so that you maintain data integrity and avoid any inconsistencies in case of failures.
SEE ALSO
Add Data Source Nodes to Your Definition
Add Transformation Nodes to Your Definition

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_configure_writeback_object_node.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
