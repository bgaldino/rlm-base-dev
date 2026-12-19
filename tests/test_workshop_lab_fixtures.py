#!/usr/bin/env python3
"""Offline tests for the partner workshop lab fixtures (scripts/partner_workshop/seed_lab_fixtures.py).

No org: a fake client answers the state queries, and the seed CSVs stand in for the catalog.

  1. Every fixture line names a product and selling model the QB seed prices in USD on the
     Standard Price Book, every bundle child is a component of its root, and Term Annual
     lines carry the Annual billing the build needs.
  2. Reruns are safe: a fixture whose quote has an activated order is "done", a quote with
     no activated order (the ramp's too) is "partial" and is reported, never placed again,
     and fails the run; so do assets that never arrive, the ramp's on a rerun included.
  3. The ramp's dates pass build_quote_to_asset.py's own argument rules on any day,
     29 February years included.
  4. The CCI wrapper builds the command the task runs.

Run:  python tests/test_workshop_lab_fixtures.py   (no org, stdlib + PyYAML-free)
"""
import csv
import datetime as dt
import importlib.util
import os
import sys
from contextlib import contextmanager

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.abspath(os.path.join(_HERE, ".."))
sys.path.insert(0, _ROOT)


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(_ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # dataclasses look their module up while the class is built
    spec.loader.exec_module(mod)
    return mod


fx = _load("seed_lab_fixtures", "scripts/partner_workshop/seed_lab_fixtures.py")
bq = _load("build_quote_to_asset", "scripts/build_quote_to_asset.py")
task = _load("rlm_workshop_fixtures", "tasks/rlm_workshop_fixtures.py")

from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("workshop lab fixtures")
check = harness.check
equal = harness.equal

QB = os.path.join(_ROOT, "datasets", "sfdmu", "qb", "en-US")


def _rows(rel):
    with open(os.path.join(QB, rel), newline="") as fh:
        return list(csv.DictReader(fh))


class FakeClient:
    """Answers SOQL by the first matching substring; records every query."""

    def __init__(self, answers):
        self.answers = answers
        self.queries = []

    def query(self, soql):
        self.queries.append(soql)
        for needle, rows in self.answers:
            if needle in soql:
                return rows
        return []


def test_fixture_keys_and_names():
    keys = [f.key for f in fx.FIXTURES]
    equal("fixture keys are unique", len(keys), len(set(keys)))
    equal("quote name carries the run id", fx.FIXTURES_BY_KEY["lab5-bundle"].quote_name,
          "WS-FIX-LAB5-BUNDLE Quote")
    check("every fixture but the ramp has lines", all(bool(f.lines) != f.ramp for f in fx.FIXTURES))
    check("only lab6-evergreen drafts an invoice",
          [f.key for f in fx.FIXTURES if f.draft_invoice] == ["lab6-evergreen"])


def test_lines_match_the_seed():
    priced = {(r["Product2.StockKeepingUnit"], r["ProductSellingModel.$$Name$SellingModelType"].split(";")[0])
              for r in _rows("qb-pricing/PricebookEntry.csv")
              if r["CurrencyIsoCode"] == "USD" and r["IsActive"] == "true"
              and r["Pricebook2.$$Name$IsStandard"] == "Standard Price Book;true"}
    components = {(r["ParentProduct.StockKeepingUnit"], r["ChildProduct.StockKeepingUnit"])
                  for r in _rows("qb-pcm/ProductRelatedComponent.csv")}
    for f in fx.FIXTURES:
        for line in f.lines:
            check(f"{f.key}: {line.sku} {line.selling_model} has a USD standard entry",
                  (line.sku, line.selling_model) in priced)
            if line.selling_model.startswith("Term"):
                # A bare comparison, not equal(): CodeQL reads any "billing" name as private data
                # and flags printing it (py/clear-text-logging-sensitive-data).
                check(f"{f.key}: {line.sku} Term Annual bills Annual", line.billing_frequency == "Annual")
            if line.selling_model.startswith("Evergreen"):
                equal(f"{f.key}: {line.sku} Evergreen uses Anniversary", line.period_boundary, "Anniversary")
        if f.bundle:
            root = f.lines[0].sku
            for child in f.lines[1:]:
                check(f"{f.key}: {child.sku} is a component of {root}", (root, child.sku) in components)
    defaults = {r["ChildProduct.StockKeepingUnit"]: int(float(r["Quantity"]))
                for r in _rows("qb-pcm/ProductRelatedComponent.csv")
                if r["ParentProduct.StockKeepingUnit"] == "QB-COMPLETE" and r["IsDefaultComponent"] == "true"}
    equal("bundle defaults match the seed's default components and quantities",
          {l.sku: l.quantity for l in fx.BUNDLE_DEFAULTS}, defaults)
    lab5 = fx.FIXTURES_BY_KEY["lab5-bundle"].lines
    check("Lab 5 bundle has Additional Messages x8 Term Annual",
          fx.LineSpec("QB-MSG-STRT", "Term Annual", 8, "Annual", "Anniversary") in lab5)


def test_select_fixtures():
    equal("no --only runs all", len(fx.select_fixtures(None)), len(fx.FIXTURES))
    equal("comma and repeat both work, in declared order",
          [f.key for f in fx.select_fixtures(["lab6-ramp,lab5-license", "bank-mixed"])],
          ["lab5-license", "lab6-ramp", "bank-mixed"])
    try:
        fx.select_fixtures(["lab9"])
        check("an unknown key is refused", False)
    except ValueError:
        check("an unknown key is refused", True)
    # Omitted means all; supplied but naming nothing (an unset shell variable) is refused.
    for empty in ([""], [","], [" , "]):
        try:
            fx.select_fixtures(empty)
            check(f"--only {empty!r} is refused, not read as all", False)
        except ValueError:
            check(f"--only {empty!r} is refused, not read as all", True)


def test_fixture_state():
    f = fx.FIXTURES_BY_KEY["lab6-renewal"]
    equal("no quote: absent", fx.fixture_state(FakeClient([]), f, "001A"), ("absent", None))
    partial = FakeClient([("FROM Quote", [{"Id": "0Q0A"}])])
    equal("quote without an activated order: partial", fx.fixture_state(partial, f, "001A"), ("partial", "0Q0A"))
    done = FakeClient([("FROM Quote", [{"Id": "0Q0A"}]), ("FROM Order", [{"Id": "801A"}])])
    equal("quote with an activated order: done", fx.fixture_state(done, f, "001A"), ("done", "801A"))
    check("the quote is found by its exact name",
          "Name = 'WS-FIX-LAB6-RENEWAL Quote'" in done.queries[0])
    check("and only on the account", "QuoteAccountId = '001A'" in done.queries[0])
    check("only an activated order counts", "Status = 'Activated'" in done.queries[1])
    orphan = FakeClient([("FROM Opportunity", [{"Id": "006A"}])])
    equal("an opportunity with no quote: partial", fx.fixture_state(orphan, f, "001A"), ("partial", "006A"))
    check("the opportunity is found by name on the account",
          "Name = 'WS-FIX-LAB6-RENEWAL Opportunity'" in orphan.queries[1]
          and "AccountId = '001A'" in orphan.queries[1])


class _Account:
    id = "001A"
    currency_iso_code = "USD"


def test_partial_fixture_writes_nothing():
    client = FakeClient([("FROM Quote", [{"Id": "0Q0A"}])])
    note = fx.run_lines_fixture(client, ctx=None, account=_Account(), fixture=fx.FIXTURES_BY_KEY["lab6-cancel"])
    check("a partial fixture is reported as skipped", note.startswith("SKIPPED"), note)
    equal("and only read", len(client.queries), 2)
    orphan = FakeClient([("FROM Opportunity", [{"Id": "006A"}])])
    note = fx.run_lines_fixture(orphan, ctx=None, account=_Account(), fixture=fx.FIXTURES_BY_KEY["lab6-cancel"])
    check("an opportunity left with no quote is skipped, not duplicated", note.startswith("SKIPPED"), note)


def test_incomplete_assets_fail_the_fixture():
    from collections import namedtuple
    Poll = namedtuple("Poll", "asset_ids status")
    equal("a converged poll gives its asset count", fx.require_assets("1", Poll(["02iA", "02iB"], "converged")), 2)
    for label, poll in (("a timeout with no assets", Poll([], "timeout_empty")),
                        ("a timeout with some assets", Poll(["02iA"], "timeout_partial")),
                        ("a converged poll with no assets", Poll([], "converged"))):
        try:
            fx.require_assets("1", poll)
            check(f"{label} fails the fixture", False)
        except RuntimeError:
            check(f"{label} fails the fixture", True)


from collections import namedtuple  # noqa: E402

Poll = namedtuple("Poll", "asset_ids status")


@contextmanager
def _fake_modules(**modules):
    """Stand in for txn_data_harness submodules (which import requests): name -> namespace."""
    import importlib
    pkg = importlib.import_module("scripts.txn_data_harness")
    saved = {}
    for short, fake in modules.items():
        name = f"scripts.txn_data_harness.{short}"
        saved[short] = (sys.modules.get(name), pkg.__dict__.get(short))
        sys.modules[name] = fake
        setattr(pkg, short, fake)
    try:
        yield
    finally:
        for short, (module, attr) in saved.items():
            name = f"scripts.txn_data_harness.{short}"
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module
            if attr is None:
                pkg.__dict__.pop(short, None)
            else:
                setattr(pkg, short, attr)


class FakeLifecycle:
    """poll_assets returns ``poll``; billing and invoice calls are recorded."""

    def __init__(self, poll, schedules=("0bsE",), invoice=("3ttE", "INV-1")):
        self.poll, self.schedules, self.invoice = poll, list(schedules), invoice
        self.polled, self.generated, self.tagged, self.generate_kwargs = [], [], [], []

    def poll_assets(self, client, order_id, timeout=None):
        self.polled.append(order_id)
        return self.poll

    def count_order_items(self, client, order_id):
        return len(self.schedules)

    def poll_billing_schedules(self, client, order_id, expected_count=None, timeout=None):
        return self.schedules

    def generate_invoice(self, client, schedule_ids, run_id, timeout=None, **kwargs):
        self.generated.append(list(schedule_ids))
        self.generate_kwargs.append(kwargs)
        return self.invoice

    def tag_invoice(self, client, invoice_id, run_id):
        self.tagged.append(invoice_id)


@contextmanager
def _fake_lifecycle(poll):
    fake = FakeLifecycle(poll)
    with _fake_modules(lifecycle=fake):
        yield fake.polled


def _assets(*skus):
    """Asset rows for the SKU check, one per SKU."""
    return ("FROM Asset", [{"Id": f"02i{i}", "Product2": {"StockKeepingUnit": sku}} for i, sku in enumerate(skus)])


def _ramp_order(order_id="801R", quantities=(1, 2, 3)):
    return ("FROM OrderItem", [{"OrderId": order_id, "Quantity": float(q)} for q in quantities])


ACCOUNT = type("Account", (), {"id": "001A", "currency_iso_code": "USD"})()


def test_asset_count_is_distinct_assets():
    # The poll returns one id per asset action source row: a ramp order's three segment
    # rows all point to one asset.
    equal("three rows on one asset count as one asset",
          fx.require_assets("1", Poll(["02iR", "02iR", "02iR"], "converged")), 1)
    equal("rows on different assets still count each",
          fx.require_assets("1", Poll(["02iA", "02iA", "02iB"], "converged")), 2)
    done = FakeClient([("FROM QuoteLineGroup", [{"QuoteId": "0Q0R"}]), _ramp_order(), _assets("TEST-SUB")])
    with _fake_lifecycle(Poll(["02iR", "02iR", "02iR"], "converged")):
        note = fx.run_ramp_fixture(done, ACCOUNT, "org")
    check("the ramp rerun note counts its one asset", "(order 801R, 1 asset(s))" in note, note)


def test_assets_must_cover_the_fixture_products():
    bundle = fx.FIXTURES_BY_KEY["lab5-bundle"]
    equal("a bundle needs an asset for every line's product", fx.FIXTURES_BY_KEY["lab5-bundle"].skus,
          {"QB-COMPLETE", "QB-MSG-STRT", "QB-API-MGMT", "QB-API-REQT", "QB-DB", "QB-SRV-OG-PSH"})
    equal("the ramp needs TEST-SUB", fx.FIXTURES_BY_KEY["lab6-ramp"].skus, {"TEST-SUB"})
    root_only = FakeClient([_assets("QB-COMPLETE")])
    try:
        fx.require_assets("1", Poll(["02i0"], "converged"), root_only, bundle.skus)
        check("a converged poll with only the bundle root fails the fixture", False)
    except RuntimeError as exc:
        check("a converged poll with only the bundle root fails the fixture", "QB-DB" in str(exc), str(exc))
    every = FakeClient([_assets(*sorted(bundle.skus))])
    equal("every product's asset present: ok",
          fx.require_assets("1", Poll([f"02i{i}" for i in range(6)], "converged"), every, bundle.skus), 6)
    # A rerun of a done fixture checks the products too.
    client = FakeClient([("FROM Quote WHERE", [{"Id": "0Q0A"}]), ("FROM Order", [{"Id": "801A"}]),
                         _assets("QB-COMPLETE")])
    with _fake_lifecycle(Poll(["02i0"], "converged")):
        try:
            fx.run_lines_fixture(client, None, ACCOUNT, bundle)
            check("a rerun with only the bundle root's asset fails", False)
        except RuntimeError:
            check("a rerun with only the bundle root's asset fails", True)
    # An asset cancelled or ended since seeding has no current quantity: not in place on a rerun.
    ended = FakeClient([("FROM Quote WHERE", [{"Id": "0Q0C"}]), ("FROM Order", [{"Id": "801C"}]),
                        ("FROM Asset", [{"Id": "02iC", "CurrentQuantity": 0.0, "Product2": {"StockKeepingUnit": "QB-API"}}])])
    with _fake_lifecycle(Poll(["02iC"], "converged")):
        try:
            note = fx.run_lines_fixture(ended, None, ACCOUNT, fx.FIXTURES_BY_KEY["lab6-cancel"])
            check("a rerun whose asset has no current quantity fails", False, note)
        except RuntimeError as exc:
            check("a rerun whose asset has no current quantity fails", "QB-API" in str(exc), str(exc))
    check("the asset check reads the current quantity", "CurrentQuantity" in ended.queries[-1], ended.queries[-1])


def test_ramp_state():
    equal("nothing on the account: absent", fx.ramp_state(FakeClient([]), "001A"), ("absent", None))
    # Found by the name the builder now gives it, and done only with the 1, 2, 3 segments.
    named = FakeClient([("FROM Quote WHERE", [{"Id": "0Q0R"}]), _ramp_order()])
    equal("the named ramp with an activated 1, 2, 3 order: done", fx.ramp_state(named, "001A"), ("done", "801R"))
    check("the ramp quote is found by its name on the account",
          "Name = 'WS-FIX-LAB6-RAMP Quote'" in named.queries[0] and "QuoteAccountId = '001A'" in named.queries[0])
    check("the segment check names TEST-SUB", "'TEST-SUB'" in named.queries[1])
    unordered = FakeClient([("FROM Quote WHERE", [{"Id": "0Q0R"}])])
    equal("the named ramp with no activated order: partial (an interrupted run)",
          fx.ramp_state(unordered, "001A"), ("partial", "0Q0R"))
    misshapen = FakeClient([("FROM Quote WHERE", [{"Id": "0Q0R"}]), _ramp_order(quantities=(1, 1))])
    equal("the named ramp ordered without its three segments: partial",
          fx.ramp_state(misshapen, "001A"), ("partial", "801R"))
    orphan = FakeClient([("FROM Opportunity", [{"Id": "006R"}])])
    equal("the ramp's opportunity with no quote: partial", fx.ramp_state(orphan, "001A"), ("partial", "006R"))
    check("found by name on the account",
          "Name = 'WS-FIX-LAB6-RAMP Opportunity'" in orphan.queries[1] and "AccountId = '001A'" in orphan.queries[1])
    # A ramp the builder made before it named the quote counts only with the fixture's shape.
    legacy = FakeClient([("FROM QuoteLineGroup", [{"QuoteId": "0Q0L"}]), _ramp_order("801L")])
    equal("an unnamed activated ramp with quantities 1, 2, 3: done", fx.ramp_state(legacy, "001A"), ("done", "801L"))
    lab3 = FakeClient([("FROM QuoteLineGroup", [{"QuoteId": "0Q0X"}]), _ramp_order("801X", (1, 1, 1)),
                       ("FROM Order WHERE", [{"QuoteId": "0Q0X"}]),
                       ("FROM QuoteLineItem", [{"QuoteId": "0Q0X", "Quantity": 1.0}] * 3)])
    equal("an attendee's own ordered TEST-SUB ramp (quantities 1, 1, 1) is not the fixture: absent",
          fx.ramp_state(lab3, "001A"), ("absent", None))
    # The builder patches the quantities last, so a run stopped before then leaves three
    # unordered segments at other quantities: reported, but neither done nor blocking.
    leftover = FakeClient([("FROM QuoteLineGroup", [{"QuoteId": "0Q0L"}]),
                           ("FROM QuoteLineItem", [{"QuoteId": "0Q0L", "Quantity": 1.0}] * 3)])
    equal("an unnamed unordered three-segment ramp at other quantities: a possible leftover",
          fx.ramp_state(leftover, "001A"), ("leftover", "0Q0L"))
    two = FakeClient([("FROM QuoteLineGroup", [{"QuoteId": "0Q0T"}]),
                      ("FROM QuoteLineItem", [{"QuoteId": "0Q0T", "Quantity": 1.0}] * 2)])
    equal("an unordered ramp with two segments is not the builder's: absent",
          fx.ramp_state(two, "001A"), ("absent", None))
    built = []
    real_subprocess = fx.subprocess
    fx.subprocess = type("S", (), {"run": staticmethod(
        lambda cmd, cwd=None: built.append(cmd) or type("R", (), {"returncode": 0})())})
    try:
        note = fx.run_ramp_fixture(FakeClient(leftover.answers), ACCOUNT, "org")
    finally:
        fx.subprocess = real_subprocess
    check("a possible leftover does not block the build", len(built) == 1 and not note.startswith("SKIPPED"), note)
    check("and the note names it", "0Q0L" in note and "leftover" in note, note)
    unordered_legacy = FakeClient([("FROM QuoteLineGroup", [{"QuoteId": "0Q0L"}]),
                                   ("FROM QuoteLineItem", [{"QuoteId": "0Q0L", "Quantity": float(q)} for q in (1, 2, 3)])])
    equal("an unnamed 1, 2, 3 ramp quote with no activated order: partial",
          fx.ramp_state(unordered_legacy, "001A"), ("partial", "0Q0L"))
    note = fx.run_ramp_fixture(unordered, ACCOUNT, "org")
    check("a partial ramp is reported, not built again", note.startswith("SKIPPED"), note)


def test_ramp_command_names_the_records():
    cmd = fx.ramp_command("python", "org", dt.date(2027, 1, 19))
    equal("the builder names the ramp's records after the fixture", cmd[cmd.index("--record-name") + 1],
          "WS-FIX-LAB6-RAMP")
    equal("builder opportunity name", bq.record_names("WS-FIX-LAB6-RAMP", "Infinitech"),
          ("WS-FIX-LAB6-RAMP Opportunity", "WS-FIX-LAB6-RAMP Quote"))
    equal("builder default names", bq.record_names("", "Infinitech"),
          ("New Opportunity for Infinitech", "New Quote For Infinitech"))


def test_ramp_rerun_checks_assets():
    def done():
        return FakeClient([("FROM QuoteLineGroup", [{"QuoteId": "0Q0R"}]), _ramp_order(), _assets("TEST-SUB")])

    with _fake_lifecycle(Poll(["02iR"], "converged")) as polled:
        note = fx.run_ramp_fixture(done(), ACCOUNT, "org")
    equal("a ramp rerun polls the ramp order's assets", polled, ["801R"])
    check("and reports their count", note.startswith("already in place") and "1 asset(s)" in note, note)
    with _fake_lifecycle(Poll([], "timeout_empty")):
        try:
            note = fx.run_ramp_fixture(done(), ACCOUNT, "org")
            check("a ramp rerun without assets fails the fixture", False, note)
        except RuntimeError:
            check("a ramp rerun without assets fails the fixture", True)


POSTED = {"InvoiceId": "3ttP", "Invoice": {"InvoiceNumber": "INV-2", "Status": "Posted"}}
DRAFT = {"InvoiceId": "3ttE", "Invoice": {"InvoiceNumber": "INV-1", "Status": "Draft"}}


def test_invoice_rerun_never_resubmits():
    evergreen = fx.FIXTURES_BY_KEY["lab6-evergreen"]

    def done(*invoice_lines):
        return FakeClient([("FROM Quote WHERE", [{"Id": "0Q0E"}]), ("FROM Order", [{"Id": "801E"}]),
                           _assets("TEST-SUB"), ("FROM InvoiceLine", list(invoice_lines))])

    fake = FakeLifecycle(Poll(["02iE"], "converged"))
    with _fake_modules(lifecycle=fake):
        note = fx.run_lines_fixture(done({"InvoiceId": "3ttE", "Invoice": {"InvoiceNumber": "INV-1", "Status": "Draft"}}),
                                    None, ACCOUNT, evergreen)
        check("a rerun reports the existing draft", "draft invoice INV-1" in note, note)
        missing = fx.run_lines_fixture(done(), None, ACCOUNT, evergreen)
        posted = fx.run_lines_fixture(done(POSTED), None, ACCOUNT, evergreen)
        either = fx.run_lines_fixture(done(POSTED, DRAFT), None, ACCOUNT, evergreen)
    check("a rerun whose only invoice was posted is unfinished", posted.startswith("SKIPPED"), posted)
    check("and says what it found and that a Draft is made by hand",
          "INV-2" in posted and "Posted" in posted and "by hand" in posted, posted)
    check("a Draft among the order's invoices is the fixture's", "draft invoice INV-1" in either, either)
    check("a rerun with no invoice visible is unfinished, for manual recovery", missing.startswith("SKIPPED"), missing)
    equal("a rerun never submits a draft request", fake.generated, [])
    first = FakeLifecycle(Poll(["02iE"], "converged"))
    with _fake_modules(lifecycle=first):
        note = fx.ensure_draft_invoice(FakeClient([]), evergreen, "801E")
    equal("the activating run sends one draft request", first.generated, [["0bsE"]])
    equal("with no transport retry, since the request has no idempotency key",
          first.generate_kwargs, [{"retry": False}])
    equal("and never rewrites an invoice's description", fake.tagged, [])


def test_dry_run_counts_unfinished_and_resolves_the_ramp():
    import io
    import types
    from contextlib import redirect_stdout
    resolved = []
    account = types.SimpleNamespace(id="001A", currency_iso_code="USD", is_billing_ready=True)
    discovery = types.SimpleNamespace(
        discover=lambda client, account_name=None: types.SimpleNamespace(opportunity_stage="Prospecting"),
        resolve_account=lambda client, name: account,
        resolve_product=lambda client, sku, selling_model=None, currency=None: resolved.append((sku, selling_model))
        or types.SimpleNamespace(needs_end_date=False, default_term=None),
    )
    models = types.SimpleNamespace(LineItem=lambda **kw: kw)

    lifecycle = FakeLifecycle(Poll(["02iE"], "converged"))
    output = []

    def run(answers, only):
        auth = types.SimpleNamespace(SfRestClient=types.SimpleNamespace(from_alias=lambda org: FakeClient(answers)))
        out = io.StringIO()
        with _fake_modules(discovery=discovery, auth=auth, models=models, lifecycle=lifecycle), \
                redirect_stdout(out):
            code = fx.main(["--org", "o", "--dry-run", "--only", only])
        output[:] = [out.getvalue()]
        return code

    equal("a dry run with a partial fixture exits 1",
          run([("FROM Quote WHERE", [{"Id": "0Q0A"}])], "lab6-renewal"), 1)
    equal("a dry run with absent fixtures exits 0", run([], "lab6-renewal,lab6-ramp"), 0)
    check("and resolves the ramp's TEST-SUB Term Annual entry", ("TEST-SUB", "Term Annual") in resolved, resolved)
    equal("a dry run with a partial ramp exits 1", run([("FROM Opportunity", [{"Id": "006R"}])], "lab6-ramp"), 1)
    leftover = [("FROM QuoteLineGroup", [{"QuoteId": "0Q0L"}]),
                ("FROM QuoteLineItem", [{"QuoteId": "0Q0L", "Quantity": 1.0}] * 3)]
    equal("a dry run with a possible leftover ramp exits 0, as the write run builds", run(leftover, "lab6-ramp"), 0)
    check("and reports the leftover", "0Q0L" in output[0] and "leftover" in output[0], output[0])
    # The write run reports a done evergreen with no invoice SKIPPED, so its dry run must not read ok.
    evergreen = [("FROM Quote WHERE", [{"Id": "0Q0E"}]), ("FROM Order", [{"Id": "801E"}]), _assets("TEST-SUB")]
    equal("a dry run with the evergreen order but no invoice exits 1", run(evergreen, "lab6-evergreen"), 1)
    check("and says no invoice has its schedules", "no invoice" in output[0], output[0])
    invoiced = evergreen + [("FROM InvoiceLine", [{"InvoiceId": "3ttE", "Invoice": {"InvoiceNumber": "INV-1", "Status": "Draft"}}])]
    equal("a dry run with the evergreen order and its invoice exits 0", run(invoiced, "lab6-evergreen"), 0)
    check("and names the invoice", "INV-1" in output[0], output[0])
    equal("a dry run whose evergreen invoice was posted exits 1",
          run(evergreen + [("FROM InvoiceLine", [POSTED])], "lab6-evergreen"), 1)
    check("and names the posted invoice", "INV-2" in output[0] and "Posted" in output[0], output[0])
    # The write rerun fails a done fixture whose assets are missing or ended, so its dry run must too.
    ended = [("FROM Quote WHERE", [{"Id": "0Q0C"}]), ("FROM Order", [{"Id": "801C"}]),
             ("FROM Asset", [{"Id": "02iC", "CurrentQuantity": 0.0, "Product2": {"StockKeepingUnit": "QB-API"}}])]
    equal("a dry run whose done fixture's asset has ended exits 1", run(ended, "lab6-cancel"), 1)
    check("and says so", "no current quantity" in output[0], output[0])
    ramp_done = [("FROM Quote WHERE", [{"Id": "0Q0R"}]), _ramp_order(), _assets("TEST-SUB")]
    equal("a dry run with the ramp in place exits 0", run(ramp_done, "lab6-ramp"), 0)
    equal("a dry run whose ramp has no asset exits 1",
          run([("FROM Quote WHERE", [{"Id": "0Q0R"}]), _ramp_order()], "lab6-ramp"), 1)
    equal("the dry run sends no draft request", lifecycle.generated, [])


def test_unfinished_fixtures_fail_the_run():
    import io
    from contextlib import redirect_stdout
    with redirect_stdout(io.StringIO()):
        equal("all in place: exit 0", fx.summarize(7, 0, 0), 0)
        equal("one unfinished: exit 1", fx.summarize(1, 0, 1), 1)
        equal("one failed: exit 1", fx.summarize(7, 1, 0), 1)


def _ramp_args_refused(cmd):
    """True if build_quote_to_asset.py's main() refuses these arguments."""
    sys.argv = ["build_quote_to_asset.py", *cmd[2:]]
    reached = []
    real_build, bq.build_one = bq.build_one, lambda *a, **k: reached.append(a)
    stderr, sys.stderr = sys.stderr, open(os.devnull, "w")
    stdout, sys.stdout = sys.stdout, open(os.devnull, "w")
    try:
        bq.main()
    except SystemExit as exc:
        return exc.code == 2 or not reached
    finally:
        sys.stderr.close()
        sys.stderr = stderr
        sys.stdout.close()
        sys.stdout = stdout
        bq.build_one = real_build
    return not reached


def test_ramp_dates_pass_build_quote_to_asset():
    day = dt.date(2027, 1, 1)
    refused = []
    while day < dt.date(2029, 1, 1):  # two years, across 29 February 2028
        cmd = fx.ramp_command("python", "org", day)
        if _ramp_args_refused(cmd):
            refused.append(day.isoformat())
        day += dt.timedelta(days=1)
    equal("every start from 2027 to 2028 passes the ramp argument rules", refused, [])
    equal("London (19 January 2027) starts that day", fx.ramp_start(dt.date(2027, 1, 19)), dt.date(2027, 1, 19))
    equal("1 March 2027 moves back to 28 February", fx.ramp_start(dt.date(2027, 3, 1)), dt.date(2027, 2, 28))
    cmd = fx.ramp_command("python", "my-org", dt.date(2027, 1, 19))
    for flag, value in (("--ramp-kind", "group"), ("--ramp-quantities", "1,2,3"),
                        ("--end", "2030-01-18"), ("--accounts", "Infinitech")):
        equal(f"ramp command {flag}", cmd[cmd.index(flag) + 1], value)
    check("ramp tolerates the evergreen TEST-SUB asset", "--allow-existing-asset" in cmd)


def test_task_command():
    equal("task command, defaults", task.fixtures_command("py", "u@x"),
          ["py", "scripts/partner_workshop/seed_lab_fixtures.py", "--org", "u@x"])
    equal("task command, only and dry run", task.fixtures_command("py", "u@x", "lab6-ramp", "True"),
          ["py", "scripts/partner_workshop/seed_lab_fixtures.py", "--org", "u@x",
           "--only", "lab6-ramp", "--dry-run"])
    equal("dry_run false writes", "--dry-run" in task.fixtures_command("py", "u@x", None, "false"), False)
    equal("an explicitly empty only is passed on, so the script refuses it",
          task.fixtures_command("py", "u@x", ""), ["py", "scripts/partner_workshop/seed_lab_fixtures.py",
                                                   "--org", "u@x", "--only", ""])
    for word in ("on", "yes", "Y", "1", True):
        check(f"dry_run {word!r} stays read-only", "--dry-run" in task.fixtures_command("py", "u@x", None, word))
    try:
        task.fixtures_command("py", "u@x", None, "maybe")
        check("an unknown dry_run value is refused", False)
    except ValueError:
        check("an unknown dry_run value is refused", True)


def test_approver_step_needs_the_approval_build():
    # The Lab 3 approval workflow deploys only with quantumbit and approvals (prepare_approvals);
    # qb alone loads data. Read as text: this suite stays PyYAML-free.
    with open(os.path.join(_ROOT, "cumulusci.yml")) as fh:
        text = fh.read()
    flow = text[text.index("\n  prepare_partner_workshop:\n"):]
    flow = flow[:flow.index("\n\n  ", 1)]
    step = flow[flow.index("task: assign_approver_group_members"):]
    when = step[step.index("when:"):].splitlines()[0]
    for flag in ("qb", "quantumbit", "approvals"):
        check(f"the approver step needs {flag}", f"project_config.project__custom__{flag} " in when + " ", when)


def test_list_needs_no_org():
    stdout, sys.stdout = sys.stdout, open(os.devnull, "w")
    try:
        code = fx.main(["--list"])
    finally:
        sys.stdout.close()
        sys.stdout = stdout
    equal("--list runs without an org", code, 0)


if __name__ == "__main__":
    sys.exit(harness.run_groups(globals()))
