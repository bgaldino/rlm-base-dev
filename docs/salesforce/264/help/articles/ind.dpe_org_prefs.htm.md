---
article_id: ind.dpe_org_prefs.htm
title: Prerequisites for Data Processing Engine
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_org_prefs.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_setup_parent.htm
fetched_at: 2026-12-17
---

# Prerequisites for Data Processing Engine

Configure prerequisite Salesforce products that Data Processing Engine uses to run definitions and to offer generative AI capabilities to users.

REQUIRED EDITIONS
View supported editions.
Definition Runtime Platform Requirements

Data Processing Engine supports these definition runtime platforms. Before you start creating and running definitions, make sure that your company's preferred runtime platform is ready.

CRM ANALYTICS	DATA 360	ON-DEMAND
Turn on Data Pipelines	

Set Up and Turn On Data 360

AND

Provide the Data Cloud Architect permission set access to the default data space and other data spaces in which definitions are created

AND

Provide Data Cloud permission sets access to data spaces, see Associate a Permission Set with a Data Space

AND

Turn on CSV File Import to upload CSV files as data sources

	Confirm that your org has the Data Processing Engine On Demand permission set license to run on-demand definitions. If your org doesn't have the permission set license, contact your Salesforce account executive.
Generative AI Requirements

To generate field mapping suggestions in Writeback Object nodes, turn on Einstein Generative AI.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_org_prefs.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
