---
article_id: ind.sf_docgen_ctxtransform_groupby_usecase.htm
title: Create a Group by Transformation for Document Generation
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_ctxtransform_groupby_usecase.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_ctxtransform_overview.htm
fetched_at: 2026-12-17
---

# Create a Group by Transformation for Document Generation

Group line items based on selling model type.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions
USER PERMISSIONS NEEDED
To configure group transformation for Document Generation:	DocGen Designer with Admin Persona

Use Case: A quote contains five line items, where three line items have selling model type set to evergreen and two line items have selling model type set to term defined. Use Group By transformation to show line items grouped by the model type in the document output.

Before you begin:

Make sure that you’ve Set Up Data Transformation for Document Generation.
Make sure you’ve a template that supports grouped sections.
Create a quote with varied selling model types.
Open the context definition.
Add nodes.
Quote
Quote Line Item
Map the required fields in the Quote Line Item, including selling model types.
Grouping depends on the mapped attribute.
From the Transform tab, select the transform you created.
When you open the DPE definition from the Transform tab, the Data Source node is preconfigured with the context data structure. It uses context as the source type, the selected context definition as the source object. It retrieves context data at run time based on the provided identifier, such as a Quote ID.
The Data Source node and Data Source Subtype nodes are preconfigured and mapped to the context definition to retrieve context data at run time by using the Context Instance Identifier, such as the Quote ID.
Configure JSON writebacks.
Make sure that the model type is mapped in the context definition and selected in the subtype node.
Quote Writeback
Quote is the root object and doesn’t require hierarchy. It acts as the container for all child records.
For Source Node, select Quote
For Target Type, select JSON
For JSON Structure, select Simple
Quote Line Item Writeback
Quote Line Item is grouped based on selling model type to organize records into sections.
For Source Node, select QuoteLineItem.
For Target Type, select JSON
Enter a JSON name.
For JSON Structure, select Group
Enter a JSON name.
For Group By, select Selling Model Type to configure the group configuration.
Configure a Composite Writeback node.
Sequence defines how data is nested in the final JSON. Parent nodes must be processed before child nodes.
For Target Type, select JSON
Define the sequence as Quote → Quote Line Item.
Map Node Field to ParentReference (Quote Line Item field).
This mapping links datasets across levels. Without it, child nodes don’t attach to their correct parent hierarchy.
Map Parent Field to Quote ID
Map Node Field to Parent Reference
Save and activate the transformation.
Generate a document using the transformation.
In the document template, for Context Transformation Name, select the transformation.
Make sure that the template tokens align with the grouped JSON structure.
Configure the template to show grouped sections by using the grouping field as the header.
The template must reference the calculated field by using the alias defined in the formula node. The alias must exactly match the field name in the JSON output.
For the input, enter the Quote ID.
The Quote ID acts as the Context Instance Identifier to retrieve and transform data at run time.
Generate the document.
Line items are grouped based on selling model type. Evergreen items appear together in one section, and term-defined items appear together in a separate section.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_ctxtransform_groupby_usecase.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
