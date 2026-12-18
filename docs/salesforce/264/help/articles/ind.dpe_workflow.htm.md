---
article_id: ind.dpe_workflow.htm
title: Data Processing Engine Workflow
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_workflow.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_learn_explore.htm
fetched_at: 2026-12-17
---

# Data Processing Engine Workflow

Build Data Processing Engine definitions in CRM Analytics and Data 360 runtimes. Use nodes to select data sources, add the data transformation logic, and configure target writeback destinations for the transformation results. Run and monitor Data Processing Engine definitions.

REQUIRED EDITIONS
View supported editions.
Define Your Business Requirements

Plan your Data Processing Engine definition based on the business problem or process that you want to configure the definition for.

Define the business requirement such as reporting, analytics, data integration, and real-time insights.

Determine the volume of data that you want to process and the frequency of updates, so you can decide the runtime where you can run your Data Processing Engine definitions.

Make a list of the data sources needed for your data processing such as Salesforce data, external databases, custom objects, and CSV files.
Determine the types of data transformations such as aggregations, joins, filters, and calculations.
Decide the destination where you want to write back the transformed data, such as objects, datasets, or Data 360 objects.
Design Your Definition

Create your Data Processing Engine definition and configure nodes to select data sources, transform data, and write back the transformed results.

Add data source nodes for each of the definition's data sources.

See Add Data Sources to Your Definition.

Use nodes such as append, filter, formula, and join to transform the selected data.

See Add Transformation Nodes to Your Definition.

Use input variables to define default values, filter records and create formulas.

See Use Input Variables to Define Dynamic Processing Rules.

Add writeback object nodes to define where the transformed data is written back.

See Add Writeback Object Nodes to Your Definition.

After you’ve designed your definition, activate it. You can preview the definition and run it from the builder with debug modes to validate whether the definition transforms data as per the business requirements.

Schedule Definition Runs

Run the definition as part of the business process that it transforms and writes back data for. Run the definition based on a schedule or based on triggers by using Salesforce Flow. Or, trigger runs from external systems

Use the Action element in a flow.

If an integration requires to run the definition, use the custom invocable action.

Use Monitor Workflow Services to track the status of definition runs.

To track the overall status of runs and their tasks, use the Batch Job record that's created for the run. The name of the Batch Job record is the same as the definition.

SEE ALSO
Create a Data Processing Engine Definition
Data Processing Engine Nodes
Use Input Variables to Define Dynamic Processing Rules
Run a Data Processing Engine Definition in Flows
Monitor Data Processing Engine Definition Runs

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_workflow.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
