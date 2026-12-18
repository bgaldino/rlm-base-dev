---
article_id: ind.dpe_hierarchy_path.htm
title: Hierarchies
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_hierarchy_path.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_nodes.htm
fetched_at: 2026-12-17
---

# Hierarchies

Find out the hierarchy path of a field. Hierarchy Start Position identifies the record, and Parent Field identifies its parent. You can even include the field itself within the hierarchy path.

REQUIRED EDITIONS
View supported editions.

A hierarchy node writes each record's parent chain into a text field. The Hierarchy Field alias is the name of the text field. Hierarchy Start Position identifies the record, and Parent Field identifies its parent. The Hierarchy path lists Hierarchy Start Position values from the record up through each parent. With Include hierarchy start position field selected, each path starts with the record's own Hierarchy Start Position value.

The result of a hierarchy node includes all the fields from the source node and the text field containing the hierarchy path. Use the hierarchy path that’s stored in this field to transform data in subsequent nodes.

EMPLOYEE MANAGER CHAIN

This example finds each employee's manager chain from the User source node. Hierarchy Start Position is Id which is the employee's own identifier, Parent Field is ManagerId that stores the Id of the employee's manager, Include hierarchy start position field is selected, and the Hierarchy Field alias is UserHierarchyPath, which is the text field that stores the hierarchy path.

Roberto Alvarez's Id is 1. His ManagerId is 3, which is Lance Park's Id. Lance's ManagerId is 4, Erin Donaghue's Id. Erin's ManagerId is 5, Ada Balewa's Id. Ada has no manager. Because Include hierarchy start position field is selected, Roberto's UserHierarchyPath starts with his own Id: 1 / 3 / 4 / 5.

EMPLOYEE NAME	ID (HIERARCHY START POSITION)	MANAGER NAME	MANAGERID (PARENT FIELD)	USERHIERARCHYPATH
Roberto Alvarez	1	Lance Park	3	1 / 3 / 4 / 5
Gabriela Livingston	2	Erin Donaghue	4	2 / 4 / 5
Lance Park	3	Erin Donaghue	4	3 / 4 / 5
Erin Donaghue	4	Ada Balewa	5	4 / 5
Ada Balewa	5	-	-	5

Gabriela Livingston's path is 2 / 4 / 5. Her ManagerId is 4, Erin Donaghue, and Erin's manager is Ada Balewa. Lance Park's path is 3 / 4 / 5. Erin Donaghue's path is 4 / 5. Ada Balewa's path is 5, her own Id, because she has no manager.

To total a value up the same parent chain, use hierarchical aggregation.
Aggregate Data Across Multilevel Hierarchies in Data Processing Engine
Perform multilevel rollups of measures for parent-child relationships. Aggregate values from leaf nodes upward through all levels of a hierarchy, such as Child Accounts to Accounts. Hierarchical aggregation is available only for CRMA and on-demand runtime definitions.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_hierarchy_path.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
