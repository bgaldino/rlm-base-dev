---
article_id: ind.dpe_create_transformation_nodes.htm
title: Add Transformation Nodes to Your Definition
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_create_transformation_nodes.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_work_with_dpe.htm
fetched_at: 2026-12-17
---

# Add Transformation Nodes to Your Definition

After you create and configure the source and target nodes, add additional nodes that specify how the source data in the data source node must be processed before the results are written to the writeback object node.

REQUIRED EDITIONS
View supported editions.

Add nodes such as append, join, filter, formula etc., to specify how you want to process and transform the source data. Each node type transforms your data in a different way. For example, you can use a join node to join two datasets, a formula node to calculate a field value using formulas, or an append node to append a dataset to another dataset. To know the list of all nodes, see Data Processing Engine Nodes.

In the node canvas, click New Node.
Select any node other than Data Source or Writeback Object as the node type.
Enter a name for your node.
The API name automatically populates from the name. For example, if the node name is Test Node, the API name autopopulates as Test_Node.
Optionally, enter a description.
Save the node.
The node appears on the node canvas.

You are now ready to add and configure writeback object nodes to your Data Processing Engine definition.

Data Processing Engine Nodes
In Data Processing Engine, nodes are the basic building blocks that let you construct complex data processing flows. Nodes represent specific operations or transformations that can be performed on data. Each type of node lets you transform your data in a different way.
SEE ALSO
Add Data Source Nodes to Your Definition
Add Writeback Object Nodes to Your Definition

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_create_transformation_nodes.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
