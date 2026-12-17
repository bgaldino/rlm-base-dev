---
article_id: ind.dpe_salesforce_object_as_wb.htm
title: Use Salesforce Object as Target Object
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_salesforce_object_as_wb.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_configure_writeback_crma.htm
fetched_at: 2026-12-17
---

# Use Salesforce Object as Target Object

Let's learn how to use Salesforce objects as target writeback objects in the CRMA runtime.

REQUIRED EDITIONS
View supported editions.
In the Configuration section, select Salesforce Object as the target type for the source node.
In the Action Type dropdown, select one of the following action types:
	
Insert	Adds records to the target object with the data that you want to write back. To insert, map the mandatory fields from the target object to a field from the source node.
Update	Updates records of the target object with the data that you want to write back. To update, map the mandatory fields in the target object to a field from the source node.
Upsert	Update or add records to the target object with the data that you want to write back. Select Allow non-editable fields when you have one or more target object fields where you can insert new data without updating existing data. Use a Salesforce ID or an external ID to ensure the system can accurately match and either update existing records or insert new ones based on the value in that field.
Delete	Deletes existing records in the org.
In Target Object, select the object that you want to write the data back to or delete records from.
In User with Writeback Permission, add a user with permissions to create target object records. Only users with the System Administrator permission can be selected as writeback users.
In Writeback Sequence, specify a whole number that indicates the processing order for the writeback object node when the definition is run.
Select Update changed records only to update or upsert data for only those records that have changed. If a definition is run multiple times, the option updates only the records that changed after the last run.
In the Field Mapping section, map source node fields with target object fields. The field mappings determine the values to be added to the new or updated target object records. To delete records from the target object, map the source node field and the target object field that uniquely identify the records that you want to delete.
If you're upserting records, select the ID Field checkbox next to the mapping to use a Salesforce ID or external ID. This allows the system to accurately match and either update existing records or insert new ones based on the value in that field.
To simplify field mapping process, use Einstein generative AI to generate field mapping suggestions.
In the Related Field Mapping section, specify the relationship name, the parent object, and the target field of the related object.
Use related field mapping to map related fields to populate the lookup or master-detail field of an object when there’s no corresponding Salesforce ID for that record. The relationship name works like a pseudo-field to get information about the related object. Also, use related field mapping to insert, update, or upsert records.
Save your node configuration.
SEE ALSO
Map Related Fields by Using Einstein

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_salesforce_object_as_wb.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
