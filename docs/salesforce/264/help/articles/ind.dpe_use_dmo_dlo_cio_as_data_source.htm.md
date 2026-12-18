---
article_id: ind.dpe_use_dmo_dlo_cio_as_data_source.htm
title: Use Salesforce Object and Data 360 Objects as Data Sources
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_use_dmo_dlo_cio_as_data_source.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_create_data_source_node_datacloud_runtime.htm
fetched_at: 2026-12-17
---

# Use Salesforce Object and Data 360 Objects as Data Sources

In the Data 360 runtime, you can use Salesforce objects and Data 360 objects such as data lake objects (DLOs), data model objects (DMOs), or calculated insights objects (CIOs) as data sources.

REQUIRED EDITIONS
View supported editions.
USER PERMISSIONS
NEEDED
To configure a datasource node:	View permissions information.

On home orgs, you can use select a data source that resides on the home org or on connected companion orgs. Whereas in companion orgs, you select data sources that reside in the companion org.

In the Configuration section, select the type of object to use as data source.

The data source options that are available depend on the definition's runtime execution object type:

RUNTIME EXECUTION OBJECT TYPE	SUPPORTED DATA SOURCE OBJECT TYPES
Data Lake Objects	
Data lake objects (DLOs)
Salesforce objects
CSV files

To learn more, see Use CSV Files as Data Sources.


Data Model Objects	
Data model objects (DLOs)
Salesforce objects
CSV files

To learn more, see Use CSV Files as Data Sources.


Calculated Insights	Calculated insight objects (CIOs)
IMPORTANT The Salesforce CRM Connector that sends data from the Platform to Data 360 doesn't support a set of standard objects and these unsupported objects can't be used as data source. See the list of unsupported objects in Object Support for CRM Data Streams.
In the Source Object field, select an object, and then click Select Fields to add fields to be used from the source object.
The aliases of the selected fields are automatically filled. The field is then referred to by its alias in the nodes that reference the field.
If you selected Salesforce object as the data source, click Add Related Object to select a related object and then click Select Fields to add its fields as data sources.
The objects listed as related objects have a lookup relationship with the data source object. For related object fields, always specify an alias.
TIP An alternative to adding related objects from a data source in a single Data Source node is to create separate Data Source nodes for each related object. After you've created nodes for all the objects, use Join nodes to join their records using lookup ID fields.
If you added one or more fields to the Salesforce object, then make sure to enable object and field permissions for Salesforce CRM in Data 360.
Save your node configuration.
SEE ALSO
Add a Source Field

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_use_dmo_dlo_cio_as_data_source.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
