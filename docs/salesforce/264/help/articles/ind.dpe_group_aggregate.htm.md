---
article_id: ind.dpe_group_aggregate.htm
title: Groups and Aggregates
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_group_aggregate.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_nodes.htm
fetched_at: 2026-12-17
---

# Groups and Aggregates

Use the group and aggregate node to group records by field, and aggregate the data from one or more fields.

REQUIRED EDITIONS
View supported editions.

You can group a dataset by multiple fields and aggregate multiple fields. You can only group a dataset by fields of the type Text, Date, and Date/Time.

NOTE The number of fields you can use for aggregation is calculated by adding the fields in the source node and the fields used for aggregation.

Aggregate your data using the following functions:

FUNCTION	SUPPORTED DATA TYPES	DESCRIPTION
Unique	
Text
Date
Date/Time
	Returns the count of unique values.
Count	
Number
Text
	Returns the number of rows.
Sum	Number	Returns the sum of the field selected for aggregation.
Minimum	Number	Returns the minimum value of the field selected for aggregation.
Maximum	Number	Returns the maximum value of the field selected for aggregation.
Average	Number	Returns the arithmetic mean for the field selected for aggregation.
Standard Deviation	Number	Returns the sample standard deviation computed on the field selected for aggregation.
Standard Deviation Population	Number	Returns the population standard deviation computed on the field selected for aggregation.
Variance	Number	Returns the sample variance (unbiased variance) computed on the field selected for aggregation.
Variance Population	Number	Returns the population variance (biased variance) computed on the field selected for aggregation.

After you create your group and aggregate node, you can view the fields that are created based on the node.

EXAMPLE You can group opportunities by Campaign field and find the sum of the amount by defining an aggregate.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_group_aggregate.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
