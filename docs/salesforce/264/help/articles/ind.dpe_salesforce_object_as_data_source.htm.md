---
article_id: ind.dpe_salesforce_object_as_data_source.htm
title: Use Salesforce Object as Data Source
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_salesforce_object_as_data_source.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_create_data_source_node_crma_runtime.htm
fetched_at: 2026-12-17
---

# Use Salesforce Object as Data Source

Learn how to use Salesforce objects as data sources in the CRMA runtime.

REQUIRED EDITIONS
View supported editions.
USER PERMISSIONS
NEEDED
To configure a datasource node:	View permissions information.
In the Configuration section, select Object as the data source.
In the Source Object field, select an object, and then click Select Fields to add fields to be used from the source object. The aliases of the selected fields are automatically filled. The field is then referred to by its alias in the nodes that reference the field.
Click Add Related Object to select a related object and then click Select Fields to add its fields as data sources.
The objects listed as related objects have a lookup relationship with the data source object. For related object fields, always specify an alias.
TIP An alternative to adding related objects from a data source in a single Data Source node is to create separate Data Source nodes for each related object. After you've created nodes for all the objects, use Join nodes to join their records using lookup ID fields.
Save your node configuration.
EXAMPLE If you select Account as a data source and want the data source to contain information about contacts, select Contact as the related object. Or, create a separate data source with Contact as the source object.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_salesforce_object_as_data_source.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
