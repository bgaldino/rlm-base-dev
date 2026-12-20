---
article_id: ind.sf_docgen_hourly_and_daily_org_limits_eight.htm
title: Salesforce Document Generation Hourly and Daily Org Limits
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_hourly_and_daily_org_limits_eight.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_metering_and_throttling.htm
fetched_at: 2026-12-17
---

# Salesforce Document Generation Hourly and Daily Org Limits

The system applies limits to the number of server-side and client-side documents an org can generate hourly and daily.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions
NOTE The batch document generation processing limit is 2.5k documents per hour for files smaller than 1 MB. Processing larger files in a batch reduces the overall throughput per hour. In sandbox environments, the DocGen throughput limit is 300 documents per hour and 7,200 documents per day per org.
CORE	DOCUMENT GENERATION METHOD	USERS [INTERNAL/EXTERNAL]	DOCUMENT GENERATION LIMITS
Salesforce Document Generation (without managed package)	Omniscript (Single Point Request), Apex	
Salesforce
Digital Experience
	2,500 per hour per org	10 MB per PDF
Batch Document Generation	Salesforce	2,500 per hour per org	10 MB per PDF
Client-Side Document ‌Generation	Not Supported	Not Applicable	Not Applicable
Standard document generation (PDF up to 10 MB)	
Salesforce
Digital Experience
	2,500 per hour per org	10 MB per PDF
Large file size document generation in PDF, DOCX, or PPTX (10 MB to 200 MB)	Salesforce with a Revenue Cloud Advanced and Revenue Events Starter license	50 per hour per org	10 - 200 MB

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_hourly_and_daily_org_limits_eight.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
