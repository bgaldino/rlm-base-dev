---
article_id: ind.dpe_run.htm
title: Run a Data Processing Engine Definition in Flows
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_run.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_run_definitions.htm
fetched_at: 2026-12-17
---

# Run a Data Processing Engine Definition in Flows

After you activate a Data Processing Engine definition, run it as part of a business flow or create a flow to run only a definition. You can also run a definition in a scheduled flow.

REQUIRED EDITIONS
View supported editions.
USER PERMISSIONS
NEEDED
To create a business flow:	View permissions information.
To run a Data Processing Engine definition:	View permissions information.

You can’t start two runs of a definition with the same input variable values simultaneously. If your definition doesn’t contain input variables, you can't start two simultaneous runs.

WARNING When you start multiple simultaneous runs, ensure that the runs don't process the same data multiple times and write back duplicate results, or overwrite another run's results.
SEE ALSO
Flow Builder
Learn About User Context for Running Definitions as Part of Automated Processes

When a definition is run using the custom Data Processing Engine invocable action from a flow or from resources such as Connect APIs and Apex, permissions to run the definition and the permissions to write back results come from two distinct users.

RUN METHOD	USER CONTEXT TO RUN DEFINITION	USER CONTEXT TO WRITE BACK RESULTS
Flow	
If a default workflow user is selected for the org, the definition is run with the permissions of the selected user.
When you don't select a default workflow user for your org, Data Processing Engine automatically selects a qualifying user. The selected user must have either the System Administrator profile or an equivalent profile with Customize Application, Modify All Data, and Manage Flows permissions. The user must also be assigned to Data Pipelines Base User or Data Cloud Architect permission sets depending on the definition's runtime.

If multiple users meet these criteria, Data Processing Engine selects the first eligible user after sorting them by username.

To change a default workflow user, see Identify Your Salesforce Org’s Default Workflow User.

	
If a writeback user is selected for a Writeback Object node, the node's results are written back with the permissions of the selected user.
If a writeback user isn't selected for a Writeback Object node, the definition automatically selects the user who ran the definition as the writeback user of the node.

Invocable action	The definition is run with the permissions of the user that invoked the action.	
If a writeback user is selected for a Writeback Object node, the node's results are written back with the permissions of the selected user.
If a writeback user isn't selected for a Writeback Object node, the definition automatically selects the user who ran the definition as the writeback user of the node.

When running a definition, Data Processing Engine doesn't verify whether the users have the required access to the data source objects or the writeback objects of the definition. For both users, make sure that the users have the required access to the data sources and the writeback objects. To learn about the permissions required to run definitions and write back results, see Data Processing Engine Setup.

Add Data Processing Engine Action in Flows
From Setup, in the Quick Find box, enter Flows, and then select Flows.
Click New.
In the New Flow window, select a flow type.
Select a layout.
Drag the Action element onto the canvas.
In the New Action window:
In the Category section, select Data Processing Engine.
Enter the Data Processing Engine definition that you want to run, and then select it.
The name of each definition is appended with the name of the process type selected when creating a definition. The process type determines how the definition processes data. The license associated with each process type decides how Data Processing Engine must process data in your definition.
Specify the value of the input variables that you defined in the Data Processing Engine definition.
Click Done.
Save your work, and name your flow.
Activate your flow.
If your flow isn’t scheduled, run the flow by clicking Run.
If your flow is scheduled, the definition runs based on the schedule you set.

After the definition runs, use Monitor Workflow Services to track its progress and status.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_run.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
