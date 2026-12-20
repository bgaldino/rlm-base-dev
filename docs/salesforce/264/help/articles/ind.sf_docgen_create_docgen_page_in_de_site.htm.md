---
article_id: ind.sf_docgen_create_docgen_page_in_de_site.htm
title: Create a Document Generator Page with Omniscript in a Digital Experience Site
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_create_docgen_page_in_de_site.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_setup_de_users_eighteen.htm
fetched_at: 2026-12-17
---

# Create a Document Generator Page with Omniscript in a Digital Experience Site

Create and publish a new page in your Digital Experience site to host an Omniscript for document generation. ADE dd the page to the navigation menu to give external users a quick, centralized way to access and generate documents.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions
USER PERMISSIONS NEEDED
To create a page in the Digital Experience site	DocGen Designer
From Setup, in the Quick Find box, enter Digital Experiences and select Digital Experiences.
Under All Sites, click the Builder link for CLMPartnerCommunitySite.
Create a page.
In Experience Builder, click the Pages dropdown, and click + New Page.
Select Standard Page and click Next.
Select a layout and click Next.
For example, choose the 1 full-width column layout.
Enter a name in the Name field.
For example, Document Generator. If the API Name shows an error, manually change it to documentgenerator.
Click Create.
Add the Omniscript component.
Click the Components icon.
Search for Omniscript.
Drag the Omniscript component into the content area.
In the properties panel, set Type to docGenerationSample and Sub Type to CoreSingleDocLWC.
Close the properties panel.
Publish the site.
Click Publish in the top right corner of the Experience Builder.
In the confirmation dialog, click Publish again.
The site publishes and the page is available.
Add the page to the navigation menu.
In the Navigation menu, click Edit Default Navigation.
Click + Add Menu Item.
For Name, enter Document Generator.
For Type, select External URL.
For URL, enter your site’s base URL followed by /{api name}.
For example: https://yourdomain.com/CLMPartnerCommunitySite/s/documentgenerator
Click Save Menu.
Publish the site again.
Click Publish in the top right corner of the Experience Builder.
In the confirmation dialog, click Publish.
The navigation menu updates and is live.
Verify the menu item.
Open your Salesforce site.
Click Document Generator in the navigation bar.
The page loads with the Omniscript, ready for document generation.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_create_docgen_page_in_de_site.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
