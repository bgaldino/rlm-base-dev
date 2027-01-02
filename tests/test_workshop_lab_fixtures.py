#!/usr/bin/env python3
"""Offline tests for the partner workshop lab fixtures (scripts/partner_workshop/seed_lab_fixtures.py).

No org: a fake client answers the state queries, and the seed CSVs stand in for the catalog.

  1. Every fixture line names a product and selling model the QB seed prices in USD on the
     Standard Price Book, every bundle child is a component of its root, and Term Annual
     lines carry the Annual billing the build needs.
  2. One read-only state decides every run: a named quote with an activated order (the
     ramp's with its 1, 2, 3 segments), an asset on that order for every product and, for the
     evergreen fixture, a Draft invoice is "done"; anything less is "unfinished" and is
     reported, never placed again; a build counts only once that state reads done; and a
     dry run reports what a write run would.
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
bq = _load("build_quote_to_asset", "skills/usage-consumption/scripts/build_quote_to_asset.py")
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


from collections import namedtuple  # noqa: E402

Poll = namedtuple("Poll", "asset_ids status")


@contextmanager
def _fake_modules(**modules):
    """Stand in for txn_data_harness submodules: name -> namespace."""
    import importlib
    pkg = importlib.import_module("txn_data_harness")
    assert pkg.__file__ and pkg.__file__.startswith(str(fx.HARNESS)), pkg
    saved = {}
    for short, fake in modules.items():
        name = f"txn_data_harness.{short}"
        saved[short] = (sys.modules.get(name), pkg.__dict__.get(short))
        sys.modules[name] = fake
        setattr(pkg, short, fake)
    try:
        yield
    finally:
        for short, (module, attr) in saved.items():
            name = f"txn_data_harness.{short}"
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
        self.polled, self.generated, self.tagged, self.generate_kwargs, self.timeouts = [], [], [], [], []
        self.missing_component = None

    def poll_assets(self, client, order_id, timeout=None):
        self.polled.append(order_id)
        self.timeouts.append(timeout)
        return self.poll

    def resolve_bundle_links(self, client, lines):
        if self.missing_component:
            raise RuntimeError(f"{self.missing_component} is not a component of the root")
        return ["link"] * (len(lines) - 1)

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


def _ramp_order(order_id="801R", quantities=(1, 2, 3), years=None):
    """TEST-SUB order lines, one per segment, starting in successive years unless ``years`` says."""
    years = years or range(2027, 2027 + len(quantities))
    return ("FROM OrderItem", [{"OrderId": order_id, "Quantity": float(q),
                                "ServiceDate": f"{y}-01-19" if y else None}
                               for q, y in zip(quantities, years)])


ACCOUNT = type("Account", (), {"id": "001A", "currency_iso_code": "USD"})()


def _state(client, key, poll=Poll(["02iA"], "converged")):
    with _fake_lifecycle(poll):
        return fx.fixture_state(client, fx.FIXTURES_BY_KEY[key], "001A")


def test_fixture_state():
    equal("no quote: absent", _state(FakeClient([]), "lab6-renewal"), fx.State("absent"))
    partial = FakeClient([("FROM Quote", [{"Id": "0Q0A"}])])
    state = _state(partial, "lab6-renewal")
    equal("quote without an activated order: unfinished", state[:2], ("unfinished", "0Q0A"))
    check("and says why", "no activated order" in state.note, state.note)
    done = FakeClient([("FROM Quote", [{"Id": "0Q0A"}]), ("FROM Order", [{"Id": "801A"}]), _assets("QB-API-PROD")])
    state = _state(done, "lab6-renewal")
    equal("quote with an activated order and its asset: done", state[:2], ("done", "801A"))
    check("the note counts the assets", "1 asset(s)" in state.note, state.note)
    check("the quote is found by its exact name",
          "Name = 'WS-FIX-LAB6-RENEWAL Quote'" in done.queries[0])
    check("and only on the account", "QuoteAccountId = '001A'" in done.queries[0])
    check("only an activated order counts", "Status = 'Activated'" in done.queries[1])
    check("the oldest named quote wins", "ORDER BY CreatedDate, Id" in done.queries[0], done.queries[0])
    check("and the oldest activated order", "ORDER BY CreatedDate, Id" in done.queries[1]
          and "QuoteId = '0Q0A'" in done.queries[1], done.queries[1])
    with _fake_lifecycle(Poll(["02iA"], "converged")) as polled:
        fx.fixture_state(FakeClient(done.answers), fx.FIXTURES_BY_KEY["lab6-renewal"], "001A")
    equal("assets are polled for that order only", polled, ["801A"])
    # A cloned quote keeps its name: the oldest is used and the count is reported, not blocked.
    twice = FakeClient([("FROM Quote", [{"Id": "0Q0A"}, {"Id": "0Q0B"}]),
                        ("FROM Order", [{"Id": "801A"}, {"Id": "801B"}]), _assets("QB-API-PROD")])
    state = _state(twice, "lab6-renewal")
    equal("two named quotes: the oldest's order is the fixture's", state[:2], ("done", "801A"))
    check("and the report names both counts", "2 quotes" in state.note and "2 activated orders" in state.note, state.note)
    check("orders are read for the oldest quote only, not its clones",
          "QuoteId = '0Q0A'" in twice.queries[1] and "0Q0B" not in twice.queries[1], twice.queries[1])
    clone_only = FakeClient([("FROM Quote", [{"Id": "0Q0A"}, {"Id": "0Q0B"}])])
    state = _state(clone_only, "lab6-renewal")
    equal("an order on a newer clone does not make the oldest quote done", state[:2], ("unfinished", "0Q0A"))
    check("and the unfinished note names the count", "2 quotes" in state.note, state.note)
    check("and says to delete only the oldest quote, since its clones share the opportunity",
          "delete only quote 0Q0A" in state.note and "delete it and" not in state.note, state.note)
    single = _state(FakeClient([("FROM Quote", [{"Id": "0Q0A"}])]), "lab6-renewal")
    check("a lone unfinished quote keeps the delete-both advice", "the fixture's opportunity" in single.note, single.note)
    try:
        _state(FakeClient(twice.answers), "lab6-renewal", Poll([], "timeout_empty"))
        check("a failed asset check names the count", False)
    except RuntimeError as exc:
        check("a failed asset check names the count", "2 quotes" in str(exc), str(exc))
    orphan = FakeClient([("FROM Opportunity", [{"Id": "006A"}])])
    equal("an opportunity with no quote: unfinished", _state(orphan, "lab6-renewal")[:2], ("unfinished", "006A"))
    check("the opportunity is found by name on the account",
          "Name = 'WS-FIX-LAB6-RENEWAL Opportunity'" in orphan.queries[1]
          and "AccountId = '001A'" in orphan.queries[1])


class _Account:
    id = "001A"
    currency_iso_code = "USD"


def test_partial_fixture_writes_nothing():
    client = FakeClient([("FROM Quote", [{"Id": "0Q0A"}])])
    note = fx.run_fixture(client, None, _Account(), fx.FIXTURES_BY_KEY["lab6-cancel"], "org")
    check("a partial fixture is reported as skipped", note.startswith("SKIPPED"), note)
    equal("and only read", len(client.queries), 2)
    orphan = FakeClient([("FROM Opportunity", [{"Id": "006A"}])])
    note = fx.run_fixture(orphan, None, _Account(), fx.FIXTURES_BY_KEY["lab6-cancel"], "org")
    check("an opportunity left with no quote is skipped, not duplicated", note.startswith("SKIPPED"), note)


def test_incomplete_assets_fail_the_fixture():
    equal("a converged poll gives its asset count", fx.require_assets("1", Poll(["02iA", "02iB"], "converged")), 2)
    for label, poll in (("a timeout with no assets", Poll([], "timeout_empty")),
                        ("a timeout with some assets", Poll(["02iA"], "timeout_partial")),
                        ("a converged poll with no assets", Poll([], "converged"))):
        try:
            fx.require_assets("1", poll)
            check(f"{label} fails the fixture", False)
        except RuntimeError:
            check(f"{label} fails the fixture", True)


def _ramp_quote():
    return ("FROM Quote WHERE", [{"Id": "0Q0R"}])


def test_asset_count_is_distinct_assets():
    # The poll returns one id per asset action source row: a ramp order's three segment
    # rows all point to one asset.
    equal("three rows on one asset count as one asset",
          fx.require_assets("1", Poll(["02iR", "02iR", "02iR"], "converged")), 1)
    equal("rows on different assets still count each",
          fx.require_assets("1", Poll(["02iA", "02iA", "02iB"], "converged")), 2)
    done = FakeClient([_ramp_quote(), _ramp_order(), _assets("TEST-SUB")])
    with _fake_lifecycle(Poll(["02iR", "02iR", "02iR"], "converged")):
        note = fx.run_fixture(done, None, ACCOUNT, fx.FIXTURES_BY_KEY["lab6-ramp"], "org")
    check("the ramp rerun note counts its one asset", "order 801R, 1 asset(s)" in note, note)


def test_assets_must_cover_the_fixture_products():
    bundle = fx.FIXTURES_BY_KEY["lab5-bundle"]
    equal("a bundle needs an asset for every line's product", bundle.skus,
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
    # An asset starting after the org's today has a current quantity of 0: still the order's asset.
    future = FakeClient([("FROM Asset", [{"Id": "02iC", "CurrentQuantity": 0.0, "Product2": {"StockKeepingUnit": "QB-API"}}])])
    equal("an asset with no current quantity still counts",
          fx.require_assets("801C", Poll(["02iC"], "converged"), future, {"QB-API"}), 1)
    check("the asset check reads only the order's assets", "WHERE Id IN ('02iC')" in future.queries[-1], future.queries[-1])


def test_ramp_identity_is_its_name():
    ramp = "lab6-ramp"
    equal("nothing on the account: absent", _state(FakeClient([]), ramp), fx.State("absent"))
    named = FakeClient([_ramp_quote(), _ramp_order(), _assets("TEST-SUB")])
    equal("the named ramp with an activated 1, 2, 3 order and its asset: done", _state(named, ramp)[:2], ("done", "801R"))
    check("the ramp quote is found by its name on the account",
          "Name = 'WS-FIX-LAB6-RAMP Quote'" in named.queries[0] and "QuoteAccountId = '001A'" in named.queries[0])
    check("the segment check names TEST-SUB", "'TEST-SUB'" in named.queries[1])
    check("and only activated orders from the named quote",
          "Order.Status = 'Activated'" in named.queries[1] and "Order.QuoteId = '0Q0R'" in named.queries[1],
          named.queries[1])
    check("oldest first", "ORDER BY Order.CreatedDate, OrderId" in named.queries[1], named.queries[1])
    equal("the named ramp with no activated order: unfinished",
          _state(FakeClient([_ramp_quote()]), ramp)[:2], ("unfinished", "0Q0R"))
    equal("the named ramp ordered without its three segments: unfinished",
          _state(FakeClient([_ramp_quote(), _ramp_order(quantities=(1, 1))]), ramp)[:2], ("unfinished", "801R"))
    equal("fractional segments are not the fixture's 1, 2, 3",
          _state(FakeClient([_ramp_quote(), _ramp_order(quantities=(1.5, 2, 3))]), ramp)[0], "unfinished")
    equal("segments 3, 2, 1 in start-date order are not the fixture's",
          _state(FakeClient([_ramp_quote(), _ramp_order(quantities=(3, 2, 1))]), ramp)[0], "unfinished")
    shuffled = FakeClient([_ramp_quote(), _ramp_order(quantities=(3, 1, 2), years=(2029, 2027, 2028)),
                           _assets("TEST-SUB")])
    equal("rows read out of date order still check in start-date order", _state(shuffled, ramp)[:2], ("done", "801R"))
    check("the segments are read with their start dates", "ServiceDate" in shuffled.queries[1], shuffled.queries[1])
    for label, years in (("segments sharing a start date", (2027, 2027, 2028)), ("segments with no start date", (0, 0, 0))):
        equal(f"{label} are not the fixture's three periods",
              _state(FakeClient([_ramp_quote(), _ramp_order(quantities=(2, 1, 3), years=years), _assets("TEST-SUB")]),
                     ramp)[0], "unfinished")
    orphan = FakeClient([("FROM Opportunity", [{"Id": "006R"}])])
    equal("the ramp's opportunity with no quote: unfinished", _state(orphan, ramp)[:2], ("unfinished", "006R"))
    # The name is the ramp's only identity: an unnamed ramp quote (an attendee's own, or one a
    # pre-release build of this script made) is never read as the fixture.
    unnamed = FakeClient([("FROM QuoteLineGroup", [{"QuoteId": "0Q0L"}]), _ramp_order("801L"), _assets("TEST-SUB")])
    equal("an unnamed ramp, even an activated 1, 2, 3 one: absent", _state(unnamed, ramp), fx.State("absent"))
    check("and no ramp is looked up by shape", not any("QuoteLineGroup" in q for q in unnamed.queries), unnamed.queries)
    try:
        _state(FakeClient([_ramp_quote(), _ramp_order()]), ramp, Poll([], "timeout_empty"))
        check("a named ramp without assets fails", False)
    except RuntimeError:
        check("a named ramp without assets fails", True)


def test_output_is_flushed_before_the_ramp_builder_runs():
    import io
    events = []

    class Out(io.StringIO):
        def flush(self):
            events.append("flush")

    real_stdout, real_run, real_precheck = sys.stdout, fx.subprocess.run, fx.precheck
    sys.stdout = Out()
    fx.subprocess.run = lambda cmd, cwd=None: events.append("run") or type("R", (), {"returncode": 0})()
    fx.precheck = lambda client, fixture, account: (None, None)
    try:
        fx.build_fixture(FakeClient([]), None, ACCOUNT, fx.FIXTURES_BY_KEY["lab6-ramp"], "org")
    finally:
        sys.stdout, fx.subprocess.run, fx.precheck = real_stdout, real_run, real_precheck
    equal("the script's own lines are flushed before the builder writes", events[-2:], ["flush", "run"])


class _ArrivingAssets(FakeClient):
    """A client whose asset query sees the bundle root first and its components on a later read."""

    def __init__(self, answers, waves):
        super().__init__(answers)
        self.waves = list(waves)

    def query(self, soql):
        if "FROM Asset" in soql and self.waves:
            self.queries.append(soql)
            return self.waves.pop(0) if len(self.waves) > 1 else self.waves[0]
        return super().query(soql)


def test_post_build_check_waits_for_every_product():
    bundle = fx.FIXTURES_BY_KEY["lab5-bundle"]
    root = _assets("QB-COMPLETE")[1]
    every = _assets(*sorted(bundle.skus))[1]
    built = [("FROM Quote WHERE", [{"Id": "0Q0B"}]), ("FROM Order", [{"Id": "801B"}])]
    answers = []

    def build_it(client, ctx, account, fixture, org):
        answers[:] = built
    real_build, real_sleep = fx.build_fixture, fx.ASSET_RETRY_SECONDS
    fx.build_fixture, fx.ASSET_RETRY_SECONDS = build_it, 0
    try:
        fake = FakeLifecycle(Poll(["02i0"], "converged"))
        with _fake_modules(lifecycle=fake):
            note = fx.run_fixture(_ArrivingAssets(answers, [root, root, every]), None, ACCOUNT, bundle, "org")
        check("a fresh bundle whose components arrive after its root is reported built", note.startswith("built"), note)
        check("the post-build check reads again within the one deadline",
              len(fake.timeouts) > 1 and max(fake.timeouts) <= fx.POLL_TIMEOUT, fake.timeouts)
        # A rerun or dry run of a finished fixture reads quickly: a short deadline, then report what is missing.
        fake = FakeLifecycle(Poll(["02i0"], "converged"))
        with _fake_modules(lifecycle=fake):
            try:
                fx.fixture_state(_ArrivingAssets(list(built), [root]), bundle, "001A")
                check("a state read of a bundle with only its root fails", False)
            except RuntimeError as exc:
                check("a state read of a bundle with only its root fails", "QB-DB" in str(exc), str(exc))
        check("and polls once, so a rerun or dry run does not wait out the deadline", len(fake.timeouts) == 1,
              fake.timeouts)
    finally:
        fx.build_fixture, fx.ASSET_RETRY_SECONDS = real_build, real_sleep


def test_ramp_command_names_the_records():
    cmd = fx.ramp_command("python", "org", dt.date(2027, 1, 19))
    equal("the builder names the ramp's records after the fixture", cmd[cmd.index("--record-name") + 1],
          "WS-FIX-LAB6-RAMP")
    equal("builder opportunity name", bq.record_names("WS-FIX-LAB6-RAMP", "Infinitech"),
          ("WS-FIX-LAB6-RAMP Opportunity", "WS-FIX-LAB6-RAMP Quote"))
    equal("builder default names", bq.record_names("", "Infinitech"),
          ("New Opportunity for Infinitech", "New Quote For Infinitech"))


def test_a_build_counts_only_once_its_state_reads_done():
    """After any build, the rerun's own check decides: an exit code or a poll by account is not enough."""
    for key, answers in (("lab6-ramp", [_ramp_quote(), _ramp_order(), _assets("TEST-SUB")]),
                         ("lab6-renewal", [("FROM Quote WHERE", [{"Id": "0Q0A"}]), ("FROM Order", [{"Id": "801A"}]),
                                           _assets("QB-API-PROD")])):
        client = FakeClient([])
        built = []
        real = fx.build_fixture
        fx.build_fixture = lambda client, ctx, account, fixture, org: built.append(fixture.key)
        try:
            with _fake_lifecycle(Poll(["02iA"], "converged")):
                try:
                    note = fx.run_fixture(client, None, ACCOUNT, fx.FIXTURES_BY_KEY[key], "org")
                    check(f"{key}: a build that leaves no named, activated order fails", False, note)
                except RuntimeError as exc:
                    check(f"{key}: a build that leaves no named, activated order fails",
                          "not in place" in str(exc), str(exc))

                def build_it(client, ctx, account, fixture, org):
                    built.append(fixture.key)
                    client.answers[:] = answers
                fx.build_fixture = build_it
                note = fx.run_fixture(client, None, ACCOUNT, fx.FIXTURES_BY_KEY[key], "org")
        finally:
            fx.build_fixture = real
        check(f"{key}: a build whose state reads done reports it", note.startswith("built") and "asset(s)" in note, note)
        equal(f"{key}: each run built once", built, [key, key])


POSTED = {"InvoiceId": "3ttP", "Invoice": {"InvoiceNumber": "INV-2", "Status": "Posted"}}
DRAFT = {"InvoiceId": "3ttE", "Invoice": {"InvoiceNumber": "INV-1", "Status": "Draft"}}
SPLIT_DRAFT = {"InvoiceId": "3ttS", "Invoice": {"InvoiceNumber": "INV-3", "Status": "Split Draft"}}


def test_invoice_rerun_never_resubmits():
    evergreen = fx.FIXTURES_BY_KEY["lab6-evergreen"]

    def done(*invoice_lines):
        return FakeClient([("FROM Quote WHERE", [{"Id": "0Q0E"}]), ("FROM Order", [{"Id": "801E"}]),
                           _assets("TEST-SUB"), ("FROM InvoiceLine", list(invoice_lines))])

    fake = FakeLifecycle(Poll(["02iE"], "converged"))
    with _fake_modules(lifecycle=fake):
        note = fx.run_fixture(done(DRAFT), None, ACCOUNT, evergreen, "org")
        missing = fx.run_fixture(done(), None, ACCOUNT, evergreen, "org")
        posted = fx.run_fixture(done(POSTED), None, ACCOUNT, evergreen, "org")
        either = fx.run_fixture(done(POSTED, DRAFT), None, ACCOUNT, evergreen, "org")
        split = fx.run_fixture(done(SPLIT_DRAFT), None, ACCOUNT, evergreen, "org")
    check("a rerun reports the existing draft", "draft invoice INV-1" in note, note)
    check("a rerun whose only invoice was posted is unfinished", posted.startswith("SKIPPED"), posted)
    check("and says what it found and that a Draft is made by hand",
          "INV-2" in posted and "Posted" in posted and "by hand" in posted, posted)
    check("a Draft among the order's invoices is the fixture's", "draft invoice INV-1" in either, either)
    check("a Split Draft counts as a Draft", "draft invoice INV-3" in split, split)
    check("the note gives the invoice's status", "draft invoice INV-1 (Draft)" in note, note)
    with _fake_modules(lifecycle=fake):
        unnumbered = fx.run_fixture(done({"InvoiceId": "3ttN", "Invoice": {"InvoiceNumber": None, "Status": "Draft"}}),
                                    None, ACCOUNT, evergreen, "org")
    check("a Draft with no number yet says so, not its id",
          "draft invoice with no number yet (Draft)" in unnumbered and "3ttN" not in unnumbered, unnumbered)
    check("a rerun with no invoice visible is unfinished, for manual recovery", missing.startswith("SKIPPED"), missing)
    equal("a rerun never submits a draft request", fake.generated, [])
    equal("and never rewrites an invoice's description", fake.tagged, [])
    first = FakeLifecycle(Poll(["02iE"], "converged"))
    with _fake_modules(lifecycle=first):
        fx.draft_invoice(FakeClient([]), evergreen, "801E")
    equal("the activating run sends one draft request", first.generated, [["0bsE"]])
    equal("with no transport retry, since the request has no idempotency key",
          first.generate_kwargs, [{"retry": False}])


def _main_runner():
    import io
    import types
    from contextlib import redirect_stdout
    resolved, built = [], []
    account = types.SimpleNamespace(id="001A", currency_iso_code="USD", is_billing_ready=True)
    discovery = types.SimpleNamespace(
        discover=lambda client, account_name=None: types.SimpleNamespace(opportunity_stage="Prospecting"),
        resolve_account=lambda client, name: account,
        resolve_product=lambda client, sku, selling_model=None, currency=None: resolved.append((sku, selling_model))
        or types.SimpleNamespace(needs_end_date=False, default_term=None),
    )
    models = types.SimpleNamespace(LineItem=lambda **kw: kw)
    lifecycle = FakeLifecycle(Poll(["02iA"], "converged"))
    output = []

    def run(answers, only, dry=True, poll=None, org="o"):
        auth = types.SimpleNamespace(SfRestClient=types.SimpleNamespace(from_alias=lambda org: FakeClient(answers)))
        lifecycle.poll = poll or Poll(["02iA"], "converged")
        out = io.StringIO()
        real = fx.build_fixture
        fx.build_fixture = lambda client, ctx, acct, fixture, org: built.append(fixture.key)
        try:
            with _fake_modules(discovery=discovery, auth=auth, models=models, lifecycle=lifecycle), \
                    redirect_stdout(out):
                code = fx.main(["--org", org, "--only", only] + (["--dry-run"] if dry else []))
        finally:
            fx.build_fixture = real
        output[:] = [out.getvalue()]
        return code

    return run, output, resolved, built, lifecycle


def test_dry_run_counts_unfinished_and_resolves_the_ramp():
    run, output, resolved, built, lifecycle = _main_runner()
    equal("a dry run with a partial fixture exits 1",
          run([("FROM Quote WHERE", [{"Id": "0Q0A"}])], "lab6-renewal"), 1)
    equal("a dry run with absent fixtures exits 0", run([], "lab6-renewal,lab6-ramp"), 0)
    check("and its summary counts them as to be built, not ok",
          "0 of 2 fixture(s) in place, 2 would be built" in output[0], output[0].splitlines()[-1:])
    check("and resolves the ramp's TEST-SUB Term Annual entry", ("TEST-SUB", "Term Annual") in resolved, resolved)
    equal("a dry run with a partial ramp exits 1", run([("FROM Opportunity", [{"Id": "006R"}])], "lab6-ramp"), 1)
    evergreen = [("FROM Quote WHERE", [{"Id": "0Q0E"}]), ("FROM Order", [{"Id": "801E"}]), _assets("TEST-SUB")]
    equal("a dry run with the evergreen order but no invoice exits 1", run(evergreen, "lab6-evergreen"), 1)
    check("and says no invoice has its schedules", "no invoice" in output[0], output[0])
    equal("a dry run with the evergreen order and its Draft exits 0",
          run(evergreen + [("FROM InvoiceLine", [DRAFT])], "lab6-evergreen"), 0)
    check("and names the invoice", "INV-1" in output[0], output[0])
    equal("a dry run whose evergreen invoice was posted exits 1",
          run(evergreen + [("FROM InvoiceLine", [POSTED])], "lab6-evergreen"), 1)
    check("and names the posted invoice", "INV-2" in output[0] and "Posted" in output[0], output[0])
    equal("the dry run sends no draft request", lifecycle.generated, [])
    equal("and builds nothing", built, [])


def test_the_plan_does_not_print_the_callers_org():
    """The ``would run:`` line gets pasted, so it holds the placeholder and not the alias or username."""
    run, output, *_ = _main_runner()
    org = "jane.doe@example.com"
    run([], "lab6-ramp", org=org)
    lines = [line for line in output[0].splitlines() if "would run:" in line]
    command = fx.ramp_command("python", "<sf_alias_or_username>", dt.date.today())[1:]
    equal("the plan suggests the ramp command with the placeholder", lines, ["   would run: " + " ".join(command)])
    check("and the org is nowhere in the plan", org not in output[0], output[0])
    import io
    from contextlib import redirect_stdout
    # The command the write run really starts gets the caller's org.
    started = []
    real_run, real_precheck = fx.subprocess.run, fx.precheck
    fx.subprocess.run = lambda cmd, cwd=None: started.append(cmd) or type("R", (), {"returncode": 0})()
    fx.precheck = lambda client, fixture, account: (None, None)
    try:
        with redirect_stdout(io.StringIO()):
            fx.build_fixture(None, None, None, fx.FIXTURES_BY_KEY["lab6-ramp"], org)
    finally:
        fx.subprocess.run, fx.precheck = real_run, real_precheck
    # Read from the argv itself: comparing with ramp_command would pass whatever that puts there.
    equal("the real build is started for the caller's org",
          [cmd[cmd.index("--target-org") + 1] for cmd in started], [org])


def test_post_build_timeout_names_the_missing_products():
    """A read cut short by the deadline still names the products the last settled read lacked."""
    bundle = fx.FIXTURES_BY_KEY["lab5-bundle"]

    class Lifecycle(FakeLifecycle):
        def poll_assets(self, client, order_id, timeout=None):
            self.timeouts.append(timeout)
            return Poll(["02i0"], "converged") if len(self.timeouts) == 1 else Poll([], "timeout_empty")

    real_retry, real_timeout = fx.ASSET_RETRY_SECONDS, fx.POLL_TIMEOUT
    fx.ASSET_RETRY_SECONDS, fx.POLL_TIMEOUT = 0, 1
    try:
        with _fake_modules(lifecycle=Lifecycle(None)):
            fx.order_assets(_ArrivingAssets([], [_assets("QB-COMPLETE")[1]]), "801B", bundle.skus, wait=True)
        check("a post-build read cut short raises", False)
    except RuntimeError as exc:
        check("a post-build read cut short names the missing products", "QB-DB" in str(exc), str(exc))
    finally:
        fx.ASSET_RETRY_SECONDS, fx.POLL_TIMEOUT = real_retry, real_timeout


def test_dry_run_buckets_sum_to_the_selection():
    """Each fixture lands in exactly one bucket, and a bundle the write run would stop on before
    building (a missing component) is failed, not 'would be built'."""
    import re
    run, output, resolved, built, lifecycle = _main_runner()

    def buckets():
        line = output[0].strip().splitlines()[-1]
        m = re.match(r"(-?\d+) of (\d+) fixture\(s\) in place, (-?\d+) would be built", line)
        unfinished = re.search(r"(\d+) unfinished", line)
        failed = re.search(r"(\d+) failed", line)
        return (int(m.group(1)), int(m.group(3)), int(unfinished.group(1)) if unfinished else 0,
                int(failed.group(1)) if failed else 0), int(m.group(2)), line

    lifecycle.missing_component = "QB-DB"
    code = run([], "lab5-bundle,lab6-renewal")
    lifecycle.missing_component = None
    counts, total, line = buckets()
    equal("a bundle with a missing component fails the dry run", code, 1)
    equal("and is counted failed while the plain fixture would be built", counts, (0, 1, 0, 1))
    check("the buckets sum to the selection", sum(counts) == total and min(counts) >= 0, line)
    cases = ([], [("FROM Quote WHERE", [{"Id": "0Q0A"}])],
             [("FROM Quote WHERE", [{"Id": "0Q0A"}]), ("FROM Order", [{"Id": "801A"}]), _assets("QB-API-PROD")])
    for answers in cases:
        run(list(answers), "lab6-renewal,lab6-cancel,lab6-ramp")
        counts, total, line = buckets()
        check(f"buckets sum to the selection ({line})", sum(counts) == total == 3 and min(counts) >= 0, line)


def test_dry_run_agrees_with_a_write_rerun():
    """One state function decides both: for every fixture kind and state, the dry run reports
    what a write run would, and a write run builds only an absent fixture."""
    run, output, resolved, built, lifecycle = _main_runner()
    quote = lambda q: ("FROM Quote WHERE", [{"Id": q}])  # noqa: E731
    order = lambda o: ("FROM Order", [{"Id": o}])  # noqa: E731
    future = ("FROM Asset", [{"Id": "02iC", "CurrentQuantity": 0.0, "Product2": {"StockKeepingUnit": "QB-API"}}])
    cases = [
        ("lab6-renewal", [], "absent"),
        ("lab6-renewal", [("FROM Opportunity", [{"Id": "006A"}])], "unfinished"),
        ("lab6-renewal", [quote("0Q0A")], "unfinished"),
        ("lab6-renewal", [quote("0Q0A"), order("801A"), _assets("QB-API-PROD")], "done"),
        ("lab6-cancel", [quote("0Q0C"), order("801C"), future], "done"),
        ("lab5-bundle", [quote("0Q0B"), order("801B"), _assets("QB-COMPLETE")], "failed"),
        ("lab5-bundle", [quote("0Q0B"), order("801B"), _assets(*sorted(fx.FIXTURES_BY_KEY["lab5-bundle"].skus))], "done"),
        ("lab6-evergreen", [quote("0Q0E"), order("801E"), _assets("TEST-SUB")], "unfinished"),
        ("lab6-evergreen", [quote("0Q0E"), order("801E"), _assets("TEST-SUB"), ("FROM InvoiceLine", [POSTED])], "unfinished"),
        ("lab6-evergreen", [quote("0Q0E"), order("801E"), _assets("TEST-SUB"), ("FROM InvoiceLine", [DRAFT])], "done"),
        ("lab6-ramp", [], "absent"),
        ("lab6-ramp", [("FROM QuoteLineGroup", [{"QuoteId": "0Q0L"}]), _ramp_order("801L")], "absent"),
        ("lab6-ramp", [_ramp_quote()], "unfinished"),
        ("lab6-ramp", [_ramp_quote(), _ramp_order(quantities=(1, 1))], "unfinished"),
        ("lab6-ramp", [_ramp_quote(), _ramp_order()], "failed"),
        ("lab6-ramp", [_ramp_quote(), _ramp_order(), _assets("TEST-SUB")], "done"),
    ]
    dry_words = {"absent": "state: absent", "unfinished": "state: unfinished", "done": "state: done", "failed": "FAILED"}
    write_words = {"unfinished": "SKIPPED", "done": "already in place", "failed": "FAILED"}
    for key, answers, kind in cases:
        label = f"{key} {kind} ({', '.join(a[0] for a in answers) or 'nothing'})"
        before = len(built)
        dry = run(list(answers), key)
        check(f"{label}: the dry run reports it", dry_words[kind] in output[0], output[0])
        write = run(list(answers), key, dry=False)
        if kind == "absent":
            equal(f"{label}: the dry run exits 0", dry, 0)
            equal(f"{label}: and the write run builds it", built[before:], [key])
            continue
        equal(f"{label}: the dry run exits as the write run does", dry, write)
        check(f"{label}: and the write run reports it", write_words[kind] in output[0], output[0])
        equal(f"{label}: and builds nothing", built[before:], [])
    equal("no run sent a draft request", lifecycle.generated, [])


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
    builder = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "skills", "usage-consumption",
                           "scripts", "build_quote_to_asset.py")
    assert os.path.isfile(builder), builder
    equal("the ramp command runs the skill's builder",
          os.path.realpath(fx.ramp_command("python", "org", dt.date(2027, 1, 1))[1]), os.path.realpath(builder))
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
    # The Lab 3 approval workflow deploys only with approvals (prepare_approvals), and its quotes
    # use the qb products. Read as text: this suite stays PyYAML-free.
    with open(os.path.join(_ROOT, "cumulusci.yml")) as fh:
        text = fh.read()
    flow = text[text.index("\n  prepare_partner_workshop:\n"):]
    flow = flow[:flow.index("\n\n  ", 1)]
    step = flow[flow.index("task: assign_approver_group_members"):]
    when = step[step.index("when:"):].splitlines()[0]
    for flag in ("qb", "approvals"):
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
