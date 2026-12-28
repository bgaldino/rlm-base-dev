# Environment check: org, skills and a first prompt (30 min)

[Workshop index](README.md) · [Prep page](../partner-workshop-prep.md) · [Example prompts](../example-prompts.md)

**Goal:** by the end of this block you are logged in to your own training org, have
refreshed its pricing lookups and catalog index, can find and copy a skill, and have run
the lab loop once: pick the task, ask with a skill, verify in the org.

**Needs:** a browser, your training org and the skill files, pasted into a chat assistant
or installed in a coding agent without a clone (`knowledge`). The connected-agent check
under **Find the skills and check your setup** is optional and needs the Salesforce CLI
signed in to your training org, Python and the repository's files from a plugin install
or a clone (`workstation`). Nothing here needs a build tool.

| Min | Block |
|---|---|
| 0–5 | Log in to your org |
| 5–10 | Refresh decision tables and build the catalog index (they finish in the background) |
| 10–14 | Find the skills and check your setup |
| 14–22 | 0.1 Your first prompt |
| 22–30 | 0.2 Verify in the org, including the refresh; pair up if stuck |

## Log in to your org

![App Launcher](img/block0-app-launcher.png)
*App Launcher: open the Revenue Cloud app (and, later, Products, Accounts and the other
apps the labs name).*

Your facilitator gives you a username and password or a claim code. Each attendee has
their own org; nobody else works in it. The org lasts 14 days from the day it was
created.

1. Log in. You are asked to change your password on first login. Keep the new one.
2. Bookmark the org's URL.

If the login fails, raise your hand now. Do not wait until Lab 1.

## Refresh decision tables and build the catalog index

Do this first, before any lab. Your org was copied from a template, and a copy keeps the
template's last decision-table refresh and catalog search index, not its own. Until you
refresh, prices can be wrong without any error, and Browse Catalogs may not find
products ([decision-tables](../../../skills/decision-tables/SKILL.md);
[org operations](../org-operations.md), "Use an org spun from a Trialforce template").

1. Open the **Home** tab. In the utilities accordion, find **Decision Tables** (it opens
   expanded; expand it if not).
2. Clear any filters and leave **Incremental refresh** off. Select **Refresh all shown**.
   The refreshes are queued and finish in the background over the next few minutes.
3. Expand **Catalog Index** and select **Build Catalog Index**. Allow up to 20 minutes
   (three builds took 1, 5 and 18 minutes
   [Measured: 2026-12-27, 264, Enterprise scratch]).
4. Carry on with the next section while both run. You check them in 0.2.

![Revenue Cloud Home, Decision Tables](img/block0-home-decision-tables.png)
*The Revenue Cloud app's Home tab: the Decision Tables section. The Catalog Index section
sits in the same accordion list; if it does not open on the first click, click its header
again.*

Use your assigned workshop login. If the Decision Tables section restricts refresh to
admins and your login cannot refresh, ask the facilitator. Run each action once; do
not keep pressing it.

## Find the skills and check your setup

1. Open the [skill catalog](../../../skills/README.md) on GitHub. It answers "I
   need to…" with a skill.
2. Open [`revenue-cloud-data-model/SKILL.md`](../../../skills/revenue-cloud-data-model/SKILL.md)
   and select **Raw**. That plain text is what you paste into a chat assistant.
3. **Agent users:** install the skills with a route that needs no clone
   ([discovery guide](../agent-skill-discovery.md)). Ask your agent "Which skills do you
   see?" and check that it lists them.
4. **Agent users, check your setup:** ask your agent to use the
   [`setup-tiers`](../../../skills/setup-tiers/SKILL.md) skill, or do its [hand check](../../../skills/setup-tiers/SKILL.md#hand-checks-when-python-is-not-available) yourself. It reports
   what your setup can run and installs nothing. This replaces looking for each tool by
   hand.

**Choose your path before the first prompt.** A browser plus skill text is enough
(`knowledge`). For a connected agent, the `setup-tiers` answer should show the Salesforce
CLI with an org listed, Python and the repository's files (`workstation`). It does not
show which org: confirm yourself that the `sf` alias and org ID are those of your
assigned training org, without displaying or copying credentials. Check
that the agent can find [txn-data-harness](../../../skills/txn-data-harness/SKILL.md)
and can read its help. Do not write with the harness in Block 0; you review and
approve a specific plan in [Lab 3](lab-3-quote-to-order.md#32-advanced-approvals-discount-plus-payment-terms-18-min).
If that setup is not ready, take the browser/UI path and keep the same checks.

## 0.1 Your first prompt

```text
Use the revenue-cloud-data-model skill. Which objects hold a quote line, an order line,
an asset and a billing schedule, and how are they related? Read only: do not change an org
or any file. Cite the skill sections you used, mark anything you inferred, and tell me
which linked file you would need to be sure.
```

- **Chat users paste:** `revenue-cloud-data-model/SKILL.md`, then the linked file it asks
  for.
- **Read the answer for the four parts:** did it name the objects, cite sections, mark
  what it inferred, and name a file? If it skipped one, ask for it.

## 0.2 Verify in the org

1. App Launcher → **Products** → search *QuantumBit Complete Solution*. Open it and look
   at its structure.
2. Open the [SOQL editor](query-pack.md#run-a-query) and run:

   ```sql
   SELECT StockKeepingUnit, Name, Type FROM Product2
   WHERE StockKeepingUnit IN ('QB-COMPLETE', 'QB-API', 'QB-API-MGMT')
   ```

3. **Check the refresh.** Home → **Decision Tables**: select the reload icon. Check the
   **Price Book Entries V2** row and the other pricing tables you need for the lab.
   If a required table reads **Stale** after ten minutes, refresh that table once and
   tell your facilitator. **Not comparable** means freshness could not be established;
   report it if it affects the lab rather than refreshing in a loop. Then run:

   ```sql
   SELECT DeveloperName, Status, LastSyncDate, LastIncrementalSyncDate FROM DecisionTable
   WHERE DeveloperName = 'Price_Book_Entry_Decision_Table_v2'
   ```

   `Status` reads Active for every table, fresh or not: it cannot show Stale. Use the
   Decision Tables page for freshness, and the query only to read the sync dates.

4. **Check the catalog index.** This check creates an Opportunity and a Quote on
   Infinitech. App Launcher → **Accounts** → **Infinitech** (most labs
   start here) → New Opportunity → New Quote → Browse Catalogs. The first time on a new
   quote, **Choose Price Book** opens: keep *Standard Price Book* and save. Search for
   *QuantumBit Complete Solution*. If nothing is found and the index build started less
   than 20 minutes ago, wait; otherwise tell your facilitator. Record the quote ID. Keep this quote; you can use it in Lab 2.

- **Success:** three product rows, QB-COMPLETE is a bundle, **Price Book Entries V2**
  reads Fresh, Browse Catalogs finds the bundle, and you have recorded the quote ID.
  Note any exception on another table and ask the facilitator whether it affects your
  lab. Verify using your assigned workshop login. Check the names of QB-API and
  QB-API-MGMT; you will need them in Lab 2.
- **Stuck?** Pair with a neighbour. Labs work as well in pairs as alone.

## Rules for the whole workshop

- Ask for **read-only** answers first. Say explicitly when an assistant may change your
  org.
- Treat anything marked `[inferred]` as a hypothesis. The org is the evidence.
- Work only in your training org. Never paste customer data or credentials into an
  assistant.
