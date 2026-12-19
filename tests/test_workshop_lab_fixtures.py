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


def test_invoice_description_kept():
    tagged = FakeClient([("FROM Invoice", [{"Description": "facilitator note"}])])
    equal("an invoice with a description reads as tagged", fx.invoice_description(tagged, "3ttA"), "facilitator note")
    equal("an empty description reads as untagged",
          fx.invoice_description(FakeClient([("FROM Invoice", [{"Description": None}])]), "3ttA"), None)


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


def test_asset_count_is_distinct_assets():
    from collections import namedtuple
    Poll = namedtuple("Poll", "asset_ids status")
    # The poll returns one id per asset action source row: a ramp order's three segment
    # rows all point to one asset.
    equal("three rows on one asset count as one asset",
          fx.require_assets("1", Poll(["02iR", "02iR", "02iR"], "converged")), 1)
    equal("rows on different assets still count each",
          fx.require_assets("1", Poll(["02iA", "02iA", "02iB"], "converged")), 2)
    account = type("Account", (), {"id": "001A"})()
    done = FakeClient([("FROM QuoteLineGroup", [{"QuoteId": "0Q0R"}]),
                       ("FROM OrderItem", [{"OrderId": "801R"}])])
    with _fake_lifecycle(Poll(["02iR", "02iR", "02iR"], "converged")):
        note = fx.run_ramp_fixture(done, account, "org")
    check("the ramp rerun note counts its one asset", "(order 801R, 1 asset(s))" in note, note)


def test_ramp_state():
    equal("no ramp schedule quote: absent", fx.ramp_state(FakeClient([]), "001A"), ("absent", None))
    client = FakeClient([("FROM QuoteLineGroup", [{"QuoteId": "0Q0R"}]),
                         ("FROM OrderItem", [{"OrderId": "801R"}])])
    equal("activated order from a ramp quote with TEST-SUB: done", fx.ramp_state(client, "001A"), ("done", "801R"))
    check("the line check names TEST-SUB", "'TEST-SUB'" in client.queries[1])
    partial = FakeClient([("FROM QuoteLineGroup", [{"QuoteId": "0Q0R"}]),
                          ("FROM QuoteLineItem", [{"QuoteId": "0Q0R"}])])
    equal("ramp quote with TEST-SUB and no activated order: partial",
          fx.ramp_state(partial, "001A"), ("partial", "0Q0R"))
    other = FakeClient([("FROM QuoteLineGroup", [{"QuoteId": "0Q0X"}])])
    equal("another product's ramp quote: absent", fx.ramp_state(other, "001A"), ("absent", None))
    note = fx.run_ramp_fixture(partial, type("Account", (), {"id": "001A"})(), "org")
    check("a partial ramp is reported, not built again", note.startswith("SKIPPED"), note)


@contextmanager
def _fake_lifecycle(poll):
    """Stand in for txn_data_harness.lifecycle (which imports requests): poll_assets returns ``poll``."""
    import importlib
    import types
    name = "scripts.txn_data_harness.lifecycle"
    pkg = importlib.import_module("scripts.txn_data_harness")
    polled = []
    fake = types.SimpleNamespace(poll_assets=lambda client, order_id, timeout=None: polled.append(order_id) or poll)
    saved_module, saved_attr = sys.modules.get(name), pkg.__dict__.get("lifecycle")
    sys.modules[name], pkg.lifecycle = fake, fake
    try:
        yield polled
    finally:
        if saved_module is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = saved_module
        if saved_attr is None:
            pkg.__dict__.pop("lifecycle", None)
        else:
            pkg.lifecycle = saved_attr


def test_ramp_rerun_checks_assets():
    from collections import namedtuple
    Poll = namedtuple("Poll", "asset_ids status")
    account = type("Account", (), {"id": "001A"})()

    def done():
        return FakeClient([("FROM QuoteLineGroup", [{"QuoteId": "0Q0R"}]),
                           ("FROM OrderItem", [{"OrderId": "801R"}])])

    with _fake_lifecycle(Poll(["02iR"], "converged")) as polled:
        note = fx.run_ramp_fixture(done(), account, "org")
    equal("a ramp rerun polls the ramp order's assets", polled, ["801R"])
    check("and reports their count", note.startswith("already in place") and "1 asset(s)" in note, note)
    with _fake_lifecycle(Poll([], "timeout_empty")):
        try:
            note = fx.run_ramp_fixture(done(), account, "org")
            check("a ramp rerun without assets fails the fixture", False, note)
        except RuntimeError:
            check("a ramp rerun without assets fails the fixture", True)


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
    for word in ("on", "yes", "Y", "1", True):
        check(f"dry_run {word!r} stays read-only", "--dry-run" in task.fixtures_command("py", "u@x", None, word))
    try:
        task.fixtures_command("py", "u@x", None, "maybe")
        check("an unknown dry_run value is refused", False)
    except ValueError:
        check("an unknown dry_run value is refused", True)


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
