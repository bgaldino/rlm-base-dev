# Workshop lab fixtures: what the setup creates and when to run it

The org build seeds the QuantumBit catalog, but not the approver group members, orders,
assets and invoices that Labs 3 to 6 and the [advanced exercise bank](advanced-exercise-bank.md)
start from. This page is for facilitators: it lists what the opt-in workshop setup creates,
when to run each part, and what still has to be prepared by hand.

**Needs:** every `cci flow run` and `cci task run` step on this page needs a clone with
the build toolchain (`build`), run from a regular clone, not a git worktree
([build-harness](../../../skills/build-harness/SKILL.md)). Fixture seeding alone also has a route without CumulusCI, under
[The fixtures](#the-fixtures): it needs the Salesforce CLI signed in to the org, Python
with `requests` and the repository's files (`workstation`), and has been run that way as
a dry run from a clone only. The `sf api request` check by hand needs only the Salesforce CLI
and a signed-in org. This page gives no route without CumulusCI for the flow, the stale
task, the approver task or the `wait_for_org_readiness`, `wait_for_search_index` and
`check_search_index_readiness` tasks.

Nothing here runs in `prepare_rlm_org`. Every part is opt-in and safe to rerun, with one
exception: a second `stale_workshop_practice_entry` run with no refresh in between moves the
practice entry back to its refreshed price, so the table still reads Stale but T1 has no
mismatch to find.

## The three parts

As written, all three need a clone with the build toolchain (`build`).

| Part | Run it | Creates |
|---|---|---|
| `cci flow run prepare_partner_workshop --org <alias>` | Once on the Trialforce template before capture (or on any built QB org) | The running user as a member of the `Manager`, `Director` and `VP` approver groups (Lab 3.2), when `qb` and `approvals` are both on, since the Lab 3 approval workflow deploys only with `approvals`; the throwaway product *Workshop Practice Item* (`WS-T1-PRACTICE`) with a USD 100.00 one-time price book entry (Lab 5 T1); then a default pricing decision table refresh, so the entry prices, and a search index rebuild, so the product shows in Product Discovery. The rebuild finishes in the background: check it before capture as [below](#checking-the-index-rebuild) |
| `cci task run seed_workshop_lab_fixtures --org <alias>` | On each attendee org after Lab 4's **Generate Invoices** run, which would otherwise draft these fixtures' schedules | The Lab 5 and 6 and exercise-bank fixtures on Infinitech (table below) |
| `cci task run stale_workshop_practice_entry --org <alias>` | On each attendee org after Lab 4, shortly before Lab 5 | Moves the practice entry between 100 and 101 without a refresh, so `Price_Book_Entry_Decision_Table_v2` reads Stale for T1. Block 0 and a spun org's post-spin refresh both clear it, so run it last, and exactly once after the last refresh: a second run moves the entry back to the price the table was refreshed with, so the table still reads Stale but T1 has no mismatch to find (a third run makes the change again). Any full decision table refresh also undoes it, so refresh first and run this once after. The readiness check [below](#checking-the-index-rebuild) then fails on that table, as intended |

### Checking the index rebuild

Run the check after the flow, whose own refresh builds the default-pricing tables, and before
`stale_workshop_practice_entry`; on the template that means before capture:

```bash
cci task run wait_for_org_readiness --org <alias> -o refresh_flow prepare_partner_workshop
```

It reads the tables through `RLM_DecisionTableManagerController`, which `deploy_post_build_support`
deploys on every build
[Repo: `cumulusci.yml`, `tasks/rlm_wait_for_org_readiness.py`]. On an org without it, check the index with
`check_search_index_readiness` or the snapshots read below, and the default-pricing tables'
last refresh in Setup.

With `refresh_flow` it waits on the decision tables this flow refreshes (the default-pricing
ones) and on an index build that finished after this flow's rebuild request
[Repo: `tasks/rlm_wait_for_org_readiness.py`, `refresh_flow`; offline test in
`tests/cci_tasks/test_wait_for_org_readiness.py`]. Without it, the task waits on every table
`refresh_all_decision_tables` refreshes, and on an org spun from the template whose tables have
not been rebuilt there (before its post-spin refresh or Block 0) it fails on those tables after
about five minutes, although its `Search index:` log lines show the rebuild completing
[Measured: 2026-12-19, 264, non-scratch org spun from the workshop template]. On a spun org,
run it only after that refresh; it has not been run there with `refresh_flow`.

Once the practice entry is staled, this check cannot pass, and that is the lab state T1 needs:
`Price_Book_Entry_Decision_Table_v2` is one of the flow's tables and stays Stale with no refresh
running, so after about five minutes the task exits 1 with `No refresh running (stale:
Price_Book_Entry_Decision_Table_v2)`, while its `Search index:` lines read the build completed
[Measured: 2026-12-19, 264, scratch, one org]. To wait for the index
alone from then on, run `cci task run wait_for_search_index --org <alias>`, which reads no
decision tables. If `rebuild_search_index` was run with this alias, it counts only a build
finished after that request; otherwise any build finished since the org was created.
`cci task run check_search_index_readiness --org <alias> -o strict true` reads it without
waiting. It reads Ready once any build has completed since the org was created, so it
can't tell whether a later rebuild has finished; before staling, while the flow's rebuild may
still be running, it reads Ready too soon after an earlier build [Measured: 2026-12-19, 264,
scratch, one org]. On a spun org it reads either Not built in this org (the template's build
copied) or No index (none copied) until an index build runs there [inferred; Repo:
`tasks/rlm_rebuild_search_index.py`, not measured on a spun org].

To check by hand, take the time the flow's rebuild step logs (`Saved the request time (<UTC
time>)`) and read the index snapshots until the `ACTIVE` snapshot has a build with
`indexBuildStatus` `COMPLETED` and a `completionTime` after it:

```bash
sf api request rest "/services/data/v68.0/connect/pcm/index/snapshots" --target-org <sf alias>
```

On the template-spun org a FULL build completed two minutes after the request.

To add more approvers, name them: `cci task run assign_approver_group_members --org <alias>
-o param1 "user1@example.com,user2@example.com"`. The task passes the list base64-encoded, so
any character in a username reaches the script intact. A member who is not an admin also needs
the reviewer grants in the advanced-approvals skill
([matrix-modeling.md](../../../skills/advanced-approvals/references/matrix-modeling.md) §4),
which this task does not give.

## The fixtures

`seed_workshop_lab_fixtures` runs
[`scripts/partner_workshop/seed_lab_fixtures.py`](../../../scripts/partner_workshop/seed_lab_fixtures.py).
Plan first with `-o dry_run true`: it makes the write run's read-only checks, so it exits 1
when a fixture is unfinished or failed, as the write run would. Pick fixtures with `-o only lab6-ramp,lab6-evergreen`; an `only` that names no fixture
(an unset shell variable, say) is refused rather than read as all.
From a clone without CumulusCI (the Salesforce CLI signed in to the org, Python and the
repository's files, `workstation`), run the script with an `sf` alias:
`python scripts/partner_workshop/seed_lab_fixtures.py --org <sf alias> --dry-run`.
It needs `requests`, as `pyproject.toml` notes for the transaction data harness it drives;
a Python without it stops with `ModuleNotFoundError: No module named 'requests'`. Use the
repo's gate interpreter (`.venv/bin/python`, set up in
[Developer environment setup](../dev-environment-setup.md)), or a virtual environment with
`python -m pip install requests`.

| Key | What it is | Used by |
|---|---|---|
| `lab5-license` | QB-GEN-AI-LIC, Term Annual, quantity 10, no discount, activated | Lab 5A warm-up, if the attendee's Lab 3 order is missing |
| `lab5-bundle` | QB-COMPLETE, Term Annual, with Additional Messages (QB-MSG-STRT) ×8 and the four default components (QB-API-MGMT, QB-API-REQT ×100, QB-DB, QB-SRV-OG-PSH ×250), activated | Lab 5A and T2 fallback order; the exercise bank's QB-COMPLETE asset with API Access Requests and a database |
| `lab6-renewal` | QB-API-PROD, Term Annual, quantity 1, activated | Lab 6.1 and 6.3 |
| `lab6-cancel` | QB-API, Term Annual, quantity 1, Flex (the default), activated | Lab 6.2 |
| `lab6-ramp` | TEST-SUB 3-year group ramp, quantities 1, 2 and 3, activated | Lab 6 ramp stretches |
| `lab6-evergreen` | TEST-SUB, Evergreen Monthly, quantity 1, activated, with a Draft invoice for its current period | Lab 6.2 stretch; the exercise bank's evergreen cancellation |
| `bank-mixed` | QB-COMPLETE, Term Annual, with a QB-MSG-STRT Evergreen Monthly child, a QB-TRN-FUND one-time child and the default components, activated | The exercise bank's bundle renewal question |

Each fixture creates a quote named `WS-FIX-<KEY> Quote` and, when the org has an active, open
opportunity stage for the script to use (`ctx.opportunity_stage`, found by the harness's
discovery), an opportunity named `WS-FIX-<KEY> Opportunity`. The ramp's builder
(`build_quote_to_asset.py --record-name WS-FIX-LAB6-RAMP`) names its quote and opportunity the
same way, and always creates the opportunity. The name is a fixture's only identity: a ramp
a pre-release build of this script made, under the builder's default names, is not recognised,
and a rerun builds the named one. Two renewal opportunities named
`Infinitech - Renewal - <date>` also appeared after seeding, on both orgs measured on
2026-12-19. The build's own flow `RLM_CreateUpdateRenewalOpportunities` makes them after an order
is activated [Repo: `force-app/main/default/flows`].

One read-only check decides every run. A fixture is in place when its named quote has an
activated order (the ramp's with three segments on distinct start dates, at exactly 1, 2 and 3 in that order), that order has an
asset for every product the fixture needs (every line, bundle children included), and,
for `lab6-evergreen`, its billing schedules have a Draft invoice. Anything less is unfinished
and reported (`SKIPPED`), never placed twice: a quote without an activated order, an
opportunity without a quote, a named ramp whose order lacks the three segments, or an
evergreen order without a Draft. An order whose asset poll times out, or that has no asset for a
product, is `FAILED`, because the labs amend, renew and cancel those assets. A
`SKIPPED` or `FAILED` fixture is not in place, so the run exits 1 and the CCI task fails until
you finish or delete it. A fixture is built only when neither its quote nor its opportunity
exists, and the build counts only once the same check reads in place; after a build only, that
check keeps reading the order's assets, within the same 300-second deadline, until every product
has one, because a bundle's components can land after its root. The dry run makes the same
check, and for an absent fixture the same read-only lookups the build makes first (each line's
product and, for a bundle, each child's component relationship), so it reports what a write run
would and counts each fixture once: in place, would be built, unfinished or failed. A cloned
quote keeps its name, so the oldest named quote is the fixture, its own orders are the only ones
read, and the report names the count of named quotes or activated orders when there is more
than one.

`lab6-evergreen`'s Draft invoice is requested only by the run that activates its order, once,
without transport retries. A rerun looks for a Draft invoice (`Draft` or `Split Draft`) on the order's billing schedules and sends no request: the request has no
idempotency key. An earlier run may or may not have sent one, and one it sent may not show
yet. With no invoice found the rerun reports the fixture `SKIPPED`; check again a few minutes
later, and if there is still none, draft it from the order (an account-wide **Generate
Invoices** would draft the other fixtures too). If the schedules' only invoices are no longer
Drafts (posted since seeding, say), the rerun names them with their status and reports the
fixture `SKIPPED`: the lab needs a Draft, so make one by hand. A rerun never changes an
invoice's description.
Record the order, order item and asset IDs the labs ask for from these orders.

## What the setup can't create

| Lab need | Why it stays manual |
|---|---|
| Lab 3 approved quote or order fallback | It needs an approval decision on a work item, which this setup leaves to a person. Build it in the UI |
| Lab 4.2 and 4.3 posted invoice and rated usage | Attendees never post invoices or rate usage; show these from the facilitator org |
| Lab 5 connected-agent demo | A facilitator demo, not org data |
| Lab 6.4 +1 amendment order and its draft | Made in class in 6.1; make the 6.4 fallback in class, only when an attendee reaches it |
| Exercise bank static kit and fully locked bundle | Catalog design: the seed has neither, and adding one changes the catalog every lab uses |
| Exercise bank rated-usage questions | Need rated usage, which the attendee orgs don't have |

## What has been checked

The fixture definitions are tested offline (`tests/test_workshop_lab_fixtures.py`): every
line's product and selling model has a USD Standard Price Book entry in the seed, every bundle
child is a QB-COMPLETE component, the defaults match the seed, reruns don't place twice, and the
ramp dates pass `build_quote_to_asset.py`'s own argument rules on every day of 2027 and 2028.
On the scratch org below, a rerun at commit 402ec5b3a, with every fixture in place, ran the
rerun paths [Measured: 2026-12-19, 264, scratch, one org]: the dry run and the write rerun (all
seven in place, no invoice request, record counts unchanged), the approver task with no
username and with one, the refusal of an empty selection, the readiness check after staling (it
fails on the stale table, as described above, while the index reads built), and
`check_search_index_readiness -o strict true` after staling (Ready). All seven read in place
then because that commit still recognised the default-named ramp by its shape.

At commit e59d3e384, on the same org, the single state check was run live [Measured:
2026-12-19, 264, scratch, one org]. The dry run reported six fixtures in place and the ramp
absent, with the builder command it would run, and exited 0 with no record changed. The write
run built the named ramp, the first build with this code, and reported it only after its own
state check; it exited 0 and sent no invoice request. The read-back matched: the named quote and
opportunity exactly once and linked, the order Activated, its segments at 1, 2 and 3, and one
asset linked to all three of its items. The record changes were exactly one ramp fixture (one
quote, one opportunity, one order with three items, one asset and three billing schedules) and
no invoice change. A second dry run and write run reported all seven in place with nothing
further changed, and a dry run of `lab6-evergreen` alone found its Draft invoice without
sending a request. The old default-named ramp stayed beside the new one. The later commits
differ only by the removed quantity rule, the oldest-first ordering with its count in the report
and the output fixes; the 2026-12-27 run below used the current code.

On a fresh Release 264 Enterprise scratch org from the default build, with the current code
[Measured: 2026-12-27, 264, Enterprise scratch]: the readiness check passed after
`prepare_partner_workshop` and before staling; the dry run passed its component checks; and the
first `seed_workshop_lab_fixtures` run built all seven fixtures in about three and a half minutes.
Labs 1 to 6 were then walked in the UI as an administrator, stretches on the ramp and evergreen
fixtures included, and the lab pages carry what differed.

Not yet run live: the report of an invoice that is no longer a Draft, the unfinished paths, a
second approver username, and orders read for the oldest of several named quotes.

On a fresh Release 264 Enterprise scratch org from the default build
[Measured: 2026-12-19, 264, scratch, one org]:

- `prepare_partner_workshop`, run twice: the first run put the running user in all three
  approver groups and created the practice item with its entry at 100.00, and a quote line on
  the item priced at 100.00; the second run added and created nothing.
  `Price_Book_Entry_Decision_Table_v2` read Fresh afterwards (41 of 42 tables Fresh, 1 not
  comparable).
- `seed_workshop_lab_fixtures`, run twice: the first run placed and activated all seven
  orders, with the ramp's three periods at quantities 1, 2 and 3, the evergreen fixture's Draft
  invoice and `bank-mixed`'s seven assets (the Evergreen child with no end date); the second
  run reported all seven in place and created nothing. The ramp's order's three asset action
  source rows are all `Initial Sale` and point to one asset. That ramp was made under the
  builder's default names (see the rerun note above).
- `stale_workshop_practice_entry`: the entry moved 100 to 101, then back to 100, and the table
  read Stale after both runs.
- `assign_approver_group_members` with an unknown username failed with no member added.
- The script without CumulusCI, `--dry-run`, at commit 7536aec36: it stops without `requests`,
  and with it reports all seven fixtures in place.

On a Release 264 non-scratch org spun from the workshop template, before its post-spin refresh
[Measured: 2026-12-19, 264, non-scratch org spun from the workshop template], each step was
read back:

- `prepare_partner_workshop`, run twice: the same members, product and entry as above, and
  nothing added on the second run. Every decision table read Stale beforehand (never built in
  that org); the flow refreshed only the ten default-pricing tables, which then read Fresh.
- `seed_workshop_lab_fixtures`, run twice: all seven fixtures placed and activated, then all
  seven in place with record counts unchanged. Every order line's product, selling model,
  quantity and price matched the scratch run, although most decision tables were still Stale. Its
  ramp too was made under the builder's default names, so a rerun with the current code builds
  the named ramp beside it.
- Order activation led the org's own automation to refresh fifteen more asset, rating and
  fulfilment tables; the fixture scripts call no refresh.
- `stale_workshop_practice_entry`, run once: the entry moved 100 to 101 and the table read
  Stale. The org still needs its full decision table refresh, which would undo that, so on
  such an org refresh first and run the stale task once after.

Still open:

- The check does not detect a fixture whose assets were cancelled after seeding: it needs only
  an asset on the order for each product.
- The fixtures are seeded for a workshop run within the seeded billing period. The check finds
  `lab6-evergreen`'s Draft but not its dates, so on an org reused in a later period check the
  Draft's dates by hand, or reseed.

Settled on 2026-12-27 [Measured: 2026-12-27, 264, Enterprise scratch]:

- The practice item shows in Browse Catalogs, in the **QuantumBit Services** catalog only (the
  browser opens on *QuantumBit Software*), and a new quote line on it priced at 100.00.
- An account-wide **Generate Invoices** after seeding drafts the fixtures' ready schedules (26 lines
  on one draft on that org, Lab 6's own changes included) and leaves out schedules that are already on a draft. So seed after Lab 4's run, as
  the table above says.
