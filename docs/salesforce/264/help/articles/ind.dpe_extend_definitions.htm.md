---
article_id: ind.dpe_extend_definitions.htm
title: Customize Data Processing Engine Template Definitions
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_extend_definitions.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_work_with_dpe.htm
fetched_at: 2026-12-17
---

# Customize Data Processing Engine Template Definitions

Customize an out-of-the-box Data Processing Engine (DPE) template definition to add data sources or nodes, adjust transformation logic, or support business calculations not included in the template.

REQUIRED EDITIONS
View supported editions.
USER PERMISSIONS
NEEDED
To customize a template definition:	View permissions information.

Review the DPE template to understand how nodes are connected and referenced by downstream nodes.

Cloning a template lets you safely modify logic in a new version without affecting the original. Because cloning copies all nodes, you can use the template as a baseline to save time and maintain consistency.

Keep these best practices in mind when modifying a template:

Make sure that you have the required setup, permissions, and object access for all objects used in the definition. See Data Processing Engine Setup.
If you add new calculated outputs, make sure that the target fields exist and map them correctly. For example, if a new forecast metric is required, create a custom field, then add that field as a forecast measure in the forecast logic in the cloned definition.
From Setup, find and select Data Processing Engine.
Search and open the out-of-the-box template that you want to customize.
Templates are read-only. In the definition list, look for definitions marked as templates.
Click Save As.
Provide a name and description for the new definition.
Verify the API name and process type and modify them if needed.
Modify the new definition to meet business needs.
Use the builder or JSON file to add, remove, or reconfigure nodes. Keep the design considerations in mind as you work.
Activate the definition.
ANALYZE PRODUCT COST AND PROFIT MARGINS

A company wants to see product costs and profit margins in account forecasts. Standard templates focus on quantity and revenue. To give demand planners visibility into margins:

Add custom measure fields to capture cost and margin.
Update the cloned definition to compute these values from data sources.
Write back results for forecasting and planning.

This customization helps planners make informed pricing and discounting decisions for future periods.

SEE ALSO
Data Processing Engine Limits and Considerations

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_extend_definitions.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
