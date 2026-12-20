---
article_id: ind.sf_docgen_ctxtransform_basicsetup.htm
title: Set Up Data Transformation for Document Generation
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_ctxtransform_basicsetup.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_ctxtransform_overview.htm
fetched_at: 2026-12-17
---

# Set Up Data Transformation for Document Generation

Convert flat data into hierarchical structures, group records, and calculate values by defining the context and configuring the Data Processing Engine (DPE) structure.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions
USER PERMISSIONS NEEDED
To set up the data transformation structure:	DocGen Designer with Admin Persona
From Setup, in the Quick Find box, enter Context Definitions, and then select Context Definitions.
Create a context definition.
Click New.
Name the definition, and enter the required information.
Turn on Transform available toggle, and then click Next.
Add the required nodes, and click Next.
For example: Quote, and Quote Line Items.
For each node, select an input type, the data type, and values if you have a key-value pair.
Save your context definition.
Configure the data transformation.
Open the context definition.
On the Transform tab, click New Transform.
A DPE window opens.
Configure the data transformation details.
Click Done.
In the DPE, define the sequence and map the parent-child relationships by creating the necessary nodes.
Save and activate the transformation.
SEE ALSO
Work with Data Processing Engine
Context Service

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_ctxtransform_basicsetup.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
