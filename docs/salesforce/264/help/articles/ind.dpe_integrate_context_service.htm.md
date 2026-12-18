---
article_id: ind.dpe_integrate_context_service.htm
title: Integrate Data Processing Engine with Context Service
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_integrate_context_service.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_on_demand.htm
fetched_at: 2026-12-17
---

# Integrate Data Processing Engine with Context Service

Integrate the Data Processing Engine (DPE) definitions with Context Service to read data from context definitions, transform it, and write it back to a specified JSON structure for downstream processes.

REQUIRED EDITIONS
View supported editions.
What is a Context Definition?

Context Definitions contain a complete set of information required to execute a particular process. Using context definitions, you can efficiently access data through every step of your app’s processes.

To see the standard definitions available in your org, in Setup, find and select Context Definitions.

You can extend, clone, or edit context definitions and simplify the sharing of business application data with other features in Context Service. See Context Service.

Business Use Case: Transform Data for Document Generation

Context Service uses the Data Processing Engine (DPE) to facilitate advanced data transformations for Document Generation (DocGen) within Salesforce Revenue Cloud. DocGen streamlines the creation of contracts, proposals, and invoices by using templates. While context definition and mapping manage the basic JSON data structure, DPE carries out complex, scalable transformations tailored to your business needs.

EXAMPLE Use DPE to transform product bundle and quote line hierarchies, group data by price range or product selling model, and apply formulas to derive calculated values.
Configure Context Definitions as Data Sources
Read data from a context definition into Data Processing Engine definitions to transform and pass it for downstream processing.
Configure Writeback Nodes as JSON
Configure a JSON output to send transformed context data to downstream processes in the required format and hierarchy.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_integrate_context_service.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
