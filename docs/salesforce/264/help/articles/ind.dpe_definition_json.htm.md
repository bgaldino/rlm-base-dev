---
article_id: ind.dpe_definition_json.htm
title: Build Data Processing Engine Definitions in a JSON File
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_definition_json.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_work_with_dpe.htm
fetched_at: 2026-12-17
---

# Build Data Processing Engine Definitions in a JSON File

Build a Data Processing Engine definition in a JSON file and then upload it to the builder. You can also download the definition, make changes, and then upload the updated definition.

REQUIRED EDITIONS
View supported editions.
USER
PERMISSIONS NEEDED
To create a definition:	View permissions information.

Keep these things in mind when you upload and download definition JSONs:

Upload a JSON with the status of the definition as inactive.
A definition’s process type can’t be changed.
A definition’s name can’t be changed.
Ensure that the JSON file is structured in a way that’s supported by the BatchCalcJobDefinition Metadata API.
The JSON file size is 600 KB or less.
The name of the JSON file contains only alphanumerics and underscores.
From Setup, in the Quick Find box, enter Data Processing Engine, and then select Data Processing Engine.
Click New.
Specify the name and the process type of the definition.
Click Create.
Click New Data Source and define the node.
You can download definitions with at least one Data Source node.
Save your changes.
Click . The definition is downloaded as a JSON file in your local system.
Edit the downloaded JSON file.
Click 
Click Upload File.
Select the updated JSON file from your system.
Click Upload.
EXAMPLE If you name the definition as Test Definition JSON, specify the Process Type as Standard, and select the Order as the data source, here’s what the definition looks like.
{
	"FullName": "Test_Definition_JSON",
	"Metadata": {
		"processType": "DataProcessingEngine",
		"status": "Inactive",
		"label": "Test Definition JSON",
		"datasources": [
			{
				"name": "Order",
				"label": "Order",
				"sourceName": "Order",
				"type": "StandardObject",
				"fields": [
					{
						"name": "Id",
						"dataType": "Text",
						"displaySequence": 1
					},
					{
						"name": "Status",
						"dataType": "Text",
						"displaySequence": 1
					},
					{
						"name": "TotalAmount",
						"dataType": "Numeric",
						"displaySequence": 1
					}
				]
			}
		]
	}
}

Now, the downloaded JSON is edited to ensure that it writes back a discounted amount for orders that are in the Draft status. Here’s what the edited JSON looks like:

{
	"FullName": "Test_Definition_JSON",
	"Metadata": {
		"processType": "DataProcessingEngine",
		"status": "Inactive",
		"label": "Test Definition JSON",
		"isTemplate": false,
		"datasources": [
			{
				"name": "Order",
				"label": "Order",
				"sourceName": "Order",
				"type": "StandardObject",
				"fields": [
					{
						"name": "Id",
						"dataType": "Text",
						"displaySequence": 1
					},
					{
						"name": "Status",
						"dataType": "Text",
						"displaySequence": 1
					},
					{
						"name": "TotalAmount",
						"dataType": "Numeric",
						"displaySequence": 1
					}
				]
			}
		],
		"filters": [
			{
				"name": "Filter_Draft_Orders",
				"label": "Filter Draft Orders",
				"sourceName": "Order",
				"filterCondition": "1",
				"criteria": [
					{
						"sourceFieldName": "Status",
						"operator": "Equals",
						"value": "Draft",
						"sequence": 1
					}
				]
			}
		],
		"writebacks": [
			{
				"name": "Write_Back_Discounted_Amount_for_Orders",
				"label": "Write Back Discounted Amount for Orders",
				"sourceName": "Discounted_Amount",
				"targetObjectName": "Order",
				"operationType": "Update",
				"writebackSequence": 1,
				"writebackUser": "005RM000002CkavYAC",
				"fields": [
					{
						"sourceFieldName": "Id",
						"targetFieldName": "Id"
					},
					{
						"sourceFieldName": "DiscountedAmount",
						"targetFieldName": "Discounted_Amount__c"
					}
				]
			}
		],
		"transforms": [
			{
				"name": "Discounted_Amount",
				"label": "Discounted Amount",
				"sourceName": "Filter_Draft_Orders",
				"expressionFields": [
					{
						"expression": "{TotalAmount} * .8",
						"alias": "DiscountedAmount",
						"dataType": "Numeric",
						"length": 14,
						"decimalPlaces": 2
					}
				],
				"transformationType": "Expression"
			}
		]
	}
}

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_definition_json.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
