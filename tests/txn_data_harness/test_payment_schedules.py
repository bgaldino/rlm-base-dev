"""``cli invoice-run``, ``cli payment-schedule`` and the ``payment_schedule`` check
(todo 523), offline.

Shapes follow the 2026-11-28 measurements on 264 (Line Level, no payment gateway):
the invoice-scheduler POST answers ``{"billingBatchScheduler": {"id"}}``; a Once,
run-now scheduler starts on the next minute and its InvoiceBatchRun names the
invoices it made; a payment schedule is a plain sObject insert, refused for an invoice
that already has a Draft or Open one. Rollups: ``TotalPaymentScheduleItemAmount`` =
the items' RequestedAmount, Canceled ones out; ``TotalCanceledAmount`` = the Canceled
ones'; ``AvailableRequestedAmount = TotalRequestedAmount - item amount``;
``RemainingAmountToBeProcessed = item amount - TotalProcessedAmount``.
"""

from __future__ import annotations

import pytest

from scripts.txn_data_harness import cli, lifecycle
from scripts.txn_data_harness.auth import SfApiError
from scripts.txn_data_harness.lifecycle import SettlementError
from scripts.txn_data_harness.verify import fetch_records, run_checks

from .test_credit_memo import FakeOrg
from .test_verify_billing import RecordedClient

ACCOUNT = "001ACCT000000001AA"
OTHER = "001ACCT000000002AA"
INVOICE = "3tt000000000001AAA"
SCHEDULER = "5BS000000000001AAA"
RUN = "5IR000000000001AAA"
SCHEDULE = "5PS000000000001GAA"
ITEM = "5SI000000000001GAA"
SCHEDULER_PATH = "/services/data/v68.0/commerce/invoicing/invoice-schedulers"


# --------------------------------------------------------------------------- lifecycle

def test_an_invoice_run_is_a_once_run_now_scheduler_filtered_to_the_account():
    org = FakeOrg(posts=[{"billingBatchScheduler": {"id": SCHEDULER}}])
    assert lifecycle.start_invoice_run(org, "TDH IR-1", ACCOUNT, "2026-12-01",
                                       "2026-11-28", posted=True) == SCHEDULER
    path, body = org.posts[0]
    assert path == SCHEDULER_PATH
    assert body == {
        "schedulerName": "TDH IR-1", "status": "Active", "invoiceStatus": "Posted",
        "frequencyCadence": "Once",
        "frequencyCadenceOptions": {"shouldStartRunImmediately": True},
        "targetDate": "2026-12-01", "invoiceDate": "2026-11-28",
        "filterCriteria": [{"objectName": "BillingSchedule", "fieldName": "BillingAccount",
                            "operation": "Equals", "value": ACCOUNT,
                            "criteriaSequence": 1}]}


def test_a_draft_run_asks_for_draft_invoices():
    org = FakeOrg(posts=[{"billingBatchScheduler": {"id": SCHEDULER}}])
    lifecycle.start_invoice_run(org, "n", ACCOUNT, "2026-12-01", "2026-11-28", posted=False)
    assert org.posts[0][1]["invoiceStatus"] == "Draft"


def test_a_refused_scheduler_create_raises_with_the_platform_message():
    body = '[{"errorCode":"INVALID_INPUT","message":"Specify the required field(s): targetDate"}]'
    org = FakeOrg(posts=[SfApiError(400, body, "POST", SCHEDULER_PATH)])
    with pytest.raises(SettlementError, match="create refused: .*targetDate"):
        lifecycle.start_invoice_run(org, "n", ACCOUNT, "2026-12-01", "2026-11-28", False)


def test_a_scheduler_answer_without_an_id_raises():
    with pytest.raises(SettlementError, match="scheduler create answered"):
        lifecycle.start_invoice_run(FakeOrg(posts=[{}]), "n", ACCOUNT, "d", "d", False)


def test_candidates_leave_out_zero_amount_schedules():
    org = FakeOrg()
    lifecycle.invoice_run_candidates(org, ACCOUNT, "2026-11-28")
    soql = org.queries[0]
    assert f"BillingAccountId = '{ACCOUNT}'" in soql
    assert "NextBillingDate <= 2026-11-28" in soql and "BillingPeriodAmount > 0" in soql


def test_candidates_leave_out_schedules_a_draft_invoice_holds():
    # Measured: a second run while a Draft held the period picked nothing, and the
    # schedule's NextBillingDate had not moved; a scheduler can't be deleted.
    org = FakeOrg()
    lifecycle.invoice_run_candidates(org, ACCOUNT, "2026-11-28")
    assert ("Id NOT IN (SELECT BillingScheduleId FROM InvoiceLine WHERE "
            "Invoice.Status = 'Draft')") in org.queries[0]


def test_wait_returns_the_run_once_it_is_done(monkeypatch):
    monkeypatch.setattr(lifecycle.time, "sleep", lambda s: None)
    answers = iter([[], [{"Id": RUN, "Status": "Started"}],
                    [{"Id": RUN, "Status": "Completed"}]])
    org = FakeOrg(answers={"InvoiceBatchRun": lambda: next(answers)})
    assert lifecycle.wait_invoice_run(org, SCHEDULER)["Status"] == "Completed"
    assert len(org.queries) == 3


def test_wait_raises_when_the_run_is_not_done_in_time(monkeypatch):
    monkeypatch.setattr(lifecycle.time, "sleep", lambda s: None)
    org = FakeOrg(answers={"InvoiceBatchRun": []})
    with pytest.raises(SettlementError, match="not done within 0s .no run yet"):
        lifecycle.wait_invoice_run(org, SCHEDULER, timeout=0)


def test_a_payment_schedule_is_a_draft_record_for_the_invoice():
    org = FakeOrg(posts=[{"id": SCHEDULE, "success": True, "errors": []}])
    assert lifecycle.create_payment_schedule(org, INVOICE, ACCOUNT, 500.0, "PS-1",
                                             "USD") == SCHEDULE
    path, body = org.posts[0]
    assert path.endswith("/sobjects/PaymentSchedule")
    assert {k: body[k] for k in ("ReferenceEntityId", "TotalRequestedAmount", "Status",
                                 "DefaultPaymentAccountId", "CurrencyIsoCode")} == {
        "ReferenceEntityId": INVOICE, "TotalRequestedAmount": 500.0, "Status": "Draft",
        "DefaultPaymentAccountId": ACCOUNT, "CurrencyIsoCode": "USD"}


def test_a_payment_schedule_item_is_draft_with_a_target_date():
    org = FakeOrg(posts=[{"id": ITEM, "success": True, "errors": []}])
    assert lifecycle.create_payment_schedule_item(org, SCHEDULE, 500.0, "2026-12-28",
                                                  "PS-1") == ITEM
    path, body = org.posts[0]
    assert path.endswith("/sobjects/PaymentScheduleItem")
    assert {k: body[k] for k in ("PaymentScheduleId", "RequestedAmount", "Status",
                                 "TargetPaymentProcessingDate")} == {
        "PaymentScheduleId": SCHEDULE, "RequestedAmount": 500.0, "Status": "Draft",
        "TargetPaymentProcessingDate": "2026-12-28"}
    assert "CurrencyIsoCode" not in body


def test_an_invoices_schedules_are_the_named_one_or_one_that_references_it():
    org = FakeOrg()
    lifecycle.read_invoice_payment_schedules(org, {"Id": INVOICE, "PaymentScheduleId": SCHEDULE})
    assert (f"(Id = '{SCHEDULE}' OR ReferenceEntityId = '{INVOICE}')" in org.queries[0]
            and "Status IN ('Draft', 'Open')" in org.queries[0])


# --------------------------------------------------------------------------- verify

def _schedule(**over):
    row = {"Id": SCHEDULE, "Status": "Draft", "TotalRequestedAmount": 1100.0,
           "TotalPaymentScheduleItemAmount": 1100.0, "TotalCanceledAmount": None,
           "AvailableRequestedAmount": 0.0, "TotalProcessedAmount": 0.0,
           "RemainingAmountToBeProcessed": 1100.0}
    return {**row, **over}


def _item(**over):
    row = {"Id": ITEM, "PaymentScheduleId": SCHEDULE, "Status": "Draft",
           "RequestedAmount": 1100.0, "PaymentId": None}
    return {**row, **over}


def _check(schedule, items):
    client = RecordedClient({"PaymentSchedule": [schedule], "PaymentScheduleItem": items})
    report = run_checks(fetch_records(client, [], payment_schedule_ids=[SCHEDULE]))
    assert client.writes == []
    return report, next(r for r in report["checks"] if r["check"] == "payment_schedule")


def test_a_draft_schedule_with_its_item_passes():
    report, result = _check(_schedule(), [_item()])
    assert result["status"] == "pass" and report["ok"] and report["checked"] == 1
    assert report["payment_schedule_ids"] == [SCHEDULE]


def test_a_canceled_schedule_counts_its_canceled_item_out():
    # Measured: canceling the item moved 1100 to TotalCanceledAmount and freed it.
    report, result = _check(
        _schedule(Status="Canceled", TotalPaymentScheduleItemAmount=0.0,
                  TotalCanceledAmount=1100.0, AvailableRequestedAmount=1100.0,
                  RemainingAmountToBeProcessed=0.0),
        [_item(Status="Canceled")])
    assert result["status"] == "pass", result["detail"]


def test_a_schedule_with_no_items_passes():
    # Measured: a new schedule reads a null item amount and 0 to process.
    _, result = _check(_schedule(TotalPaymentScheduleItemAmount=None,
                                 AvailableRequestedAmount=1100.0,
                                 RemainingAmountToBeProcessed=0.0), [])
    assert result["status"] == "pass", result["detail"]


@pytest.mark.parametrize("over, text", [
    ({"TotalPaymentScheduleItemAmount": 1000.0}, "TotalPaymentScheduleItemAmount 1000.0 != items 1100.0"),
    ({"AvailableRequestedAmount": 100.0}, "AvailableRequestedAmount 100.0 !="),
    ({"RemainingAmountToBeProcessed": 0.0}, "RemainingAmountToBeProcessed 0.0 !="),
    ({"TotalCanceledAmount": 5.0}, "TotalCanceledAmount 5.0 != Canceled items 0"),
    ({"TotalRequestedAmount": 1000.0, "AvailableRequestedAmount": -100.0},
     "items 1100.0 exceed TotalRequestedAmount 1000.0"),
])
def test_a_rollup_that_does_not_match_its_items_fails(over, text):
    report, result = _check(_schedule(**over), [_item()])
    assert result["status"] == "fail" and not report["ok"]
    assert text in result["detail"]


@pytest.mark.parametrize("schedule, item, text", [
    ({"Status": "Completed"}, {}, "Status Completed; only Draft, Open, Canceled"),
    ({"Status": "Open"}, {"Status": "Ready for Processing"},
     "Status Ready for Processing; only Draft and Canceled"),
    ({}, {"PaymentId": "0aQ000000000001EAA"}, "names payment"),
])
def test_what_no_run_measured_skips(schedule, item, text):
    report, result = _check(_schedule(**schedule), [_item(**item)])
    assert result["status"] == "skip" and text in result["detail"]
    assert report["ok"] and report["skipped"] == 1


def test_verify_reads_no_schedule_unless_asked():
    client = RecordedClient({"Payment": [{"Id": "0aQ000000000001EAA", "Status": "Canceled",
                                          "Amount": 1.0, "NetApplied": 0.0, "Balance": 1.0,
                                          "NetRefundApplied": 0.0,
                                          "NetPaymentCreditApplied": 0.0}]})
    records = fetch_records(client, [], ["0aQ000000000001EAA"])
    assert records["PaymentSchedule"] == [] and records["PaymentScheduleItem"] == []
    assert not any("PaymentSchedule" in q for q in client.queries)


# --------------------------------------------------------------------------- cli

PASS = {"ok": True, "checked": 1, "skipped": 0, "level": None, "level_source": "x",
        "failed_checks": [], "checks": [
            {"check": "payment_schedule", "subject": SCHEDULE, "status": "pass",
             "detail": ""},
            {"check": "invoice_balance", "subject": INVOICE, "status": "pass",
             "detail": ""}]}


class CliOrg:
    """The calls the two commands make, with what each returned."""

    def __init__(self, monkeypatch, *, candidates=None, run=None, invoices=None,
                 invoice=None, existing=(), report=None, fail=None):
        self.calls: list[tuple] = []
        self.candidates = [{"Id": "44b1", "BillingScheduleNumber": "BS-1",
                            "NextBillingDate": "2026-11-01", "BillingPeriodAmount": 1000.0}
                           ] if candidates is None else candidates
        self.run = {"Id": RUN, "Status": "Completed", "TotalFilteredBillingSchedules": 1,
                    "TotalInvoicesGenerated": 1, "TotalPostedInvoices": 0,
                    "TotalDraftInvoices": 1, **(run or {})}
        self.invoices = ([{"Id": INVOICE, "Status": "Draft", "BillingAccountId": ACCOUNT,
                           "TotalAmountWithTax": 1100.0, "Balance": 1100.0}]
                         if invoices is None else invoices)
        self.invoice = {"Id": INVOICE, "Status": "Posted", "Balance": 1100.0,
                        "BillingAccountId": ACCOUNT, "DueDate": "2026-12-28",
                        "PaymentScheduleId": None, "CurrencyIsoCode": "USD",
                        **(invoice or {})}
        self.existing = list(existing)
        self.report = report or PASS
        self.fail = fail or {}

        def call(name, result=None):
            def fn(*args, **kwargs):
                self.calls.append((name,) + args[1:] + tuple(sorted(kwargs.items())))
                if name in self.fail:
                    raise self.fail[name]
                return result() if callable(result) else result
            return fn

        m = monkeypatch
        m.setattr(cli.SfRestClient, "from_alias", classmethod(lambda c, *a, **k: self))
        m.setattr(lifecycle, "resolve_account_id", call("account", ACCOUNT))
        m.setattr(lifecycle, "invoice_run_candidates", call("candidates", lambda: self.candidates))
        m.setattr(lifecycle, "start_invoice_run", call("start", SCHEDULER))
        m.setattr(lifecycle, "wait_invoice_run", call("wait", lambda: self.run))
        m.setattr(lifecycle, "read_run_invoices", call("invoices", lambda: self.invoices))
        m.setattr(lifecycle, "fetch_with_currency", call("read", lambda: self.invoice))
        m.setattr(lifecycle, "currency_decimal_places", lambda *a: 2)
        m.setattr(lifecycle, "read_invoice_payment_schedules",
                  call("existing", lambda: self.existing))
        m.setattr(lifecycle, "create_payment_schedule", call("schedule", SCHEDULE))
        m.setattr(lifecycle, "create_payment_schedule_item", call("item", ITEM))
        m.setattr(cli.billing_verify, "fetch_records", call("fetch", {}))
        m.setattr(cli.billing_verify, "run_checks", lambda records, *a: self.report)
        m.setattr(cli.billing_verify, "render_text", lambda report: "RESULT: stub")

    def names(self):
        return [c[0] for c in self.calls]

    def first(self, name):
        return next(c for c in self.calls if c[0] == name)


def _invoice_run(*extra):
    return cli.main(["invoice-run", "--target-org", "fake", "--account", "Infinitech", *extra])


def test_a_draft_run_lists_its_invoices_and_passes_without_balance_checks(monkeypatch,
                                                                         capsys):
    org = CliOrg(monkeypatch)
    assert _invoice_run("--target-date", "2026-11-28") == 0
    assert org.names() == ["account", "candidates", "start", "wait", "invoices"]
    start = org.first("start")
    assert start[2:4] == (ACCOUNT, "2026-11-28") and start[1].startswith("TDH IR-")
    assert start[5] is False
    out = capsys.readouterr().out
    assert f"INVOICE: {INVOICE} Draft" in out
    assert "Draft invoices are not balance-checked" in out


def test_a_posted_run_verifies_its_invoices(monkeypatch, capsys):
    org = CliOrg(monkeypatch, run={"TotalPostedInvoices": 1, "TotalDraftInvoices": 0},
                 invoices=[{"Id": INVOICE, "Status": "Posted", "BillingAccountId": ACCOUNT}])
    assert _invoice_run("--post") == 0
    assert org.first("start")[5] is True
    assert org.first("fetch")[1] == [INVOICE]
    assert "INVOICE-RUN: pass" in capsys.readouterr().out


def test_nothing_to_invoice_creates_no_scheduler(monkeypatch, capsys):
    org = CliOrg(monkeypatch, candidates=[])
    assert _invoice_run() == 2
    assert "start" not in org.names()
    assert "no scheduler was created" in capsys.readouterr().err


def test_a_refused_create_is_exit_2(monkeypatch, capsys):
    CliOrg(monkeypatch, fail={"start": SettlementError("invoice-run", "create refused: x")})
    assert _invoice_run() == 2
    assert "create refused" in capsys.readouterr().err


def test_a_lost_create_answer_names_the_scheduler_to_look_for(monkeypatch, capsys):
    CliOrg(monkeypatch, fail={"start": TimeoutError("read timed out")})
    assert _invoice_run() == 2
    assert "look for a billing batch scheduler named 'TDH IR-" in capsys.readouterr().err


def test_a_run_that_invoiced_nothing_passes(monkeypatch, capsys):
    CliOrg(monkeypatch, run={"TotalInvoicesGenerated": 0, "TotalDraftInvoices": 0},
           invoices=[])
    assert _invoice_run() == 0
    assert "invoiced nothing" in capsys.readouterr().out


@pytest.mark.parametrize("run, invoices, text", [
    ({"Status": "Failed"}, None, f"run {RUN} is Failed"),
    ({"TotalInvoicesFailed": 1}, None, "TotalInvoicesFailed 1"),
    ({"TotalInvoicesGenerated": 2}, None, "TotalInvoicesGenerated 2 but 1 invoice(s)"),
    ({}, [{"Id": INVOICE, "Status": "Draft", "BillingAccountId": OTHER}],
     "outside the scope"),
    ({}, [{"Id": INVOICE, "Status": "Posted", "BillingAccountId": ACCOUNT}],
     "is Posted, not Draft"),
])
def test_a_run_that_does_not_match_its_invoices_fails(monkeypatch, capsys, run, invoices,
                                                      text):
    org = CliOrg(monkeypatch, run=run, invoices=invoices)
    assert _invoice_run() == 1
    assert "fetch" not in org.names()
    out = capsys.readouterr().out
    assert text in out and "INVOICE-RUN: fail" in out


def test_a_run_not_done_in_time_is_exit_1(monkeypatch, capsys):
    CliOrg(monkeypatch, fail={"wait": SettlementError("invoice-run", "not done within 300s")})
    assert _invoice_run() == 1
    assert "may still run" in capsys.readouterr().out


def _payment_schedule(*extra):
    return cli.main(["payment-schedule", "--target-org", "fake", "--invoice", INVOICE, *extra])


def test_creates_a_schedule_and_item_for_the_open_balance(monkeypatch, capsys):
    org = CliOrg(monkeypatch)
    assert _payment_schedule() == 0
    assert org.names() == ["read", "existing", "schedule", "item", "fetch"]
    schedule = org.first("schedule")
    assert schedule[1:4] == (INVOICE, ACCOUNT, 1100.0) and schedule[4].startswith("PS-")
    assert org.first("item")[1:4] == (SCHEDULE, 1100.0, "2026-12-28")
    assert ("payment_schedule_ids", [SCHEDULE]) in org.first("fetch")
    assert "PAYMENT-SCHEDULE: pass" in capsys.readouterr().out


def test_amount_and_date_shape_the_new_schedule(monkeypatch):
    org = CliOrg(monkeypatch)
    assert _payment_schedule("--amount", "500", "--date", "2026-12-01") == 0
    assert org.first("item")[1:4] == (SCHEDULE, 500.0, "2026-12-01")


def test_an_existing_schedule_is_reported_and_checked_not_duplicated(monkeypatch, capsys):
    org = CliOrg(monkeypatch, existing=[{"Id": SCHEDULE, "Status": "Draft",
                                         "TotalRequestedAmount": 1100.0}])
    assert _payment_schedule("--amount", "5") == 0
    assert "schedule" not in org.names() and "item" not in org.names()
    out = capsys.readouterr().out
    assert f"EXISTING: payment schedule {SCHEDULE}" in out
    assert "WARNING: --amount and --date apply only to a new schedule" in out


@pytest.mark.parametrize("invoice, extra, text", [
    ({"Status": "Draft"}, (), "is Draft, not Posted"),
    ({"Balance": 0.0}, (), "amount 0 must be above 0"),
    ({}, ("--amount", "2000"), "at most the invoice balance 1100.0"),
])
def test_refuses_before_any_write(monkeypatch, capsys, invoice, extra, text):
    org = CliOrg(monkeypatch, invoice=invoice)
    assert _payment_schedule(*extra) == 2
    assert "schedule" not in org.names()
    assert text in capsys.readouterr().err


def test_a_refused_schedule_create_writes_nothing_more(monkeypatch, capsys):
    body = ('[{"errorCode":"INVALID_FIELD_FOR_INSERT_UPDATE","message":"We can\'t create '
            'this Payment Schedule because its invoice is associated with another"}]')
    org = CliOrg(monkeypatch, fail={"schedule": SfApiError(400, body, "POST", "p")})
    assert _payment_schedule() == 2
    assert "item" not in org.names()
    assert "create refused" in capsys.readouterr().err


def test_a_failed_item_names_the_schedule(monkeypatch, capsys):
    CliOrg(monkeypatch, fail={"item": SettlementError("payment-schedule", "answered x")})
    assert _payment_schedule() == 1
    out = capsys.readouterr().out
    assert f"payment schedule {SCHEDULE} has no item" in out


def test_a_skipped_schedule_check_fails_the_command(monkeypatch, capsys):
    skipped = {**PASS, "checks": [{"check": "payment_schedule", "subject": SCHEDULE,
                                   "status": "skip", "detail": ""}]}
    CliOrg(monkeypatch, report=skipped)
    assert _payment_schedule() == 1
    assert "the schedule check did not run" in capsys.readouterr().out


def test_verify_takes_payment_schedule_ids(monkeypatch):
    org = CliOrg(monkeypatch)
    assert cli.main(["verify", "--target-org", "fake", "--payment-schedule-ids", SCHEDULE]) == 0
    assert org.first("fetch")[1:] == ([], [], [], [SCHEDULE])
