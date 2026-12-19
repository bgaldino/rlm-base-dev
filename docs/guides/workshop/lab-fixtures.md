# Workshop lab fixtures: what the setup creates and when to run it

The org build seeds the QuantumBit catalog, but not the approver group members, orders,
assets and invoices that Labs 3 to 6 and the [advanced exercise bank](advanced-exercise-bank.md)
start from. This page is for facilitators: it lists what the opt-in workshop setup creates,
when to run each part, and what still has to be prepared by hand.

Nothing here runs in `prepare_rlm_org`. Every part is opt-in and safe to rerun.

## The three parts

| Part | Run it | Creates |
|---|---|---|
| `cci flow run prepare_partner_workshop --org <alias>` | Once on the Trialforce template before capture (or on any built QB org) | The running user as a member of the `Manager`, `Director` and `VP` approver groups (Lab 3.2), when `qb`, `quantumbit` and `approvals` are all on, since the Lab 3 approval workflow deploys only with `quantumbit` and `approvals`; the throwaway product *Workshop Practice Item* (`WS-T1-PRACTICE`) with a USD 100.00 one-time price book entry (Lab 5 T1); then a default pricing decision table refresh, so the entry prices, and a search index rebuild, so the product shows in Product Discovery. The rebuild finishes in the background: check it before capture as [below](#checking-the-index-rebuild) |
| `cci task run seed_workshop_lab_fixtures --org <alias>` | On each attendee org after Lab 4's **Generate Invoices** run, which would otherwise draft these fixtures' schedules | The Lab 5 and 6 and exercise-bank fixtures on Infinitech (table below) |
| `cci task run stale_workshop_practice_entry --org <alias>` | On each attendee org after Lab 4, shortly before Lab 5 | Moves the practice entry between 100 and 101 without a refresh, so `Price_Book_Entry_Decision_Table_v2` reads Stale for T1. Block 0 and a spun org's post-spin refresh both clear it, so run it last, and exactly once after the last refresh: a second run moves the entry back to the price the table was refreshed with, so the table still reads Stale but T1 has no mismatch to find (a third run makes the change again). Any full decision table refresh also undoes it, so refresh first and run this once after. The readiness check [below](#checking-the-index-rebuild) then fails on that table, as intended |

### Checking the index rebuild

Run the check after the flow, whose own refresh builds the default-pricing tables, and before
`stale_workshop_practice_entry`; on the template that means before capture:

```bash
cci task run wait_for_org_readiness --org <alias> -o refresh_flow prepare_partner_workshop
```

With `refresh_flow` it waits on the decision tables this flow refreshes (the default-pricing
ones) and on an index build that finished after this flow's rebuild request
[Repo: `tasks/rlm_wait_for_org_readiness.py`, `refresh_flow`; offline test in
`tests/test_wait_for_org_readiness.py`]. Without it, the task waits on every table
`refresh_all_decision_tables` refreshes, and on an org spun from the template whose tables have
not been rebuilt there (before its post-spin refresh or Block 0) it fails on those tables after
about five minutes, although its `Search index:` log lines show the rebuild completing
[Measured: 2026-12-19, 264, non-scratch org spun from the workshop template]. On a spun org,
run it only after that refresh; it has not been run there with `refresh_flow`.

Once the practice entry is staled, this check cannot pass, and that is the lab state T1 needs:
`Price_Book_Entry_Decision_Table_v2` is one of the flow's tables and stays Stale with no refresh
running, so after about five minutes the task exits 1 with `No refresh running (stale:
Price_Book_Entry_Decision_Table_v2)`, while its `Search index:` lines read the build completed
[Measured: 2026-12-19, 264, scratch, one org]. No `wait_for_org_readiness` option leaves the
tables out. To check the index alone from then on, run
`cci task run check_search_index_readiness --org <alias> -o strict true`, which reads no
decision tables. It reads Ready once any build has completed since the org was created, so it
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
([matrix-modeling.md](../../../.cursor/skills/advanced-approvals/matrix-modeling.md) §4),
which this task does not give.

## The fixtures

`seed_workshop_lab_fixtures` runs
[`scripts/partner_workshop/seed_lab_fixtures.py`](../../../scripts/partner_workshop/seed_lab_fixtures.py).
Plan first with `-o dry_run true`: it exits 1 when a fixture is unfinished, as the write run
would: it makes a rerun's read-only checks of a fixture already in place, its assets and
`lab6-evergreen`'s Draft invoice. Pick fixtures with `-o only lab6-ramp,lab6-evergreen`; an `only` that names no fixture
(an unset shell variable, say) is refused rather than read as all.
From a checkout without CumulusCI, run the script with an `sf` alias:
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
same way, and always creates the opportunity. A ramp made before the builder named them has the platform's default names
(`New Quote For Infinitech`, `New Opportunity for Infinitech`); it counts as the fixture only
when its activated order's TEST-SUB lines are three segments with quantities 1, 2 and 3, so an
attendee's own TEST-SUB ramp from Lab 3 is left alone. An unnamed ramp quote with three
TEST-SUB segments at other quantities and no activated order is what that older builder leaves
when stopped before it sets the quantities, but an attendee's unordered ramp looks the same:
the run names it as a possible leftover, builds the fixture anyway and doesn't count it as
unfinished. Delete it if it is a leftover. Two renewal opportunities named
`Infinitech - Renewal - <date>` also appeared after seeding, on both orgs measured below; what
created them was not measured.

A fixture whose quote already has an activated order is skipped once its assets check out. An
interrupted run's leftovers are reported (`SKIPPED`) and left for you to finish or delete, never
placed twice: a quote without an activated order, an opportunity without a quote, or a named
ramp whose order lacks the three segments. A `SKIPPED` fixture is not in place, so the run exits
1 and the CCI task fails until you finish or delete it. An order is `FAILED`, on the first run and
on reruns, when its poll times out or it has no asset for one of the fixture's products (every
line, bundle children included), because the labs amend, renew and cancel those assets. On a
rerun it is also `FAILED` when every asset for one of those products has a `CurrentQuantity` of 0,
which the platform sets when no asset state period is current: the asset was cancelled or has
ended since seeding [Dev guide: Asset, `CurrentQuantity`].

`lab6-evergreen`'s Draft invoice is requested only by the run that activates its order. A rerun
looks for a Draft invoice on the order's billing schedules and sends no request: the request has no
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
The review-round checks (the ramp's naming, segment and leftover checks, the per-product asset
check, the invoice lookup and the encoded approver list) are tested offline, and a rerun on the
scratch org below, with every fixture in place, passed through them. The invoice status and
current-quantity checks are tested offline only.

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
  run reported all seven in place and created nothing. A further rerun with the ramp's
  asset check on reruns reported the ramp in place too, with record counts unchanged; its
  order's three asset action source rows are all `Initial Sale` and point to one asset.
- `stale_workshop_practice_entry`: the entry moved 100 to 101, then back to 100, and the table
  read Stale after both runs.
- `assign_approver_group_members` with an unknown username failed with no member added.
- The script without CumulusCI, `--dry-run`: it stops without `requests`, and with it reports
  all seven fixtures in place.

On a Release 264 non-scratch org spun from the workshop template, before its post-spin refresh
[Measured: 2026-12-19, 264, non-scratch org spun from the workshop template], each step was
read back:

- `prepare_partner_workshop`, run twice: the same members, product and entry as above, and
  nothing added on the second run. Every decision table read Stale beforehand (never built in
  that org); the flow refreshed only the ten default-pricing tables, which then read Fresh.
- `seed_workshop_lab_fixtures`, run twice: all seven fixtures placed and activated, then all
  seven in place with record counts unchanged. Every order line's product, selling model,
  quantity and price matched the scratch run, although most decision tables were still Stale.
- Order activation led the org's own automation to refresh fifteen more asset, rating and
  fulfilment tables; the fixture scripts call no refresh.
- `stale_workshop_practice_entry`, run once: the entry moved 100 to 101 and the table read
  Stale. The org still needs its full decision table refresh, which would undo that, so on
  such an org refresh first and run the stale task once after.

Still open:

- The practice item has not been checked in the UI, neither on a quote nor in Product
  Discovery. Check both on the template org before capture.
- **Generate Invoices** after seeding has not been run. Every fixture's billing schedules were
  ready for invoicing on the day they were seeded, and only the evergreen fixture had an
  invoice, so an account-wide run would draft the rest: seed after Lab 4's run, as the table
  above says.
