---
article_id: ind.sf_docgen_troubleshooting_ref.htm
title: Salesforce Document Generation Troubleshooting Reference
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_troubleshooting_ref.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_overview_one.htm
fetched_at: 2026-12-17
---

# Salesforce Document Generation Troubleshooting Reference

Use this table to identify common issues with Salesforce Document Generation, what they mean, and how to fix them.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Enterprise, Unlimited, and Developer Editions
ISSUE	WHAT IT MEANS	HOW TO FIX IT
We couldn't generate the document. <recordId> + Invalid XML pseudo-attribute 'version' value '	An RTB_ token in the .docx template is wrapped inside a text box, which generates invalid XML and prevents the document from being created.	Open the .docx template in Microsoft Word, locate the RTB_ tokens, remove any surrounding text boxes, and place the token directly in the document body. Save and try again. If the issue persists, contact Salesforce support.
We couldn't generate the document. Could not generate document: Scope parser execution failed. Try again or ask your Salesforce admin for help.	The tokenData passed to DocGen contains a null value within a nested array or object. DocGen can’t process null values in nested token data structures. The issue isn’t caused by JSON payload size. This error can occur even if document generation previously worked.	Inspect the tokenData passed to the document generation call, identify any null values in nested arrays or objects, and remove or replace them with empty string before trying again. If the issue persists, contact Salesforce support.
We couldn't generate the document. <recordId> + Cannot invoke "com.groupdocs.conversion.internal.c.a.w.zzJS.zzwE()" because "" is null. Try again or ask your Salesforce admin for help.	The document template file contains comments. Salesforce Document Generation can't process template files that contain comments.	Open the document template in Microsoft Word, delete all comments, and save the file. Re-upload the document template and try generating the document. If the issue persists, contact your Salesforce account executive.
Bullet points in a document template render correctly when the template is created and used on a Mac. However, if the same template is downloaded and edited on Windows, bullet points display as hollow boxes when the edited template is used for document generation.	The document template DOCX file doesn't have fonts embedded, causing bullet point characters to render incorrectly across operating systems.	
Open the document template in Microsoft Word on Windows.
Go to File > Options > Save.
Under Preserve fidelity when sharing this document:
Select Embed fonts in the file.
Clear Embed only the characters used in the document (best for reducing file size).
Clear Do not embed common system fonts.
Click OK and save the file.
Retry document generation. If the issue persists, contact Salesforce support.

Could not generate document: Multi error	The document template .docx file has comments enabled, or a table in the template has improper font effects.	Open the document template in Microsoft Word and remove all comments. To check a table, select it and press Cmd+D (Mac) or Ctrl+D (Windows). Under Effects, if any option shows a minus sign (-), the table has improper font effects. Delete the table and recreate it.
Document generation process (DGP) request failed and document isn't generated.	When a DocumentGenerationProcess record fails, it doesn't resume automatically. The record stays in your org as a record of the request.	

There are two ways to fix this:

Create a new record: Create a record from the same source that created the original request, such as a trigger, Integration Procedure, Omniscript, Screen flow, or Apex.
Clone the failed record: Use this if the input is correct and the root cause is resolved. Cloning preserves the input values and retries the request. For Apex cloning code, see Resolve a Failed Document Generation Request.

The error "Failed while making http call to: UpdateDocumentGenerationResult with response status code: 403. Reason: ContentVersion creation failed. : Invalid sharing type V" appears when a user tries to generate a document using server-side document generation.	The user has the Query Non Vetoed Files app permission enabled. This permission blocks document generation.	Remove the Query Non Vetoed Files permission from each permission set, permission set group, or profile that grants it to the user. To find these, from Setup open the user's record page, and click View Summary. Search for Query Non Vetoed Files and use Access Granted By drop down to find each permission set, permission set group, or profile that grants it. Disable the Query Non Vetoed Files permission and then retry generating the document. See knowledge article Understanding the "Query Non Vetoed Files" Permission and Salesforce File Access Issues.
Resolve a Failed Document Generation Request
When your document generation process (DGP) request fails, Salesforce doesn't retry it automatically. Create a new record or clone the failed DocumentGenerationProcess record to generate the document.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_troubleshooting_ref.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
