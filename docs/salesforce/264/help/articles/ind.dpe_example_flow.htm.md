---
article_id: ind.dpe_example_flow.htm
title: Run the Definition to Update Purchase Credit and Bonus
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_example_flow.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_use_case.htm
fetched_at: 2026-12-17
---

# Run the Definition to Update Purchase Credit and Bonus

An admin creates a flow to run the activated Data Processing Engine definition. The admin wants to schedule the flow to write back the results to the target objects and fields automatically on December 1, every year.

REQUIRED EDITIONS
View supported editions.
USER PERMISSIONS
NEEDED
To create a business flow:	View permissions information.

The admin enters the values of the input variables. The input variables ensure that the purchase credit and the bonus amount are calculated for orders that were effective and ended within a specific period. The period in this case is between January 1, 2021, and November 30, 2021.

From Setup, in the Quick Find box, enter Flow, and then select Flow.
Click New.
In the New Flow window, select Schedule-Triggered Flow.
From the Start element, click Set Schedule.
Complete these fields.
Start Date: December 1, 2021
Time: 12:00 AM
Frequency: Once
Click Done.
Drag the Action element onto the canvas.
Complete these steps in the New Action window.
From Category, select Data Processing Engine.
Enter Calculate Purchase Credit and Bonus-DataProcessingEngine, and then select Calculate Purchase Credit and Bonus-DataProcessingEngine.
The name of each definition is appended with the name of the process type selected while creating a definition. DataProcessingEngine is the API name of the Standard process type.
Complete these fields.
Name: Update Purchase Credit and Salesperson Bonus
Input Values:
OrderEffectiveDate: 1/1/2021
OrderEndDate: 11/30/2021

The input variable values are used to filter Order records that were effective and closed during the current year. To run the definition again in 2022, the change the effective date and end date.

Click Done.
Save your work and name your flow.
Activate your flow.

The flow runs the Data Processing Engine definition on December 1 and updates the Purchase Credit Amount field in the Account records. New records are also created for the Salesperson Bonus object with the bonus amount, ID, and email of the salespeople awarded the bonuses.

SEE ALSO
Run a Data Processing Engine Definition in Flows
Monitor Data Processing Engine Definition Runs

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_example_flow.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
