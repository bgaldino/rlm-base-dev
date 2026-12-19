---
article_id: ind.sf_docgen_rich_text_hyperlinks_server_side.htm
title: Support Rich Text and Hyperlinks for Server-Side Document Generation for Objects
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_rich_text_hyperlinks_server_side.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_dynamic_content_rendering_thirteen.htm
fetched_at: 2026-12-17
---

# Support Rich Text and Hyperlinks for Server-Side Document Generation for Objects

The Doc Generation API Version Type defines the API version to use for document generation. To support rich text and hyperlink tokens for document generation process records and sObjects, set the Doc Generation API Version Type setting from Basic to Advanced.

When using sample Omniscripts, Integration Procedures, or custom classes for server-side document generation, the default setting for the Doc Generation API Version Type is set to Advanced. This configuration enables server-side document generation to handle hyperlinks, images, and rich texts in Salesforce Contracts and Document Generation.

Open the Document Generation Process record.
If you don’t see the Document Generation Process page, enable the Document Generation Processes under Tab Settings for your profile.
Click edit next to Doc Generation API Version Type.
If you don’t see this field, from the Object Manager add the Doc Generation API Version Type field to the page layout.
Select Advanced.
Save your changes.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_rich_text_hyperlinks_server_side.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
