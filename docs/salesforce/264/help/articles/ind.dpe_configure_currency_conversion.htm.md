---
article_id: ind.dpe_configure_currency_conversion.htm
title: Configure Currency Conversion for a Definition
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_configure_currency_conversion.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_currency_conversion.htm
fetched_at: 2026-12-17
---

# Configure Currency Conversion for a Definition

Set the currency conversion preference for a definition in the Data Processing Engine builder. Turn conversion on to consolidate amounts into a single currency, or turn it off to keep the original currencies. For the Data 360 runtime, select the target currency.

REQUIRED EDITIONS
View supported editions.
USER PERMISSIONS
NEEDED
To configure currency conversion for a definition:	View permissions information.

Before you configure currency conversion, confirm that:

Multi-currency is enabled for your org.
Your definition uses the CRM Analytics or Data 360 runtime.
Your data sources include currency values.
The writeback user's currency matches the integration user's currency for definitions with CRM Analytics runtime.

You set the currency conversion preference when you build a definition. The definition honors your preference each time it runs. To use currency conversion in an existing definition, edit the definition and set your preference.

In the Data Processing Engine builder, open the definition that you want to configure.
In the left panel , find the Currency Settings section.
Set the Currency Conversion toggle.
On	Converts currency fields to a single target currency during the run.
Off	Keeps currency fields in their original currency.
Optional: For a Data 360 definition with the toggle on, in Currency, search for and select the target currency ISO code, such as USD, EUR, or GBP.
For the CRM Analytics runtime, no dropdown appears because amounts convert to the integration user's currency. By default, the first available currency value is selected.
Add your data sources and select the currency fields you want to process.
Add the transformation and writeback nodes. Optionally, if Currency Conversion is Off, map the currency ISO code field in the writeback nodes where currency fields are mapped.
Save the definition.

For CRM Analytics runtime definitions, run a full sync after transformation on the local datasets created during the initial sync. The full sync updates those datasets with the latest converted currency values.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_configure_currency_conversion.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
