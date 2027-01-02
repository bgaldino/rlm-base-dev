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
(``--record-name``). The name is a fixture's only identity, so a ramp a pre-release build
of this script made, under the builder's default names, is not recognised. One read-only
check (``fixture_state``) decides every run: done is the named quote's activated order
(the ramp's with three segments at quantities 1, 2 and 3), an asset on that order for
every product and, for ``lab6-evergreen``, a Draft invoice on its billing schedules.
Anything less is unfinished: reported and left for you to finish or delete, never
duplicated. The write run builds only an absent fixture, and counts the build only once the
same check reads done; the dry run reports what a write run would. ``lab6-evergreen``'s Draft
invoice is requested once, without transport retries (the request has no idempotency key),
and only by the run that activates its order: a rerun finding no Draft reports the fixture
unfinished and sends nothing.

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
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
HARNESS = REPO_ROOT / "skills" / "txn-data-harness" / "scripts"
sys.path += [str(HARNESS), str(HARNESS / "_shared")]  # the package txn_data_harness and its helpers

ACCOUNT = "Infinitech"
RUN_PREFIX = "WS-FIX"
TARGET_ORG = "<sf_alias_or_username>"  # stands for the org in a printed command
RAMP_SKU = "TEST-SUB"
RAMP_QUANTITIES = (1, 2, 3)
POLL_TIMEOUT = 300
ASSET_RETRY_SECONDS = 5  # between asset reads while the check after a build waits for every product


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
        python, str(REPO_ROOT / "skills" / "usage-consumption" / "scripts" / "build_quote_to_asset.py"),
        "--target-org", org, "--accounts", ACCOUNT, "--sku", RAMP_SKU,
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


class State(NamedTuple):
    """A fixture's state: "absent", "unfinished" or "done", with its record and a note."""
    kind: str
    record_id: Optional[str] = None
    note: str = ""


def fixture_state(client, fixture: Fixture, account_id: str, wait: bool = False) -> State:
    """The one read-only verdict on a fixture, for the write run, the check after a build and the dry run.

    A fixture is found by name only: its quote ``WS-FIX-<KEY> Quote`` (the ramp's builder names
    it the same way) or, failing that, its opportunity. Done: the named quote has an activated
    order (for the ramp, one whose TEST-SUB lines are three segments at quantities 1, 2 and 3),
    that order has an asset for every product the fixture needs, and for the evergreen
    fixture its billing schedules have a Draft invoice. Unfinished: anything less, which an
    interrupted run, or a change since seeding, leaves; it is reported, never built again.
    Absent: neither record exists. An order whose assets are missing raises. A cloned quote
    keeps its name, so the oldest named quote and activated order win, and more than one is
    counted in the note rather than blocking. ``wait`` (the check after a build only) keeps
    reading the order's assets within POLL_TIMEOUT until every product has one.
    """
    account = _quote(account_id)
    quotes = [q["Id"] for q in client.query(
        f"SELECT Id FROM Quote WHERE Name = {_quote(fixture.quote_name)} AND QuoteAccountId = {account} "
        "ORDER BY CreatedDate, Id")]
    if not quotes:
        opportunities = client.query(
            f"SELECT Id FROM Opportunity WHERE Name = {_quote(fixture.run_id + ' Opportunity')} "
            f"AND AccountId = {account} ORDER BY CreatedDate, Id LIMIT 1")
        if opportunities:
            opportunity = opportunities[0]["Id"]
            return State("unfinished", opportunity, f"an earlier run left opportunity {opportunity} for "
                         f"{fixture.key} with no quote. Delete it, then rerun.")
        return State("absent")
    # A cloned quote keeps its name: the oldest is the fixture, and the others are only counted.
    quote_id = _quote(quotes[0])
    extra = [f"{len(quotes)} quotes named {fixture.quote_name}"] if len(quotes) > 1 else []

    def counted(text: str) -> str:
        return text + (f" (note: {', '.join(extra)} on the account, the oldest used)" if extra else "")

    if fixture.ramp:
        rows = client.query(
            "SELECT OrderId, Quantity, ServiceDate FROM OrderItem WHERE Order.Status = 'Activated' "
            f"AND Order.QuoteId = {quote_id} AND Product2.StockKeepingUnit = {_quote(RAMP_SKU)} "
            "ORDER BY Order.CreatedDate, OrderId, ServiceDate")
        segments: dict[str, list] = {}
        for row in rows:
            segments.setdefault(row["OrderId"], []).append(
                (row.get("ServiceDate") or "", float(row.get("Quantity") or 0)))
        # Three distinct start dates, and exact quantities in their order: 1.5, 2, 3, or 3, 2, 1,
        # or segments sharing or lacking a date, is not the fixture.
        matching = [o for o, segs in segments.items()
                    if all(d for d, _ in segs) and len({d for d, _ in segs}) == len(segs)
                    and [q for _, q in sorted(segs)] == [float(q) for q in RAMP_QUANTITIES]]
        if not matching:
            record = next(iter(segments), quotes[0])
            return State("unfinished", record, counted(
                f"ramp {record} has no activated order with three segments at quantities 1, 2 and 3 "
                "in start-date order. Finish it in the UI or delete it, then rerun."))
        orders = matching
    else:
        orders = [o["Id"] for o in client.query(
            f"SELECT Id FROM Order WHERE QuoteId = {quote_id} AND Status = 'Activated' ORDER BY CreatedDate, Id")]
        if not orders:
            # A clone shares the fixture's opportunity, and deleting an opportunity deletes its quotes.
            remedy = (f"delete only quote {quotes[0]}: its clones share the fixture's opportunity, and "
                      "deleting an opportunity deletes its quotes" if len(quotes) > 1
                      else "delete it and the fixture's opportunity")
            return State("unfinished", quotes[0], counted(
                f"an earlier run left quote {quotes[0]} for {fixture.quote_name} with no activated order. "
                f"Finish it in the UI, or {remedy}, then rerun."))
    order_id = orders[0]
    if len(orders) > 1:
        extra.append(f"{len(orders)} activated orders")
    try:
        count = order_assets(client, order_id, fixture.skus, wait)
    except RuntimeError as exc:
        raise RuntimeError(counted(str(exc))) from exc
    note = counted(f"order {order_id}, {count} asset(s)")
    if fixture.draft_invoice:
        ok, invoice = find_draft_invoice(client, order_id)
        if not ok:
            return State("unfinished", order_id, counted(invoice))
        note += "; " + invoice
    return State("done", order_id, note)


def build_lines(client, fixture: Fixture, currency: Optional[str]):
    """Resolve the fixture's lines to harness LineItems (one PBE each)."""
    from txn_data_harness import discovery
    from txn_data_harness.models import LineItem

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


# Invoice.Status values the harness accepts as drafted (lifecycle._INVOICE_DRAFT_OK); both are
# Invoice.Status picklist values in scripts/erd/schema_diff/264-schema.json.
DRAFT_STATUSES = ("Draft", "Split Draft")


def find_draft_invoice(client, order_id: str) -> Tuple[bool, str]:
    """(True, "draft invoice N") if the order's billing schedules have a Draft invoice, else
    (False, why the fixture is unfinished). Read-only: it never sends a draft request, since the
    request has no idempotency key and an earlier run may or may not have sent one."""
    from txn_data_harness import lifecycle

    schedule_ids = lifecycle.poll_billing_schedules(
        client, order_id, expected_count=lifecycle.count_order_items(client, order_id), timeout=POLL_TIMEOUT)
    ids = ", ".join(_quote(i) for i in schedule_ids)
    invoices = {}
    for row in client.query("SELECT InvoiceId, Invoice.InvoiceNumber, Invoice.Status FROM InvoiceLine "
                            f"WHERE BillingScheduleId IN ({ids}) AND InvoiceId != null"):
        invoice = row.get("Invoice") or {}
        invoices[row["InvoiceId"]] = (invoice.get("InvoiceNumber") or "", invoice.get("Status") or "no status")
    # A Draft can have no number yet; the id is no help to a reader, so say so instead.
    named = sorted(f"{number or 'with no number yet'} ({status})" for number, status in invoices.values())
    drafts = sorted(f"{number or 'with no number yet'} ({status})"
                    for number, status in invoices.values() if status in DRAFT_STATUSES)
    if drafts:
        return True, f"draft invoice {drafts[0]}"
    if invoices:
        found = ", ".join("invoice " + n for n in named)
        return False, (f"order {order_id}'s billing schedules are invoiced only by {found}, not a Draft. "
                       "The lab needs a Draft: make one for the fixture by hand, then rerun. A rerun "
                       "never sends a draft request.")
    return False, (f"order {order_id} is in place, but no invoice has its billing schedules. An earlier "
                   "run may or may not have sent a draft request, and one it sent may not show yet; this "
                   "run can't tell, so it sends none. Check again in a few minutes; if there is still "
                   "none, draft it from the order (Generate Invoices on the account would draft the "
                   "other fixtures too), then rerun.")


def draft_invoice(client, fixture: Fixture, order_id: str) -> None:
    """Draft-invoice a newly activated order's billing schedules, once."""
    from txn_data_harness import lifecycle

    schedule_ids = lifecycle.poll_billing_schedules(
        client, order_id, expected_count=lifecycle.count_order_items(client, order_id), timeout=POLL_TIMEOUT)
    # Sent once: with no idempotency key, a transport resend after a committed 5xx would
    # draft a second invoice, and this script has no stage retry to recheck first.
    invoice_id, _ = lifecycle.generate_invoice(
        client, schedule_ids, fixture.run_id, timeout=POLL_TIMEOUT, retry=False)
    # The order is new, so this is the invoice just drafted: tagging it overwrites nothing.
    lifecycle.tag_invoice(client, invoice_id, fixture.run_id)


def order_assets(client, order_id: str, skus, wait: bool = False) -> int:
    """The order's asset count; raise as require_assets does when a product has none.

    A state read (``wait`` false) reads once poll_assets settles, so a rerun or dry run does not
    wait for a missing product beyond that settle time. After a build (``wait`` true) a missing
    product is read again within the same POLL_TIMEOUT deadline: poll_assets converges once the
    same ids recur, which a bundle can do on its root before its components land. A read the
    deadline cuts short still names the products the last settled read lacked.
    """
    # Imported here: lifecycle pulls in requests, and the read-only paths before an order is
    # found stay stdlib-only for tests/test_workshop_lab_fixtures.py.
    from txn_data_harness import lifecycle

    deadline = time.monotonic() + POLL_TIMEOUT
    missing = None  # the last settled read's missing-product error
    while True:
        result = lifecycle.poll_assets(client, order_id, timeout=max(1, round(deadline - time.monotonic())))
        try:
            return require_assets(order_id, result, client, skus)
        except RuntimeError as exc:
            missing = exc if isinstance(exc, MissingAssets) else missing
            if not wait or time.monotonic() + ASSET_RETRY_SECONDS >= deadline:
                raise missing or exc
            time.sleep(ASSET_RETRY_SECONDS)


class MissingAssets(RuntimeError):
    """An order's settled assets lack a product the fixture needs."""


def require_assets(order_label: str, result, client=None, skus=()) -> int:
    """The asset count of a converged poll; raise when the order's assets are incomplete.

    poll_assets soft-fails on timeout (it returns a status rather than raising), but the
    Lab 5 and 6 exercises amend, renew and cancel these assets, so a fixture without them
    is not done. With ``skus``, every product needs an asset among the order's. Whether an
    asset was later cancelled is not checked.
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
        found = {(r.get("Product2") or {}).get("StockKeepingUnit")
                 for r in client.query(f"SELECT Product2.StockKeepingUnit FROM Asset WHERE Id IN ({ids})")}
        missing = sorted(set(skus) - found)
        if missing:
            raise MissingAssets(
                f"order {order_label} has no asset yet for {', '.join(missing)}; the labs need "
                "them. Check the order's assets in the org, then rerun.")
    # One id per asset action source row: a ramp order's segment rows share one asset.
    return len(asset_ids)


def precheck(client, fixture: Fixture, account):
    """The read-only lookups a build needs first, raising where the build would stop: each line's
    price book entry and, for a bundle, every child's component relationship. Returns the lines
    and bundle links (None for the ramp, whose builder places its own line)."""
    from txn_data_harness import discovery, lifecycle

    if fixture.ramp:
        discovery.resolve_product(client, RAMP_SKU, selling_model="Term Annual",
                                  currency=account.currency_iso_code)
        return None, None
    lines = build_lines(client, fixture, account.currency_iso_code)
    return lines, (lifecycle.resolve_bundle_links(client, lines) if fixture.bundle else None)


def build_fixture(client, ctx, account, fixture: Fixture, org: str) -> None:
    """Create an absent fixture: the ramp through build_quote_to_asset.py, the rest through the harness."""
    lines, links = precheck(client, fixture, account)
    if fixture.ramp:
        sys.stdout.flush()  # so this script's lines come before the builder's in a captured log
        returncode = subprocess.run(ramp_command(sys.executable, org, dt.date.today()), cwd=REPO_ROOT).returncode
        if returncode:
            raise RuntimeError(f"build_quote_to_asset.py exited {returncode}; see its output above")
        return
    from txn_data_harness import lifecycle

    opportunity_id = None
    if ctx.opportunity_stage:
        opportunity_id = lifecycle.create_opportunity(
            client, account, ctx.opportunity_stage, fixture.run_id)
    quote_id = lifecycle.place_sales_transaction(
        client, account, lines, ctx.pricebook_id, fixture.run_id,
        opportunity_id=opportunity_id, bundle_links=links)
    order_id, _ = lifecycle.create_order_from_quote(client, quote_id)
    lifecycle.set_shipping_address(client, order_id, account)
    lifecycle.activate_order(client, order_id)
    if fixture.draft_invoice:
        draft_invoice(client, fixture, order_id)


def run_fixture(client, ctx, account, fixture: Fixture, org: str) -> str:
    """Report a fixture in place or unfinished, or build it and confirm with the same check."""
    state = fixture_state(client, fixture, account.id)
    if state.kind == "done":
        return f"already in place ({state.note})"
    if state.kind == "unfinished":
        return "SKIPPED: " + state.note
    build_fixture(client, ctx, account, fixture, org)
    # The builder's own polls match by account and product, so a concurrent activation could
    # satisfy them: success is the rerun's check on the named quote's own order.
    state = fixture_state(client, fixture, account.id, wait=True)
    if state.kind != "done":
        raise RuntimeError("built, but the fixture is not in place: "
                           + (state.note or f"no {fixture.quote_name} on the account"))
    return f"built ({state.note})"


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

    from txn_data_harness import discovery
    from txn_data_harness.auth import SfRestClient

    client = SfRestClient.from_alias(args.org)
    ctx = discovery.discover(client, account_name=ACCOUNT)
    account = discovery.resolve_account(client, ACCOUNT)
    if not account.is_billing_ready:
        print(f"{ACCOUNT} has no BillingAccount; the fixtures need a billing-ready account.")
        return 2

    failures = 0
    unfinished = 0
    would_build = 0
    for fixture in fixtures:
        print(f"\n== {fixture.key}: {fixture.purpose}\n   {describe(fixture)}")
        try:
            if not args.dry_run:
                note = run_fixture(client, ctx, account, fixture, args.org)
                print("   " + note)
                unfinished += note.startswith("SKIPPED")
                continue
            state = fixture_state(client, fixture, account.id)
            print(f"   state: {state.kind}" + (f" ({state.note})" if state.note else ""))
            if state.kind == "unfinished":  # the write run reports it SKIPPED, so the plan must not read ok
                unfinished += 1
            elif state.kind == "absent":
                # The build's own read-only precheck: a lookup it would stop on fails the plan too,
                # and the fixture counts as buildable only once that passes (one bucket each).
                precheck(client, fixture, account)
                would_build += 1
                # A suggestion to paste elsewhere: it names no org. The build above gets the real value.
                print("   would run: " + " ".join(ramp_command("python", TARGET_ORG, dt.date.today())[1:])
                      if fixture.ramp else "   would create it")
        except Exception as exc:  # noqa: BLE001 - report and carry on with the next fixture
            failures += 1
            print(f"   FAILED: {exc}")
    return summarize(len(fixtures), failures, unfinished, args.dry_run, would_build)


def summarize(total: int, failures: int, unfinished: int, dry_run: bool = False,
              would_build: int = 0) -> int:
    """Print the closing line and return the exit status: 1 unless every fixture is in place.

    An unfinished fixture (a quote an interrupted run left without an activated order) is
    not in place, so it fails the run like an error does; the CCI task then fails too. A dry
    run counts an absent fixture as one it would build, which does not fail it.
    """
    ok = total - failures - unfinished - would_build
    if dry_run:
        parts = [f"{ok} of {total} fixture(s) in place, {would_build} would be built"]
    else:
        parts = [f"{ok} of {total} fixture(s) ok"]
    if unfinished:
        parts.append(f"{unfinished} unfinished (SKIPPED)")
    if failures:
        parts.append(f"{failures} failed")
    print("\n" + ", ".join(parts) + (" (dry run, nothing written)" if dry_run else ""))
    return 1 if failures or unfinished else 0


if __name__ == "__main__":
    sys.exit(main())
