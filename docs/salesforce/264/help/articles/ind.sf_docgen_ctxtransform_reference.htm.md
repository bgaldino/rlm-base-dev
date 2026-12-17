---
article_id: ind.sf_docgen_ctxtransform_reference.htm
title: JSON Output Types and Formula Functions for DocGen Transformation
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_ctxtransform_reference.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_ctxtransform_overview.htm
fetched_at: 2026-12-17
---

# JSON Output Types and Formula Functions for DocGen Transformation

DocGen uses these JSON output types and formula capabilities for transformation.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions
JSON Output Types
OUTPUT TYPE	DESCRIPTION	WHEN TO USE
Simple	Flat structure	For direct mapping when data doesn’t require restructuring
Group	Categorized records	In grouped sections when records require grouping by a field or condition
Hierarchy	Parent-child structure	For nested data
Composite	Combined outputs	For multilevel relationships
Supported Transformation Capabilities
CATEGORY	ACTION	SUPPORTED FUNCTIONS
Arithmetic	Run basic and complex math operations.	+, -, *, /, ABS, ROUND
Logical	Evaluate multiple conditions simultaneously.	AND, OR
Comparison	Validate numerical or data thresholds.	>, <, <=, >=, ==
Conditional	Implement branching logic and fallbacks.	IF, CASE, ISBLANK, BLANKVALUE
String	Merge text for professional output.	CONCAT, SUBSTR, UPPER, TRIM
Date and Time	Format and calculate temporal data.	FORMATDATETIME, DATEDIFF, ADDDAYS
Relative	Create sequences and cumulative partitions.	ROWNUMBER, RANK, SUM, LAG

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_ctxtransform_reference.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
