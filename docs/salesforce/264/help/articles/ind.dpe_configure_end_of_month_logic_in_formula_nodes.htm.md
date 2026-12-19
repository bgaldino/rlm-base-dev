---
article_id: ind.dpe_configure_end_of_month_logic_in_formula_nodes.htm
title: Configure End of Month Logic in Formula Nodes
source_url: https://help.salesforce.com/s/articleView?id=ind.dpe_configure_end_of_month_logic_in_formula_nodes.htm&type=5&release=264
release: 264
release_name: Winter '27
area: dpe
parent_article: ind.dpe_formula.htm
fetched_at: 2026-12-17
---

# Configure End of Month Logic in Formula Nodes

When adding or subtracting months in DPE formula nodes, standard date calculations may not accurately land on the last day of the target month. This occurs because month lengths vary, and leap years affect February. For example, subtracting one month from April 30th (the end of the month) typically results in March 30th, which is not the last day of March. However, your business rule might require the date to be March 31st (or February 29th/28th if applicable).

Use the following examples in your formula node configuration to ensure your end-of-month calculations land on the last day of the month.

Example for 12-Month Subtraction

If your date field is February 28th 2025 (end of month) and upon subtracting 12 months, the date should land on February 29th 2024 (end of month), input the following formula into your Formula node:

IF(
        (SUBSTR(TEXT({Datefield}),6,2) != SUBSTR(TEXT(ADDDAYS({Datefield},1)),6,2)), 
        ADDDAYS(
        DATEVALUE(
        CONCAT(
        SUBSTR(TEXT(ADDMONTHS(ADDMONTHS({Datefield},-12),1)),0,8), "01"
        ), "yyyy-MM-dd"
        ), -1
        ),
        ADDMONTHS({Datefield}, -12)
        )
Example for 12-Month Addition

If your date field is February 28th 2023 (end of month) and upon adding 12 months, the date should land on February 29th 2024 (end of month), input the following formula into your Formula node:

IF(
        (SUBSTR(TEXT({Datefield}),6,2) != SUBSTR(TEXT(ADDDAYS({Datefield},1)),6,2)), 
        ADDDAYS(
        DATEVALUE(
        CONCAT(
        SUBSTR(TEXT(ADDMONTHS(ADDMONTHS({Datefield},12),1)),0,8), "01"
        ), "yyyy-MM-dd"
        ), -1
        ),
        ADDMONTHS({Datefield}, 12)
        )

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.dpe_configure_end_of_month_logic_in_formula_nodes.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
