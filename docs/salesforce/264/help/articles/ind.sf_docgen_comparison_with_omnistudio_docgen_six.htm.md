---
article_id: ind.sf_docgen_comparison_with_omnistudio_docgen_six.htm
title: Compare Salesforce Document Generation and Omnistudio Document Generation
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_comparison_with_omnistudio_docgen_six.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_overview_one.htm
fetched_at: 2026-12-17
---

# Compare Salesforce Document Generation and Omnistudio Document Generation

Both document generation methods use the same Salesforce platform and licenses, and share several standard features.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions
Similarities Between Salesforce Document Generation and Omnistudio Document Generation
FEATURE	SIMILARITY
Digital Experience Access	Both don’t support Guest Users.
Document Generation and Processing	
Uses the same batch document generation mechanism.
Processes documents server-side through the Document Generation Process.
Follows the same throttling and file size limits. See Salesforce Document Generation Hourly and Daily Org Limits.
Supports Document Generation Omniscripts using templates created in either mode.
Allows templates created in either mode to be used in Salesforce Contracts and Experience Cloud Community.
Works with Standard Omnistudio Content and Runtime.

Template and Data Model	
Shares the same document template data model.
Applies the same Document Settings configuration.
Supports .docx and .pptx template formats.
Supports Microsoft 365 template types with a Salesforce Contracts license.
Doesn't support web template formats.

Tokens and Data Handling	
Uses the same set of document tokens, including variable, conditional, and repeat tokens.
Supports rich text, images, and hyperlink tokens.
Utilizes Data Mappers for data extraction and transformation.
Differences Between Salesforce Document Generation and Omnistudio Document Generation
FEATURE	SALESFORCE DOCUMENT GENERATION	OMNISTUDIO DOCUMENT GENERATION
Client-Side Support	Not Supported	Supported
Custom Class	Not Supported	Supported
Custom Fonts	Supported	Supported
Dynamic Image	Supported	Supported
Omniscripts	

Supported

Single Doc Core - DOCX Serverside (LWC)

	

Supported

Client-side: ​​fndSingleDocxLwc, fndMultiDocxLwc, and singleWebLwc

Server-side: ​​fndSingleDocxServersideLwc


Template Designer	

Supported

Design Document Template designer doesn’t require an Omnistudio package.

	

Supported

Omnistudio Document Template Designer requires an Omnistudio package.


Context Service	Supported	Not Supported

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_comparison_with_omnistudio_docgen_six.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
