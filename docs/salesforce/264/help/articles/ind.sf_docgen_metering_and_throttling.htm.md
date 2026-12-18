---
article_id: ind.sf_docgen_metering_and_throttling.htm
title: Metering and Throttling in Salesforce Document Generation
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_metering_and_throttling.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_overview_one.htm
fetched_at: 2026-12-17
---

# Metering and Throttling in Salesforce Document Generation

Metering measures resource utilization levels and throttling controls resource access and use based on defined rules.

Metering

Metering measures the number of server-side documents that you generate hourly and daily. The default hourly and daily limits for processing server-side document generation requests can be found in Document Generation Limitations.

Throttling

Throttling maintains consistency and resilience of the server-side document generation service by managing incoming server-side document generation requests from multiple orgs. Throttling can also prevent service degradation caused by high volume of requests at peak hours by blocking requests that exceed the default limits. The request details are saved in the Document Generation Processes entity. You can retrieve the blocked requests and retry the server-side document generation.

View Document Generation Requests

You can view the document generation requests and their status from the Document Generation Processes page.

Use this sample URL to view the Document Generation requests: https://{{baseUrl}}/lightning/o/DocumentGenerationProcess/home. Replace the base url with your org details.

Here's an example of the Document Generation Processes page. In this example, there are blocked document generation requests because the daily limit has been reached.

Salesforce Document Generation Hourly and Daily Org Limits
The system applies limits to the number of server-side and client-side documents an org can generate hourly and daily.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_metering_and_throttling.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
