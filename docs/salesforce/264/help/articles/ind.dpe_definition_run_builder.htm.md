---
article_id: ind.dpe_definition_run_builder.htm
title: Run a Data Processing Engine Definition from the Builder
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_definition_run_builder.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_run_builder.htm
fetched_at: 2026-12-17
---

# Run a Data Processing Engine Definition from the Builder

Run or test an active Data Processing Engine definition at any time from the builder. When running a definition from the builder, you can provide input variable values that are used only for that run. You can run the definition in a debug mode to save additional information about the definition’s run.

REQUIRED EDITIONS
View supported editions.
USER PERMISSIONS
NEEDED
To open and run a Data Processing Engine definition:	View permissions information.

You can’t start two runs of a definition with the same input variable values simultaneously. If your definition doesn’t contain input variables, you can't start two simultaneous runs.

WARNING When you start multiple simultaneous runs, make sure that the runs don't process the same data multiple times and write back duplicate results, or overwrite another run's results.

After a definition is run from the builder, you can track its progress and debug results.

Run Definitions from Builder with CRM Analytics Runtime
From Setup, in the Quick Find box, enter Data Processing Engine, and then select Data Processing Engine.
Open an active definition that you want to run.
Click Run Definition, then click Next.
Select the debug modes that you want to use for the run:
Save Recipe and its Output Records
Save Count of Node Records
Save Node Output Without Writing Back Results.
If you select only the Recipe and its Output Records as the debug mode:
Click Next.
Enter the input variable values that you want to use for the run.
Click Run Definition.
If you select Save Count of Node Records as one of the debug modes:
Click Next.
Enter input variable values that you want to use for the run and click Next.
Select up to 20 transformation nodes for which you want to get an output record count.
Click Run Definition.
If you select Save Node Output Without Writing Back Results as one of the debug modes:
Click Next.
Enter input variable values that you want to use for the run and click Next.
Select Data Source nodes for which you want to use a specific set of source records and enter the IDs of up to 5 records for each selected node.
Click Next.
Select up to 20 transformation nodes for which you want to get an output record count.
Click Run Definition.
Run Definitions from Builder with Data 360 Runtime
From Setup, in the Quick Find box, enter Data Processing Engine, and then select Data Processing Engine.
Open an active definition that you want to run.
Click Run Definition, then click Next.
To run the definition with the Save Count of Node Records debug mode:
Select Show output record count for nodes.
Select the transformation nodes for which you want output record count.
Click Run Definition.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_definition_run_builder.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
