---
article_id: ind.sf_docgen_enable_server_side_docgen_setting_omnistudio_pkg.htm
title: Enable Server-Side Document Generation Setting for Salesforce Document Generation
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_enable_server_side_docgen_setting_omnistudio_pkg.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_set_up_salesforce_docgen_nine.htm
fetched_at: 2026-12-17
---

# Enable Server-Side Document Generation Setting for Salesforce Document Generation

Server-Side document generation is an asynchronous process that's built for large and rendering-heavy documents and to generate documents in batches. Server-Side document generation is only supported in customer orgs, and it isn't enabled by default.

The Salesforce admins can directly enable the server-side document generation feature. To enable Server-Side document generation, configure the document generation setting.

NOTE Enabling server-side document generation feature In Government Cloud and Government Cloud Plus environments could send data outside the authorized boundaries. For information on how to ensure your Salesforce org is configured to maintain FedRAMP/DoD compliance, refer to the Feature Enablement and Authorization Boundary Considerations section in the latest Salesforce Government Cloud and Government Cloud Plus Customer Configuration User Guide. For more information, contact your Salesforce Account Executive. To view a list of products and features available for Government Cloud, see ​Government Cloud Available Products and Features ​.
From Setup, click Feature Setting, click Document Generation, and then click Document Generation Settings.
Click New.

The Document generation setting page opens.

Specify these parameters:
Label: DocumentGenerationSetting
Document Template Library Name: DocgenDocumentTemplateLibrary
NOTE Ensure that the DocGenDocumentTemplateLibrary is available on the Libraries tab. If it isn't available, you must add the DocGenDocumentTemplateLibrary. To view the Libraries tab, select the Salesforce CRM Content User option in your user profile. From Setup, go to Users, and then click Edit on your user profile.
Preview Type: PDF
Turn on the Enable Server-Side Document Generation setting.
Click Create.
NOTE Client-Side document generation is supported by default with the DocGen license. No additional configurations are required to enable client-side document generation feature.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_enable_server_side_docgen_setting_omnistudio_pkg.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
