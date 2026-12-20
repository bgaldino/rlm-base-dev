---
article_id: ind.sf_docgen_document_generation_types_seven.htm
title: Identify Your Document Generation Type
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_document_generation_types_seven.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_overview_one.htm
fetched_at: 2026-12-17
---

# Identify Your Document Generation Type

Learn how to recognize whether you're using client-side, server-side Document Generation 1.0, or 2.0 by reviewing your Salesforce settings, and the properties of your generated pdf documents. Understanding your current document generation mode is essential for optimizing your document creation process and adhering to any limitations.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions
Document Generation Versions, Types, and Verification
DOCUMENT GENERATION VERSION	DOCUMENT GENERATION TYPE	KEY SETTINGS	SUPPORTED MANAGED PACKAGES	WHAT IT IS ABOUT	HOW TO CONFIRM
1.0	Client‑Side document generation	Enable Server‑Side Document Generation setting = Off	
Omnistudio (OS)
Industries Communications, Media, Energy & Utilities (CME)
Insurance (INS)
Vlocity Government (PS)
	Documents are generated in the user's browser. This method is only supported in Document Generation 1.0.	The preview appears immediately when document generation is initiated. In contrast, server-side generation shows a processing window before preview.
1.0	Server‑Side document generation with managed package	
Enable Server‑Side Document Generation setting = On
Design Document Template within Salesforce = Off
	Omnistudio (OS)	Documents are generated server-side. Templates are created using the Omnistudio Document Template Designer.	The PDF’s properties show PDFTron as the producer, confirming use of Document Generation 1.0.
1.0	Server‑Side document generation without managed package	
Enable Server‑Side Document Generation setting = On
Design Document Template within Salesforce = On
	N/A	Documents are processed server-side using the standard Salesforce template designer, independent of managed packages.	The PDF’s properties show PDFTron as the producer, confirming Document Generation 1.0.
2.0	Server‑Side document generation with managed package	
Enable Server‑Side Document Generation setting = On
Design Document Template within Salesforce = On or Off (both supported).
Post installation or upgrade steps are completed.
	
Omnistudio (OS)
Industries Communications, Media, Energy & Utilities (CME)
Insurance (INS)
Vlocity Government (PS)
	PDF document generation is handled entirely on the server with enhanced capabilities of Document Generation 2.0.	The PDF’s properties show Aspose as the producer, confirming Document Generation 2.0.
2.0	Server‑Side document generation without managed package [Salesforce Document Generation]	
Enable Server‑Side Document Generation setting = On
Design Document Template within Salesforce = On or Off (both supported).
Configuration steps are completed.
	N/A	PDF document generation is fully server-based and does not rely on managed packages.	The PDF’s properties show Aspose as the producer, confirming Document Generation 2.0.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_document_generation_types_seven.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
