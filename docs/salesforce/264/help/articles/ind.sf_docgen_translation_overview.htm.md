---
article_id: ind.sf_docgen_translation_overview.htm
title: Generate Documents by Using User Locale Settings
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_translation_overview.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_contracts_document_management_in_salesforce.htm
fetched_at: 2026-12-17
---

# Generate Documents by Using User Locale Settings

Generate documents that reflect a user’s language and regional settings. Translate token data for objects and fields that support translation. Apply locale-specific currency, date, and time formats based on the current user’s settings. Control translation at the document generation request level and refine behavior at the context definition level.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions
How Localization Works

Localization makes sure that generated documents show data in the language and format defined by the current user’s locale. Apply translation for supported token data and locale-specific formatting for currency, date, and time. Configure translations by using Translation Workbench. Document generation retrieves translated values at run time when localization is enabled.

Localization applies when you use Context Service as the token mapping type and control it by using the localization flag in the document generation request. If you don’t turn on localization, document generation uses the org’s default language and regional settings.

Key Capabilities
Translate supported token-based data such as product names.
Apply localization across document generation scenarios by using a localization flag.
Control localization behavior at the document level and refine translation at the field level.
Considerations
Configure translations by using Translation Workbench before enabling localization.
Use Context Service as the token mapping type for localization.
Use the Keep Localization setting to control translation at the field level and apply localization selectively.
Apply default org settings when localization is turned off.
Apply translation only to fields and metadata that support Translation Workbench.
Select a font that supports the required languages for document rendering.
Use language-specific templates if the font doesn’t support the language.
Support translated text, locale-specific currency, and date and time formats through localization.
Use the Keep Localization setting in the context definition to exclude translation for specific fields while retaining locale-based formatting, such as currency and date.
Turn on Localization for Document Generation
Configure localization settings to generate documents with translated content and locale-specific formatting. Control localization at the document generation request level and refine behavior at the field level.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_translation_overview.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
