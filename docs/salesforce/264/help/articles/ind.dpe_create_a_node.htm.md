---
article_id: ind.dpe_create_a_node.htm
title: Add Data Source Nodes to Your Definition
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_create_a_node.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_work_with_dpe.htm
fetched_at: 2026-12-17
---

# Add Data Source Nodes to Your Definition

Use the Data Source node to define the origin of the data that the definition must transform and process. Data sources can include objects, files, CRM Analytics datasets and the supported data source types differ based on the definition's runtime platform. Before you add transformation nodes in a definition, add the data sources. Every definition must have at least one data source node.

REQUIRED EDITIONS
View supported editions.
USER PERMISSIONS
NEEDED
To create nodes:	View permissions information.
In the node canvas, click New Node.
Select Data Source as the node type.
Enter a name for your data source.
The API name automatically populates from the name. For example, if the data source name is Test Source, the API name autopopulates as Test_Source.
Optionally, enter a description.
Save the node.
The data source node appears on the node canvas.
EXAMPLE The sales team wants to analyze sales performance by region and product. The admin creates a definition that uses multiple standard Salesforce objects as data sources. The admin selects the Opportunity object to get sales data, the Account object to get related information like customer region, and the Product object to get details about the items sold.
Configure Data Source Nodes in CRM Analytics (CRMA) Runtime
After you add a data source node to your definition, select the data source and what you want to use from the data source in the definition. In the CRMA runtime, you can use Salesforce objects or Analytics datasets as your data sources.
Configure Data Source Nodes in Data 360 Runtime
After you add a data source node to your definition, select the data source and what you want to use from the data source in the definition. In the Data 360 runtime, use Salesforce objects, Data 360 objects, or CSV files as data sources.
SEE ALSO
Add Transformation Nodes to Your Definition
Add Writeback Object Nodes to Your Definition

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_create_a_node.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
