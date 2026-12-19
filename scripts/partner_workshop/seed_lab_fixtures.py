#!/usr/bin/env python3
"""Seed the partner workshop's Lab 5 and Lab 6 fixtures and the exercise-bank orders.

The org build seeds the catalog, but none of the activated orders, assets and draft
invoices that Labs 5 and 6 and the advanced exercise bank start from. Without them an
attendee who could not finish an earlier lab has nothing to work on, and several
stretches say "skip if your facilitator has none". This script creates them on the
Infinitech account through the Transaction Data Harness lifecycle (the same API calls
the harness scenarios make) and, for the ramp, through ``build_quote_to_asset.py``.

Fixtures (``--list`` prints them):

  lab5-license    QB-GEN-AI-LIC Term Annual x10, no discount, activated: the Lab 5A
                  warm-up's license control order.
  lab5-bundle     QB-COMPLETE Term Annual with Additional Messages (QB-MSG-STRT) x8 and
                  the four default components, activated: the Lab 5A / T2 order an
                  attendee falls back on. Also serves the exercise bank's "QB-COMPLETE
                  asset with API Access Requests and a database".
  lab6-renewal    QB-API-PROD Term Annual x1, activated: the Lab 6 asset to amend and renew.
  lab6-cancel     QB-API Term Annual x1 (Flex, the default), activated: the Lab 6.2 asset
                  to cancel.
  lab6-ramp       TEST-SUB 3-year Annual group ramp, quantities 1, 2 and 3, activated:
                  the Lab 6 ramp stretches.
  lab6-evergreen  TEST-SUB Evergreen Monthly x1, activated, with a Draft invoice for
                  its current period: the Lab 6.2 stretch and exercise-bank cancellation.
  bank-mixed      QB-COMPLETE Term Annual with a QB-MSG-STRT Evergreen Monthly child, a
                  QB-TRN-FUND one-time child and the default components, activated: the
                  exercise bank's bundle renewal question.

Every run is safe to repeat. Each fixture names its quote ``WS-FIX-<KEY> Quote`` and,
when discovery found an active, open opportunity stage (``ctx.opportunity_stage``), its
opportunity ``WS-FIX-<KEY> Opportunity``; the ramp's builder names both the same way
(``--record-name``). A fixture whose quote has an activated order is skipped once its order
has an asset for every product the fixture needs. What an interrupted run leaves (a quote
without an activated order, an opportunity without a quote, a named ramp whose order lacks
the three 1, 2, 3 segments) is reported and left for you to finish or delete, never
duplicated. A ramp made before the builder named it counts only with that shape, so an
attendee's own TEST-SUB ramp is left alone; an unordered one with three segments is named as
a possible leftover but does not stop the build. ``lab6-evergreen``'s Draft invoice is
requested only by the run that activates its order: a rerun, and a dry run, look for a Draft
on its schedules and, finding none (or only invoices posted since), report the fixture
unfinished instead of sending a second request. The request goes out once, without transport
retries, since it has no idempotency key. A rerun or dry run also fails a done fixture whose
assets for a product all have a CurrentQuantity of 0 (cancelled or ended since seeding).

When to run: on each attendee org after Lab 4's account-wide Generate Invoices run (it
would otherwise draft these fixtures' billing schedules), or on the Trialforce template
before capture if Lab 4 is not run account-wide. Writes records in the org, so plan
with ``--dry-run`` first. See docs/guides/workshop/lab-fixtures.md.

    python scripts/partner_workshop/seed_lab_fixtures.py --org <sf alias> --dry-run
    python scripts/partner_workshop/seed_lab_fixtures.py --org <sf alias>
    python scripts/partner_workshop/seed_lab_fixtures.py --org <sf alias> --only lab6-ramp

``--org`` is an sf CLI alias or username (not a CCI alias). Without CumulusCI, run it
with a Python that has ``requests`` (the harness imports it). The single-line orders use
the harness path that 03-activated-orders.yaml runs; bundles use ``resolve_bundle_links``;
the ramp uses ``build_quote_to_asset.py --ramp-kind group``. All seven fixtures ran twice
on a fresh Release 264 Enterprise scratch org from the default build: the first run
placed and activated every order (the ramp's three periods at quantities 1, 2 and 3, the
evergreen Draft invoice, and bank-mixed's seven assets), and the rerun found all seven in
place and created nothing [Measured: 2026-12-19, 264, scratch, one org]. A further
rerun with the ramp's asset check reported the ramp in place too; its order's three
asset action source rows are all 'Initial Sale' and point to one asset, which is why
the note counts distinct assets [Measured: 2026-12-19, 264, scratch, one org].
"""

from __future__ import annotations

import argparse
import datetime as dt
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

ACCOUNT = "Infinitech"
RUN_PREFIX = "WS-FIX"
RAMP_SKU = "TEST-SUB"
RAMP_QUANTITIES = (1, 2, 3)
POLL_TIMEOUT = 300


@dataclass(frozen=True)
class LineSpec:
    """One quote line: product by SKU and the selling model it is sold under."""

    sku: str
    selling_model: str
    quantity: int = 1
    billing_frequency: Optional[str] = None
    period_boundary: Optional[str] = None


@dataclass(frozen=True)
class Fixture:
    key: str
    purpose: str
    # Empty for the ramp, which build_quote_to_asset.py places itself.
    lines: tuple[LineSpec, ...] = ()
    # lines[0] is a bundle root and every later line one of its components.
    bundle: bool = False
    draft_invoice: bool = False
    ramp: bool = False
    labs: tuple[str, ...] = field(default_factory=tuple)

    @property
    def skus(self) -> set[str]:
        """The products the fixture's order must leave an asset for (every line, bundle children included)."""
        return {RAMP_SKU} if self.ramp else {line.sku for line in self.lines}

    @property
    def run_id(self) -> str:
        return f"{RUN_PREFIX}-{self.key.upper()}"

    @property
    def quote_name(self) -> str:
        # lifecycle.place_sales_transaction names the quote "<run_id> Quote".
        return f"{self.run_id} Quote"


def _term_annual(sku: str, quantity: int = 1) -> LineSpec:
    # Term Annual lines in the workshop recipe and in a bundle need Annual billing:
    # a Monthly frequency on a Term Annual bundle child has no billing treatment.
    return LineSpec(sku, "Term Annual", quantity, "Annual", "Anniversary")


# QB-COMPLETE's default components (ProductRelatedComponent IsDefaultComponent = true),
# at their default quantities: what the configurator adds before the attendee picks.
BUNDLE_DEFAULTS = (
    _term_annual("QB-API-MGMT", 1),
    _term_annual("QB-API-REQT", 100),
    _term_annual("QB-DB", 1),
    LineSpec("QB-SRV-OG-PSH", "One-Time", 250),
)

FIXTURES: tuple[Fixture, ...] = (
    Fixture(
        "lab5-license", "Lab 5A warm-up license control order",
        lines=(_term_annual("QB-GEN-AI-LIC", 10),), labs=("Lab 5A",),
    ),
    Fixture(
        "lab5-bundle", "QB-COMPLETE order with Additional Messages x8 (Lab 5A, T2)",
        lines=(_term_annual("QB-COMPLETE"), _term_annual("QB-MSG-STRT", 8)) + BUNDLE_DEFAULTS,
        bundle=True, labs=("Lab 5A", "Lab 5 T2", "exercise bank"),
    ),
    Fixture(
        "lab6-renewal", "QB-API-PROD asset to amend and renew (Lab 6.1, 6.3)",
        lines=(_term_annual("QB-API-PROD"),), labs=("Lab 6",),
    ),
    Fixture(
        "lab6-cancel", "QB-API asset to cancel (Lab 6.2)",
        lines=(_term_annual("QB-API"),), labs=("Lab 6.2",),
    ),
    Fixture(
        "lab6-ramp", "TEST-SUB 3-year group ramp asset (Lab 6 ramp stretches)",
        ramp=True, labs=("Lab 6 stretches",),
    ),
    Fixture(
        "lab6-evergreen", "Evergreen asset with a Draft invoice (Lab 6.2 stretch)",
        lines=(LineSpec("TEST-SUB", "Evergreen Monthly", 1, "Monthly", "Anniversary"),),
        draft_invoice=True, labs=("Lab 6.2 stretch", "exercise bank"),
    ),
    Fixture(
        "bank-mixed", "QB-COMPLETE with Evergreen and one-time children (exercise bank)",
        lines=(
            _term_annual("QB-COMPLETE"),
            LineSpec("QB-MSG-STRT", "Evergreen Monthly", 1, "Monthly", "Anniversary"),
            LineSpec("QB-TRN-FUND", "One-Time", 1),
        ) + BUNDLE_DEFAULTS,
        bundle=True, labs=("exercise bank",),
    ),
)

FIXTURES_BY_KEY = {f.key: f for f in FIXTURES}
RAMP_FIXTURE_RUN_ID = FIXTURES_BY_KEY["lab6-ramp"].run_id


def select_fixtures(only: Optional[list[str]]) -> list[Fixture]:
    """The fixtures to run, in the declared order; unknown keys are an error.

    ``None`` (no --only) runs all. An --only that names nothing, such as an unset shell
    variable, is refused rather than read as all, so a targeted run never writes every fixture.
    """
    if only is None:
        return list(FIXTURES)
    keys = [k.strip() for item in only for k in item.split(",") if k.strip()]
    if not keys:
        raise ValueError("--only names no fixture; leave it out to run all of them")
    unknown = [k for k in keys if k not in FIXTURES_BY_KEY]
    if unknown:
        raise ValueError(f"unknown fixture(s): {', '.join(unknown)}; "
                         f"choose from {', '.join(FIXTURES_BY_KEY)}")
    return [f for f in FIXTURES if f.key in keys]


def ramp_start(today: dt.date) -> dt.date:
    """Start date for a Yearly group ramp: today, unless year 1 crosses 29 February.

    A group ramp's segment 1 is exactly 365 days, so its first year must also be 365
    days to the anniversary; build_quote_to_asset.py refuses a start whose year runs
    through 29 February. Then the start moves back to the latest earlier day that works
    (at most a year back, usually 28 February). The asset starts in the past, which
    the lab stretches don't mind.
    """
    def year_is_365_days(start: dt.date) -> bool:
        try:
            anniversary = start.replace(year=start.year + 1)
        except ValueError:  # 29 February
            return False
        return (anniversary - start).days == 365

    start = today
    while not year_is_365_days(start):
        start -= dt.timedelta(days=1)
    return start


def ramp_end(start: dt.date, years: int) -> dt.date:
    """The day before the Nth anniversary (build_quote_to_asset.py's --end rule)."""
    return start.replace(year=start.year + years) - dt.timedelta(days=1)


def ramp_command(python: str, org: str, today: dt.date) -> list[str]:
    """The build_quote_to_asset.py command line for the lab6-ramp fixture."""
    start = ramp_start(today)
    years = len(RAMP_QUANTITIES)
    return [
        python, str(REPO_ROOT / "scripts" / "build_quote_to_asset.py"),
        "--org", org, "--accounts", ACCOUNT, "--sku", RAMP_SKU,
        "--selling-model", "Term Annual",
        "--start", start.isoformat(), "--end", ramp_end(start, years).isoformat(),
        "--ramp-years", str(years),
        "--ramp-quantities", ",".join(str(q) for q in RAMP_QUANTITIES),
        "--ramp-kind", "group",
        # Names the opportunity and quote after the fixture, so a rerun finds an interrupted ramp.
        "--record-name", RAMP_FIXTURE_RUN_ID,
        # A TEST-SUB asset from lab6-evergreen may already exist; require a new one.
        "--allow-existing-asset",
        # A plain subscription has no usage buckets to verify.
        "--skip-usage-verify",
    ]


def _quote(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def fixture_state(client, fixture: Fixture, account_id: str) -> tuple[str, Optional[str]]:
    """('absent' | 'partial' | 'done', record id) for a lines fixture on the account.

    Done: the fixture's quote has an activated order (its id). Partial: the quote has none,
    or an earlier run made the fixture's opportunity and stopped before the quote (the quote
    or opportunity id); a rerun reports it rather than making a second one.
    """
    account = _quote(account_id)
    quotes = client.query(
        f"SELECT Id FROM Quote WHERE Name = {_quote(fixture.quote_name)} AND QuoteAccountId = {account}")
    if not quotes:
        opportunities = client.query(
            f"SELECT Id FROM Opportunity WHERE Name = {_quote(fixture.run_id + ' Opportunity')} "
            f"AND AccountId = {account} LIMIT 1")
        if opportunities:
            return "partial", opportunities[0]["Id"]
        return "absent", None
    ids = ", ".join(_quote(q["Id"]) for q in quotes)
    orders = client.query(
        f"SELECT Id FROM Order WHERE QuoteId IN ({ids}) AND Status = 'Activated' LIMIT 1")
    if orders:
        return "done", orders[0]["Id"]
    return "partial", quotes[0]["Id"]


def _activated_ramp_orders(client, quote_ids: list[str]) -> dict[str, list[int]]:
    """{order id: its TEST-SUB line quantities} for the activated orders from these quotes."""
    ids = ", ".join(_quote(i) for i in quote_ids)
    rows = client.query(
        "SELECT OrderId, Quantity FROM OrderItem WHERE Order.Status = 'Activated' "
        f"AND Order.QuoteId IN ({ids}) AND Product2.StockKeepingUnit = {_quote(RAMP_SKU)}")
    orders: dict[str, list[int]] = {}
    for row in rows:
        orders.setdefault(row["OrderId"], []).append(int(float(row.get("Quantity") or 0)))
    return orders


def _is_fixture_ramp(quantities: list[int]) -> bool:
    """Three segments with quantities 1, 2 and 3: the shape the labs expect."""
    return sorted(quantities) == sorted(RAMP_QUANTITIES)


def ramp_state(client, account_id: str) -> Tuple[str, Optional[str]]:
    """("done", order id), ("partial", record id), ("leftover", quote id) or ("absent", None).

    The builder names the ramp's quote and opportunity ``WS-FIX-LAB6-RAMP Quote`` and
    ``... Opportunity``, so they are found by name on the account. Done needs an activated
    order from that quote whose TEST-SUB lines are three segments with quantities 1, 2 and 3.
    The named quote without such an order, or the opportunity without a quote, is what an
    interrupted run leaves: partial, reported and never built again.

    A ramp made before the builder named it is recognised by its shape instead: a ramp
    schedule quote on the account with an activated order of 1, 2 and 3 is done, and one with
    those lines but no activated order is partial. Any other TEST-SUB ramp, such as an
    attendee's own from Lab 3, is not the fixture and is left alone, except that one with three
    segments and no activated order returns ("leftover", quote id): an interrupted run of the
    unnamed builder leaves that too, before it sets the quantities. The caller names it and
    builds the fixture anyway, since an attendee's unordered ramp looks the same.
    """
    account = _quote(account_id)
    named = [q["Id"] for q in client.query(
        f"SELECT Id FROM Quote WHERE Name = {_quote(RAMP_FIXTURE_RUN_ID + ' Quote')} "
        f"AND QuoteAccountId = {account}")]
    if named:
        orders = _activated_ramp_orders(client, named)
        for order_id, quantities in orders.items():
            if _is_fixture_ramp(quantities):
                return "done", order_id
        return "partial", next(iter(orders), named[0])
    opportunities = client.query(
        f"SELECT Id FROM Opportunity WHERE Name = {_quote(RAMP_FIXTURE_RUN_ID + ' Opportunity')} "
        f"AND AccountId = {account} LIMIT 1")
    if opportunities:
        return "partial", opportunities[0]["Id"]

    groups = client.query(
        "SELECT QuoteId FROM QuoteLineGroup WHERE Type = 'RampScheduleGroup' "
        f"AND Quote.QuoteAccountId = {account}")
    quote_ids = sorted({g["QuoteId"] for g in groups if g.get("QuoteId")})
    if not quote_ids:
        return "absent", None
    for order_id, quantities in _activated_ramp_orders(client, quote_ids).items():
        if _is_fixture_ramp(quantities):
            return "done", order_id
    ids = ", ".join(_quote(i) for i in quote_ids)
    lines: dict[str, list[int]] = {}
    for row in client.query(
            f"SELECT QuoteId, Quantity FROM QuoteLineItem WHERE QuoteId IN ({ids}) "
            f"AND Product2.StockKeepingUnit = {_quote(RAMP_SKU)}"):
        lines.setdefault(row["QuoteId"], []).append(int(float(row.get("Quantity") or 0)))
    for quote_id in sorted(lines):
        if _is_fixture_ramp(lines[quote_id]):
            return "partial", quote_id
    # The builder sets the quantities last, so one stopped before then leaves three segments
    # at other quantities. An attendee's unordered ramp can look the same, so it is only named.
    three = sorted(q for q, quantities in lines.items() if len(quantities) == len(RAMP_QUANTITIES))
    if three:
        ordered = {o.get("QuoteId") for o in client.query(
            "SELECT QuoteId FROM Order WHERE Status = 'Activated' "
            f"AND QuoteId IN ({', '.join(_quote(q) for q in three)})")}
        unordered = [q for q in three if q not in ordered]
        if unordered:
            return "leftover", unordered[0]
    return "absent", None


def leftover_note(quote_id: str) -> str:
    return (f"ramp quote {quote_id} on the account has three TEST-SUB segments and no activated "
            "order: a possible leftover of an earlier interrupted run, or an attendee's own. It is "
            "not the fixture; delete it if it is a leftover.")


def build_lines(client, fixture: Fixture, currency: Optional[str]):
    """Resolve the fixture's lines to harness LineItems (one PBE each)."""
    from scripts.txn_data_harness import discovery
    from scripts.txn_data_harness.models import LineItem

    lines = []
    for spec in fixture.lines:
        product = discovery.resolve_product(
            client, spec.sku, selling_model=spec.selling_model, currency=currency)
        term = product.default_term if product.needs_end_date else None
        lines.append(LineItem(
            product=product, quantity=spec.quantity, discount_percent=None,
            period_boundary=spec.period_boundary, billing_frequency=spec.billing_frequency,
            term=term,
        ))
    return lines


# The statuses the harness accepts as a drafted invoice (lifecycle._INVOICE_DRAFT_OK).
DRAFT_STATUSES = ("Draft", "Split Draft")


def ensure_draft_invoice(client, fixture: Fixture, order_id: str,
                         submit: bool = True) -> Tuple[bool, str]:
    """Draft-invoice the order's billing schedules; on a rerun only look for the Draft.

    Returns (True, "draft invoice N") when the order's schedules have a Draft invoice, else
    (False, why the fixture is unfinished). ``submit`` is for the run that activated the
    order. A rerun or dry run (``submit=False``) never sends a draft request: the generate
    call has no idempotency key, and an earlier run may or may not have sent one, which may
    not show yet as an invoice line; nothing on the billing schedules tells. An invoice that
    is no longer a Draft (posted since seeding, say) is not the fixture: the lab needs a
    Draft, which a rerun never makes.
    """
    from scripts.txn_data_harness import lifecycle

    expected = lifecycle.count_order_items(client, order_id)
    schedule_ids = lifecycle.poll_billing_schedules(
        client, order_id, expected_count=expected, timeout=POLL_TIMEOUT)
    if not submit:
        ids = ", ".join(_quote(i) for i in schedule_ids)
        invoices = {}
        for row in client.query("SELECT InvoiceId, Invoice.InvoiceNumber, Invoice.Status FROM InvoiceLine "
                                f"WHERE BillingScheduleId IN ({ids}) AND InvoiceId != null"):
            invoice = row.get("Invoice") or {}
            invoices[row["InvoiceId"]] = (invoice.get("InvoiceNumber") or row["InvoiceId"], invoice.get("Status"))
        if not invoices:
            return False, no_invoice_message(order_id)
        drafts = sorted(number for number, status in invoices.values() if status in DRAFT_STATUSES)
        if drafts:
            return True, f"draft invoice {drafts[0]}"
        found = ", ".join(f"{number} ({status or 'no status'})" for number, status in sorted(invoices.values()))
        return False, (f"order {order_id}'s billing schedules are invoiced only by {found}, not a Draft. "
                       "The lab needs a Draft: make one for the fixture by hand, then rerun. A rerun "
                       "never sends a draft request.")
    # Sent once: with no idempotency key, a transport resend after a committed 5xx would
    # draft a second invoice, and this script has no stage retry to recheck first.
    invoice_id, number = lifecycle.generate_invoice(
        client, schedule_ids, fixture.run_id, timeout=POLL_TIMEOUT, retry=False)
    # The order is new, so this is the invoice just drafted: tagging it overwrites nothing.
    lifecycle.tag_invoice(client, invoice_id, fixture.run_id)
    return True, f"draft invoice {number or invoice_id}"


def no_invoice_message(order_id: str) -> str:
    """Why a rerun leaves a done order with no invoice unfinished, and what to do."""
    return (f"order {order_id} is in place, but no invoice has its billing schedules. An earlier "
            "run may or may not have sent a draft request, and one it sent may not show yet; this "
            "run can't tell, so it sends none. Check again in a few minutes; if there is still "
            "none, draft it from the order (Generate Invoices on the account would draft the "
            "other fixtures too), then rerun.")


def require_assets(order_label: str, result, client=None, skus=(), current: bool = False) -> int:
    """The asset count of a converged poll; raise when the order's assets are incomplete.

    poll_assets soft-fails on timeout (it returns a status rather than raising), but the
    Lab 5 and 6 exercises amend, renew and cancel these assets, so a fixture without them
    is not done. With ``current`` (a rerun's check of a done fixture), a product whose assets
    all have a CurrentQuantity of 0 fails too: the platform sets 0 when no asset state period
    is current, so the asset was cancelled or has ended since seeding. A blank value passes.
    """
    if result.status != "converged" or not result.asset_ids:
        raise RuntimeError(
            f"order {order_label} has incomplete assets ({result.status}, "
            f"{len(result.asset_ids)} found); the labs need them. Check the order's "
            "assets in the org, then rerun.")
    asset_ids = sorted(set(result.asset_ids))
    if skus:
        # A poll converges once the same ids recur, which an order whose component assets
        # land late can do with the bundle root alone: check every product the fixture needs.
        ids = ", ".join(_quote(i) for i in asset_ids)
        rows = client.query(f"SELECT Product2.StockKeepingUnit, CurrentQuantity FROM Asset WHERE Id IN ({ids})")
        quantities: dict = {}
        for r in rows:
            quantities.setdefault((r.get("Product2") or {}).get("StockKeepingUnit"), []).append(r.get("CurrentQuantity"))
        missing = sorted(set(skus) - set(quantities))
        if missing:
            raise RuntimeError(
                f"order {order_label} has no asset yet for {', '.join(missing)}; the labs need "
                "them. Check the order's assets in the org, then rerun.")
        ended = sorted(sku for sku in skus if current
                       and all(q is not None and float(q) == 0 for q in quantities[sku]))
        if ended:
            raise RuntimeError(
                f"order {order_label}'s asset for {', '.join(ended)} has no current quantity "
                "(cancelled or ended since seeding); the labs need it in place. Rebuild the "
                "fixture by hand, or delete its quote and order and rerun.")
    # One id per asset action source row: a ramp order's segment rows share one asset.
    return len(asset_ids)


def check_done_assets(client, order_id: str, fixture: Fixture) -> int:
    """A rerun's asset check of a done fixture's order: raises as require_assets does."""
    from scripts.txn_data_harness import lifecycle

    return require_assets(order_id, lifecycle.poll_assets(client, order_id, timeout=POLL_TIMEOUT),
                          client, fixture.skus, current=True)


def run_lines_fixture(client, ctx, account, fixture: Fixture) -> str:
    state, record_id = fixture_state(client, fixture, account.id)
    if state == "partial":
        return (f"SKIPPED: an earlier run left {record_id} for {fixture.quote_name} with no "
                "activated order. Finish it in the UI, or delete it and the fixture's quote or "
                "opportunity, then rerun.")

    # Imported after the read-only checks: lifecycle pulls in requests, and the partial
    # path stays stdlib-only for tests/test_workshop_lab_fixtures.py.
    from scripts.txn_data_harness import lifecycle

    if state == "done":
        # An activated order is not enough on a rerun: check its assets too.
        count = check_done_assets(client, record_id, fixture)
        note = f"already in place (order {record_id}, {count} asset(s))"
        if fixture.draft_invoice:
            ok, invoice = ensure_draft_invoice(client, fixture, record_id, submit=False)
            if not ok:
                return "SKIPPED: " + invoice
            note += "; " + invoice
        return note

    lines = build_lines(client, fixture, account.currency_iso_code)
    links = lifecycle.resolve_bundle_links(client, lines) if fixture.bundle else None
    opportunity_id = None
    if ctx.opportunity_stage:
        opportunity_id = lifecycle.create_opportunity(
            client, account, ctx.opportunity_stage, fixture.run_id)
    quote_id = lifecycle.place_sales_transaction(
        client, account, lines, ctx.pricebook_id, fixture.run_id,
        opportunity_id=opportunity_id, bundle_links=links)
    order_id, order_number = lifecycle.create_order_from_quote(client, quote_id)
    lifecycle.set_shipping_address(client, order_id, account)
    expected = lifecycle.count_order_items(client, order_id)
    lifecycle.activate_order(client, order_id)
    lifecycle.poll_billing_schedules(client, order_id, expected_count=expected, timeout=POLL_TIMEOUT)
    count = require_assets(order_number, lifecycle.poll_assets(client, order_id, timeout=POLL_TIMEOUT),
                           client, fixture.skus)
    note = f"order {order_number} activated, {count} asset(s)"
    if fixture.draft_invoice:
        note += "; " + ensure_draft_invoice(client, fixture, order_id)[1]
    return note


def run_ramp_fixture(client, account, org: str) -> str:
    state, record_id = ramp_state(client, account.id)
    if state == "done":
        # As for the other fixtures, an activated order is not enough on a rerun: check its assets.
        count = check_done_assets(client, record_id, FIXTURES_BY_KEY["lab6-ramp"])
        return f"already in place (order {record_id}, {count} asset(s))"
    if state == "partial":
        return (f"SKIPPED: ramp {record_id} has no activated order with three segments at "
                "quantities 1, 2 and 3. Finish it in the UI or delete it, then rerun.")
    cmd = ramp_command(sys.executable, org, dt.date.today())
    returncode = subprocess.run(cmd, cwd=REPO_ROOT).returncode
    if returncode:
        raise RuntimeError(f"build_quote_to_asset.py exited {returncode}; see its output above")
    note = "ramp quote ordered and activated"
    if state == "leftover":
        note += "; note: " + leftover_note(record_id)
    return note


def describe(fixture: Fixture) -> str:
    if fixture.ramp:
        start = ramp_start(dt.date.today())
        return (f"{RAMP_SKU} Term Annual group ramp from {start}, "
                f"{len(RAMP_QUANTITIES)} years, quantities {list(RAMP_QUANTITIES)}")
    parts = [f"{l.sku} {l.selling_model} x{l.quantity}" for l in fixture.lines]
    shape = ("bundle " + parts[0] + " with " + ", ".join(parts[1:])) if fixture.bundle \
        else ", ".join(parts)
    stop = "Draft invoice" if fixture.draft_invoice else "activated"
    return f"{shape} -> {stop}"


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--org", help="sf CLI alias or username of the target org")
    ap.add_argument("--only", action="append", metavar="KEY[,KEY]",
                    help="run only these fixtures (repeatable or comma-separated)")
    ap.add_argument("--dry-run", action="store_true",
                    help="resolve products and report each fixture's state; write nothing")
    ap.add_argument("--list", action="store_true", help="print the fixtures and exit")
    args = ap.parse_args(argv)

    try:
        fixtures = select_fixtures(args.only)
    except ValueError as exc:
        ap.error(str(exc))
    if args.list:
        for f in fixtures:
            print(f"{f.key:15} {f.purpose}\n{'':15} {describe(f)}")
        return 0
    if not args.org:
        ap.error("--org is required (an sf CLI alias or username)")

    from scripts.txn_data_harness import discovery
    from scripts.txn_data_harness.auth import SfRestClient

    client = SfRestClient.from_alias(args.org)
    ctx = discovery.discover(client, account_name=ACCOUNT)
    account = discovery.resolve_account(client, ACCOUNT)
    if not account.is_billing_ready:
        print(f"{ACCOUNT} has no BillingAccount; the fixtures need a billing-ready account.")
        return 2

    failures = 0
    unfinished = 0
    for fixture in fixtures:
        print(f"\n== {fixture.key}: {fixture.purpose}\n   {describe(fixture)}")
        try:
            if args.dry_run:
                if fixture.ramp:
                    state, record_id = ramp_state(client, account.id)
                    if state == "done":  # the write rerun's asset check, read-only
                        check_done_assets(client, record_id, FIXTURES_BY_KEY["lab6-ramp"])
                    if state in ("absent", "leftover"):  # proves the builder's PBE resolves, as for the others
                        discovery.resolve_product(client, RAMP_SKU, selling_model="Term Annual",
                                                  currency=account.currency_iso_code)
                    plan = {"done": f"skip, order {record_id}",
                            "partial": f"report the unfinished ramp {record_id}",
                            "leftover": "run",
                            "absent": "run"}[state]
                    if state == "leftover":
                        print("   note: " + leftover_note(record_id))
                    print(f"   would {plan}: "
                          + " ".join(ramp_command("python", args.org, dt.date.today())[1:]))
                else:
                    state, record_id = fixture_state(client, fixture, account.id)
                    build_lines(client, fixture, account.currency_iso_code)  # proves the PBEs resolve
                    detail = "; would create it" if state == "absent" else ""
                    if state == "done":  # the write rerun's asset check, read-only
                        check_done_assets(client, record_id, fixture)
                    if state == "done" and fixture.draft_invoice:
                        # The same read-only lookup the write run makes, which reports a miss SKIPPED.
                        ok, invoice = ensure_draft_invoice(client, fixture, record_id, submit=False)
                        if ok:
                            detail = "; " + invoice
                        else:
                            state, detail = "partial", "; unfinished: " + invoice
                    print(f"   state: {state}" + (f" ({record_id})" if record_id else "") + detail)
                # The write run refuses an unfinished fixture, so the plan must not read ok.
                if state == "partial":
                    unfinished += 1
                continue
            if fixture.ramp:
                note = run_ramp_fixture(client, account, args.org)
            else:
                note = run_lines_fixture(client, ctx, account, fixture)
            print("   " + note)
            if note.startswith("SKIPPED"):
                unfinished += 1
        except Exception as exc:  # noqa: BLE001 - report and carry on with the next fixture
            failures += 1
            print(f"   FAILED: {exc}")
    return summarize(len(fixtures), failures, unfinished, args.dry_run)


def summarize(total: int, failures: int, unfinished: int, dry_run: bool = False) -> int:
    """Print the closing line and return the exit status: 1 unless every fixture is in place.

    An unfinished fixture (a quote an interrupted run left without an activated order) is
    not in place, so it fails the run like an error does; the CCI task then fails too.
    """
    ok = total - failures - unfinished
    parts = [f"{ok} of {total} fixture(s) ok"]
    if unfinished:
        parts.append(f"{unfinished} unfinished (SKIPPED)")
    if failures:
        parts.append(f"{failures} failed")
    print("\n" + ", ".join(parts) + (" (dry run, nothing written)" if dry_run else ""))
    return 1 if failures or unfinished else 0


if __name__ == "__main__":
    sys.exit(main())
