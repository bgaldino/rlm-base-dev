---
article_id: ind.sf_docgen_invoke_gendoc_lwc.htm
title: Add the Generate Document Component to a Screen Flow
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_invoke_gendoc_lwc.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_generate_doc_lwc_overview.htm
fetched_at: 2026-12-17
---

# Add the Generate Document Component to a Screen Flow

Use the Generate Document component in a Screen Flow to generate and optionally merge documents. Customize the flow to filter templates, select files, and control merge behavior. When generation starts, the component processes the request, shows a preview, and provides download options.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions
USER PERMISSIONS NEEDED
To invoke Generate Document LWC from a Screen Flow:	

CLM Admin User

OR

DocGen Designer

Create or open a Screen Flow.
See Use Screen Flows to Interact with Users.
Add a Screen element.
Drag the Generate Document component into the screen.
Map flow variables to the component’s input parameters, such as the Output Document Name, Document Template, recordId, and Service Function.
To merge documents, add PDF IDs, and pass the list to the component.
Save and activate the Screen Flow.
The Flow generates documents as part of a guided process and attaches them to the record.
For users to run the Screen Flow from a record page, create a custom action that launches the Flow from the record page.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_invoke_gendoc_lwc.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
