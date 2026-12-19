---
article_id: ind.sf_docgen_metered_addon_license.htm
title: DocGenPlus Add-On Licenses for Salesforce Document Generation
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_metered_addon_license.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_who_can_use_four.htm
fetched_at: 2026-12-17
---

# DocGenPlus Add-On Licenses for Salesforce Document Generation

The DocGenPlus add-on license supports usage-based document generation for standalone Sales Cloud, Service Cloud, and Field Services offerings. The usage-based licensing applies to customers who purchased Revenue Events Starter Pack SKU starting in Winter ‘26. For every document generation request, one Revenue Event is consumed.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions
Bundling and Consumption Details

Understand how the DocGenPlus add-on is bundled, and applied across SKUs and customer types to ensure consistent licensing and billing.

CATEGORY	DETAILS
Bundling	The $0 Revenue Events Starter Pack SKU includes the DocGenPlus add-on for standalone Sales Cloud, Service Cloud, and Field Services offerings.
Consumption metric	Revenue Events
Consumption Rate	Each document generation request consumes one revenue event.
Bundled Revenue Events	
The starter pack SKU includes 1,000 Revenue Events per month, calculated based on the contract term. For example, for a 12-month term, the pack includes 12,000 revenue events. Events are prorated for shorter contract terms. See Revenue Events Rate Card.
DocGenPlus Addon provides 10000 DocGen Designer PSLs.

Omnistudio Dependency	Document generation supports data extraction through Context Services and Omni Datamappers. Omnistudio licenses are not part of the Revenue Events Starter Pack SKU. Customers without Omnistudio license can use Context Services to generate documents.
Cloud Scope	

DocGen functionality through the Revenue Events Starter Pack SKU is supported for Sales Cloud, Service Cloud, and Field Services. For these customers, the recommended method for document generation is Context Services, which doesn’t require any additional licenses.

DocGen is also supported at $0 (unmetered) for Revenue Cloud SKUs (RCA, RCB, RCG), Salesforce Contracts, and all Industry Cloud SKUs and doesn’t consume Revenue Events in these scenarios.

Metering for DocGen Usage

DocGen usage is metered or unmetered based on the SKU and entitlement configuration in your org. Metering means that document generation activity consumes Revenue Events, while unmetered scenarios don’t consume Revenue Events.

Metered and Unmetered Conditions

Metering depends on the org’s SKU and entitlement combination. DocGen usage is metered only when the org is provisioned with the Revenue Events Starter Pack without any Revenue Cloud or Industry Cloud SKUs or Salesforce Contracts SKU. In all other scenarios listed, DocGen usage isn’t metered.

SKUS PROVISIONED IN THE ORG	DOCGEN BEHAVIOR	METERING TYPE
Revenue Events Starter Pack only (Sales or Services or Field Services Cloud) and DocGenPlus add-on is bundled.	DocGen usage is tied to Revenue Events.	Metered (Revenue Events)


Revenue Cloud Advanced (RCA)

OR

Revenue Cloud Billing (RCB)

OR

Revenue Cloud Growth (RCG)

	DocGen usage isn’t tracked for Revenue Events.	Unmetered


Industries Cloud SKUs (existing/legacy) - via $0 Document Generation SKU / bundled DocGen Designer Add On

	DocGen is included at $0 for Industry Cloud SKUs.	Unmetered


Revenue Events Starter Pack

AND

Revenue Cloud (RCB, RCA, RCG)

OR

Industries Cloud SKUs

	DocGenPlus add-on is available through Revenue Events Starter Pack. However, usage isn’t metered when the org is entitled via Revenue Cloud or Industry Cloud.	Unmetered
Salesforce Contracts SKUs	DocGen is included at $0 for Salesforce Contracts.	Unmetered
No DocGenPlus add-on license present	Any other DocGen combination where DocGenPlus add-on isn’t available.	Metering not applicable
Impact on Existing Customers
Customers with Revenue Cloud Advanced (RCA), Revenue Cloud Billing (RCB), or Revenue Cloud Growth (RCG): Document generation under these SKUs is provided at $0 and isn’t metered.
Customers with both DocGenDesigner add-on (Unmetered) and new DocGenPlus add-on (Metered): If you have a SKU that has DocGen Designer add-on, for example as part of Industry Cloud SKUs, and later purchase the Revenue Starter Pack SKU (DocGenPlus add-on) as part of the Revenue Events Starter SKU, document generation isn't metered or charged.
Customers with Salesforce Contracts or Industry Cloud SKUs who later add SKU that contains DocGenPlus add-on, document generation isn’t metered or charged.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_metered_addon_license.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
