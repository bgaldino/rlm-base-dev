---
article_id: ind.dpe_on_demand_configure.htm
title: Configure a Definition for On-Demand Processing
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_on_demand_configure.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_on_demand.htm
fetched_at: 2026-12-17
---

# Configure a Definition for On-Demand Processing

Select the on-demand processing type when you create a Data Processing Engine definition to enable immediate or asynchronous execution. Setting the processing type ensures that the builder shows only the nodes and data sources supported for on-demand processing.

REQUIRED EDITIONS
View supported editions.
USER PERMISSIONS
NEEDED
To configure a definition for on-demand processing:	Run Data Processing Engine Definitions On Demand
To create a definition, add data sources, configure transformation nodes, add writeback nodes, save and activate a definition:	View permissions information.
From the App Launcher, find and select Data Processing Engine.
Click New.
Select On-Demand Processing as the processing type.
NOTE For on-demand definitions, the runtime platform defaults to the Platform. If you don't see this option, make sure your org has the required permissions and licenses. See User Permissions for Data Processing Engine and Supported Editions For Data Processing Engine.
Create a definition with a process type dedicated by your cloud for on demand definitions. If you're unsure of the process type, reach out to your Salesforce admin.
Add Data Source nodes.
Supported data sources for on-demand runs are Salesforce objects, context definitions, and uploaded CSV files.
Configure transformation nodes.
Add Writeback nodes.
Save and activate the definition.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_on_demand_configure.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
