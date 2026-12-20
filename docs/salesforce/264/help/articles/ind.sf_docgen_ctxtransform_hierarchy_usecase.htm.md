---
article_id: ind.sf_docgen_ctxtransform_hierarchy_usecase.htm
title: Create a Hierarchy Transformation for Document Generation
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_ctxtransform_hierarchy_usecase.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_ctxtransform_overview.htm
fetched_at: 2026-12-17
---

# Create a Hierarchy Transformation for Document Generation

Use a parent–child transformation to turn source data from records in your org into a hierarchy for document generation, so repeating sections and tables can show parent and child records the way you model relationships in Salesforce. The structure can follow a single object, for example, a parent record and its child records or a chain of related objects and record relationships such as a header and lines, or region and subordinate levels. The document output reflects that hierarchy instead of a flat list of line items or fields.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions
USER PERMISSIONS NEEDED
To configure a hierarchy transformation for Document Generation:	DocGen Designer with Admin Persona

Use Case: A quote contains standalone products, such as monitor and headset, as well as bundle products such as Laptop Pro Bundle that includes items like laptop and mouse. Use hierarchy transformation to show bundle items under their parent product while keeping standalone items separate in the document output.

Before you begin, make sure that you’ve Set Up Data Transformation for Document Generation.

Create a document template that supports hierarchical data using children or related records.
This example creates a template for a product quote. You can have up to five levels of nesting.
Create a quote with standalone and bundled quote line items.
In the Context Definition, add the nodes to define the parent-child relationships in the hierarchy.
Each node represents a dataset to transform in DPE. In this example, the notes are Quote and Quote Line Item. These nodes later become Data Source Subtype nodes in DPE.
Add relationship fields required for hierarchy.
The system doesn’t automatically infer hierarchy. These fields explicitly define how records relate to each other. Parent quote line item ID enables self-referencing relationships required for bundle structures.
Quote ID
Parent Quote Line Item ID
Configure field mapping to identify the parent-child links.
DPE relies on mapped fields to build relationships. If these fields aren’t mapped, hierarchy construction fails because DPE can’t identify parent-child links.
Map Quote ID to ID
Map Parent Reference to Quote ID
Map QuoteLineItemId to Quote Line Item ID
Map Parent Quote Line Item ID to Parent Quote Line Item ID
On the Transform tab, select the transform that you created.
When you open the DPE definition from the Transform tab, the Data Source node is preconfigured with the context data structure. It uses context as the source type, the selected context definition as the source object. It retrieves context data at run time based on the provided identifier, such as a quote ID.
The Data Source node and Data Source Subtype nodes are preconfigured and mapped to the context definition to retrieve context data at run time by using the Context Instance Identifier, such as the Quote ID.
Configure the Quote writeback.
Because Quote is the root object, use a simple JSON structure to make sure that the parent-level data remains flat and acts as the container for the child records.
For Source Node, select Quote.
For Target Type, select JSON.
For JSON Structuree, select Simple,
Enter a JSON name.
Under Field Mapping, map only the required fields.
Only selected fields are passed to downstream nodes and included in the final JSON output. Including unnecessary fields increases the payload and impacts performance.
Configure Quote Line Item writeback.
Hierarchy structure is required to represent bundle relationships. Quote Line Item contains self-referencing data, which convert into nested JSON.
For Source Node, select Quote.
For Target Type, select JSON
For JSON Structure, select Hierarchy
Enter a JSON name.
Under Field Mapping, map only the required fields.
To configure the hierarchy configuration, set Parent Identifier to Parent Quote Line Item ID, and Record Identifier to Quote Line Item ID.
Parent Identifier defines the parent-child relationship, and Record Identifier uniquely identifies each node. Together, they help DPE to construct the hierarchy tree.
Configure Composite Writeback node.
Composite Writeback combines multiple writebacks into a single structured JSON output. Without it, DPE can’t merge Quote and Quote Line Item data into one hierarchy.
Define the sequence as Quote → Quote Line Item.
The sequence defines the nesting order in the final JSON. Parent objects must appear before child objects.
Map Parent Field to Quote ID
Map Node Field to Parent Reference
This mapping links child records (Quote Line Items) to their parent (Quote). Without this mapping, child records won’t be attached to the correct parent node.
For Target Type, select JSON.
Save and activate the transformation.
Generate a document using the transformation.
In the document template, for Context Transformation Name, select the transformation.
For the input, enter the Quote ID.
The Quote ID acts as the Context Instance Identifier to retrieve and transform data at run time.
Generate the document.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_ctxtransform_hierarchy_usecase.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
