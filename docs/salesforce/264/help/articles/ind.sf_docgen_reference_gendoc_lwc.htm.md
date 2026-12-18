---
article_id: ind.sf_docgen_reference_gendoc_lwc.htm
title: Generate Document Component Properties
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_reference_gendoc_lwc.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_generate_doc_lwc_overview.htm
fetched_at: 2026-12-17
---

# Generate Document Component Properties

Use the Lightning App Builder to add the Generate Document component to a record page, or integrate it into a Screen Flow to create a guided document generation experience for users.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions

Review the Generate Document component’s configuration details and behavior.

Component Details
PROPERTY	DESCRIPTION
Component Label	Generate Document
API Name	GenerateDocument
Supported Formats	DOCX, PPTX, PDF
Invocation Context	Lightning record pages and Screen Flow
Output Behavior	Generates and attaches documents to records
Dependencies	Salesforce Document Generation setting turned on
Configuration Properties

When configuring the component in the Lightning App Builder or a Screen Flow, make sure to define the required parameters. The available service functions are:

generatedocument
generatepdf
generatedocumentwithtokendata
mergepdf
FIELD	REQUIRED OR OPTIONAL	APPLICABLE SERVICE FUNCTION	DESCRIPTION	AVAILABLE VALUES	DEFAULT VALUE
ID	Auto-updated	All	

Specifies the Salesforce record ID, such as Contract, Quote, or Opportunity, used to generate and attach the document.

The component automatically fetches this value when it renders on a record page.

	Text	NA
Template ID	Required	
generatedocument
generatedocumentwithtokendata
	Specifies the unique ID of the document template (DOCX or PPTX) used for generation	Text	NA
Document Title	Required	All	Specifies the name of the generated document	Text	NA
Service Function	Required	All	Specifies the document generation operation to run	
generatedocument
generatepdf
generatedocumentwithtokendata
mergepdf
	generatedocument
Output Format	Optional	
generatedocument
generatedocumentwithtokendata
	Specifies the format of the generated document	
DOCX
PPTX
PDF
	Template default
Attach Document	Optional	
generatedocument
generatedocumentwithtokendata
	Specifies which version of the document to attach to the record	
Source file
PDF
All
	All
Font Source	Optional	
generatedocument
generatedocumentwithtokendata
	Specifies the font source used during document generation	
Document Font
Rich Text Editor Font
	Document Font
PDF Document Identifier List	Required for merging	mergepdf	Specifies a comma-separated list of PDF file IDs to merge with the generated document. The order of IDs determines the final document sequence.	Text	NA
Context Token Processing Type	Optional	
generatedocument
generatedocumentwithtokendata
	Specifies the context token processing path used for the document generation request. The default value is Regular, which uses standard token processing. Use Large for high volumes of token data across multiple records.	
Regular
Large
	Regular
Update Table of Contents	Optional	
generatedocument
generatedocumentwithtokendata
	Updates the table of contents for the generated document. Supported for documents up to 25 MB.	
True
False
	False
Apply localization	Optional	generatedocument	Applies the user’s locale to context token data. This parameter applies only if the template uses Context Token Mapping. When you enable this option, the component uses translated text and applies localized date, time, and currency formats.	
True
False
	False
Show generate button	Optional	All	Shows the button that you can use to trigger document generation	
True
False
	False
Button Title	Optional	All	Button name to generate documents. If merge is configured, it also merges selected PDF files	Generate Document	Generate Document
Use Large File Size Processing	Optional	
generatedocument
generatedocumentwithtokendata
	Routes document generation through large file size (LFS) infrastructure instead of the standard process.	
True
False
	False

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_reference_gendoc_lwc.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
