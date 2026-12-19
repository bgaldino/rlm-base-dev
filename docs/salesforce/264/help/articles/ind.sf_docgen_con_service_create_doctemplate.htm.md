---
article_id: ind.sf_docgen_con_service_create_doctemplate.htm
title: Create a Document Template by Using Context Service for Document Generation
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_con_service_create_doctemplate.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_con_service_docgen_one.htm
fetched_at: 2026-12-17
---

# Create a Document Template by Using Context Service for Document Generation

Upload and configure a Microsoft 365, Microsoft Word or PowerPoint template. Then, use Context Service to replace tokens with Salesforce data during document generation.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions
USER PERMISSIONS NEEDED
To create a document template:	DocGen Designer
NOTE Data Transform provides feature parity between Context Service and OmniDataTransform, and can be used alongside Context Service to apply transformations.

Prerequisites:
To use Context Service in a document template, make sure you’ve created a context definition and context mapping and activated your context definition.
Make sure you have a Microsoft Word or PowerPoint file ready to associate with the Context Service token mapping method when you create the document template. To include tokens, see Tokens in Microsoft Word or Microsoft PowerPoint Documents.

From the App Launcher, open Design Document Template.
Enter a Name for your template.
Choose the Template Type (Word or PowerPoint).
The default token mapping format is JSON, and Context Service is the default token mapping method.
Select the context definition and the associated context mapping.
Drag the .docx or .pptx file from your computer to the document template designer, or click Browse to find the file.
Save your changes.
After you activate the document template, you can't delete the Microsoft Word or PowerPoint file associated with it. You can deactivate the template and change the file associated with the template.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_con_service_create_doctemplate.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
