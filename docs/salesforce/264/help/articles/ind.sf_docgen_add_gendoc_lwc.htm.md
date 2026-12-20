---
article_id: ind.sf_docgen_add_gendoc_lwc.htm
title: Add the Generate Document Component to a Record Page
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_add_gendoc_lwc.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_generate_doc_lwc_overview.htm
fetched_at: 2026-12-17
---

# Add the Generate Document Component to a Record Page

Add the Generate Document Lightning Web Component to a Lightning record page to generate documents directly from the record.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions
USER PERMISSIONS NEEDED
To add the Generate Document LWC:	

DocGen User

OR

DocGen Designer

Before you begin:

Configure document templates and data mappings.
Make sure that the document generation feature is enabled in your org.
Verify that you have access to the required objects and templates.

For illustration purpose, we use Contract object.

From Setup, go to Object Manager and select the Contract object.
Open Lightning Record Pages.
Select an existing record page.
You can also create a page.
Click Edit.
In Lightning App Builder, locate Generate Document in the components list.
Drag the Generate Document component onto the page.
Configure required component properties.
Specify values such as Service Function, Context ID, Document Template ID, and Document Title. Component behavior depends on the configured properties.
Merge additional PDFs with the generated document.
Select Merge PDF as the Service Function.
Enter a comma-separated list of PDF file IDs in the PDF Document Identifiers List.
The order of IDs determines the final document sequence.
Select Show Generate Button, and enter a label for the button.
Save and activate the page.
You can generate and attach documents directly from the record page.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_add_gendoc_lwc.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
