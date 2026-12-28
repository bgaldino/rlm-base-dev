"""``cli write-off``, its lifecycle calls, and the verify write-off check (todo 521),
offline.

Shapes follow the 2026-11-28 measurements on 264 (Line Level): the write-off action
answers HTTP 201 with ``result: [{invoiceId, success, requestIdentifier, errors}]``;
the platform then creates one credit memo (SourceAction WriteOffPostedInvoice,
ReferenceEntityId the invoice, Description the reason sent) for the open balance,
posts it, applies it to the open lines, and sets WriteOffStatus Completed and
WriteOffTotalChargeAmount to the amount.
"""

from __future__ import annotations

import pytest

from scripts.txn_data_harness import cli, lifecycle
from scripts.txn_data_harness import verify as verify_mod
from scripts.txn_data_harness.auth import SfApiError
from scripts.txn_data_harness.lifecycle import SettlementError

from .test_credit_memo import FakeOrg
from .test_verify_billing import _load, _row, _verify

ACCOUNT = "001ACCT000000001AA"
INVOICE = "3tt000000000002AAA"
MEMO = "50g000000000060AAA"
WRITE_OFF_PATH = "/services/data/v68.0/commerce/invoicing/invoices/actions/write-off"
ACCEPTED = {"result": [{"errors": None, "invoiceId": INVOICE,
                        "requestIdentifier": "844af6e2", "success": True}]}
REFUSED = {"result": [{"errors": {"errorCode": "INVALID_API_INPUT", "errorMessage":
                                  "Specify the ID of an invoice with a positive balance"},
                       "invoiceId": INVOICE, "requestIdentifier": None, "success": False}]}


# --------------------------------------------------------------------------- lifecycle

def test_write_off_sends_one_invoice_with_reason_code_and_reason():
    org = FakeOrg(posts=[ACCEPTED])
    lifecycle.write_off_invoice(org, INVOICE, "Bad Debt", "WO-1 harness")
    assert org.posts == [(WRITE_OFF_PATH, {"invoices": [
        {"invoiceId": INVOICE, "reasonCode": "Bad Debt", "reason": "WO-1 harness"}]})]


def test_a_refused_write_off_raises_with_the_platform_message():
    with pytest.raises(SettlementError, match="refused: Specify the ID of an invoice"):
        lifecycle.write_off_invoice(FakeOrg(posts=[REFUSED]), INVOICE, "Bad Debt", "r")


@pytest.mark.parametrize("result", [{"result": []}, {}, None, {"result": [{}]}])
def test_an_answer_without_success_raises(result):
    with pytest.raises(SettlementError, match="answered"):
        lifecycle.write_off_invoice(FakeOrg(posts=[result]), INVOICE, "Bad Debt", "r")


@pytest.fixture
def no_sleep(monkeypatch):
    monkeypatch.setattr(lifecycle.time, "sleep", lambda s: None)


def _waiting(statuses):
    """A client whose invoice reads each WriteOffStatus in turn, then the last one."""
    seen = iter(statuses)
    last = {"value": None}

    def read():
        last["value"] = next(seen, last["value"])
        return [{"WriteOffStatus": last["value"]}]
    return FakeOrg({"FROM Invoice": read})


def test_wait_returns_the_memo_once_posted_applied_and_completed(no_sleep):
    memos = iter([None, {"Id": MEMO, "Status": "Pending", "Balance": 495},
                  {"Id": MEMO, "Status": "Posted", "Balance": 495},
                  {"Id": MEMO, "Status": "Posted", "Balance": 0}])
    org = _waiting(["InProgress", "InProgress", "InProgress", "Completed"])
    assert lifecycle.wait_write_off(org, INVOICE, lambda: next(memos))["Id"] == MEMO


def test_wait_fails_on_a_failed_write_off(no_sleep):
    with pytest.raises(SettlementError, match="WriteOffStatus Failed"):
        lifecycle.wait_write_off(_waiting(["Failed"]), INVOICE, lambda: None)


def test_wait_fails_on_a_failed_memo(no_sleep):
    with pytest.raises(SettlementError, match="credit memo in Error"):
        lifecycle.wait_write_off(_waiting(["InProgress"]), INVOICE,
                                 lambda: {"Id": MEMO, "Status": "Error"})


def test_wait_times_out_saying_what_it_saw(no_sleep, monkeypatch):
    clock = iter([0, 0, 500])
    monkeypatch.setattr(lifecycle.time, "monotonic", lambda: next(clock))
    with pytest.raises(SettlementError, match=r"within 180s \(credit memo Posted with "
                                              r"Balance 5, WriteOffStatus InProgress\)"):
        lifecycle.wait_write_off(_waiting(["InProgress"]), INVOICE,
                                 lambda: {"Id": MEMO, "Status": "Posted", "Balance": 5})


# --------------------------------------------------------------------------- cli

PASS_REPORT = {"ok": True, "checked": 4, "skipped": 0, "level": "line",
               "level_source": "records", "failed_checks": [],
               "checks": [{"check": "invoice_write_off", "subject": INVOICE,
                           "status": "pass", "detail": ""}]}


class CliOrg:
    """The calls ``cli write-off`` makes, with what each returned."""

    def __init__(self, monkeypatch, *, invoice=None, fail=None, report=None):
        self.calls: list[tuple] = []
        self.invoice = {"Id": INVOICE, "Status": "Posted", "BillingAccountId": ACCOUNT,
                        "Balance": 495.0, **(invoice or {})}
        self.report = report or PASS_REPORT
        self.fail = fail or {}

        def call(name, result=None):
            def fn(*args, **kwargs):
                self.calls.append((name,) + args[1:])
                if name in self.fail:
                    raise self.fail[name]
                return result(*args) if callable(result) else result
            return fn

        m = monkeypatch
        m.setattr(cli.SfRestClient, "from_alias", classmethod(lambda c, *a, **k: self))
        m.setattr(lifecycle, "fetch_invoice_header", call("header", lambda *a: self.invoice))
        m.setattr(lifecycle, "write_off_invoice", call("write_off"))
        m.setattr(lifecycle, "wait_write_off",
                  call("wait", {"Id": MEMO, "Status": "Posted", "Balance": 0,
                                "TotalAmountWithTax": 495.0}))
        m.setattr(cli.billing_verify, "fetch_records", call("fetch", {}))
        m.setattr(cli.billing_verify, "run_checks", lambda records: self.report)
        m.setattr(cli.billing_verify, "render_text", lambda report: "RESULT: stub")

    def names(self):
        return [c[0] for c in self.calls]


def _run(*extra):
    return cli.main(["write-off", "--target-org", "fake", "--invoice", INVOICE, *extra])


def test_writes_off_waits_and_verifies_the_invoice(monkeypatch, capsys):
    org = CliOrg(monkeypatch)
    assert _run() == 0
    out = capsys.readouterr().out
    assert org.names() == ["header", "write_off", "wait", "fetch"]
    write_off = next(c for c in org.calls if c[0] == "write_off")
    assert write_off[1:3] == (INVOICE, "Bad Debt")
    assert write_off[3].startswith("WO-") and write_off[3].endswith(
        " written off by the transaction data harness")
    assert next(c for c in org.calls if c[0] == "fetch")[1:] == ([INVOICE], None, [MEMO])
    assert f"WRITTEN OFF: credit memo {MEMO} (495.0) applied to invoice {INVOICE}" in out
    assert out.strip().endswith(f"WRITE-OFF: pass (invoice {INVOICE} written off by credit "
                                f"memo {MEMO})")


def test_reason_code_and_reason_are_passed_through(monkeypatch):
    org = CliOrg(monkeypatch)
    assert _run("--reason-code", "Concession", "--reason", "goodwill") == 0
    write_off = next(c for c in org.calls if c[0] == "write_off")
    assert write_off[2] == "Concession" and write_off[3].endswith(" goodwill")


@pytest.mark.parametrize("invoice, text", [
    ({"Status": "Draft"}, "is Draft, not Posted"),
    ({"Balance": 0.0}, "has balance 0; there is nothing to write off"),
    ({"Balance": None}, "has balance 0; there is nothing to write off"),
    ({"Balance": -5.0}, "has balance -5.0; there is nothing to write off"),
])
def test_refuses_before_any_write(monkeypatch, capsys, invoice, text):
    org = CliOrg(monkeypatch, invoice=invoice)
    assert _run() == 2
    assert "write_off" not in org.names()
    assert text in capsys.readouterr().err


def test_a_platform_refusal_wrote_nothing(monkeypatch, capsys):
    org = CliOrg(monkeypatch, fail={"write_off": SettlementError(
        "write-off", "refused: an invalid reasonCode is specified")})
    assert _run() == 2
    assert org.names()[-1] == "write_off"
    err = capsys.readouterr().err
    assert "invalid reasonCode" in err and "look on account" not in err


def test_a_call_with_no_answer_names_the_description_to_look_for(monkeypatch, capsys):
    CliOrg(monkeypatch, fail={"write_off": SfApiError("POST", "x", 500, "boom")})
    assert _run() == 2
    assert f"look on account {ACCOUNT} for a credit memo described 'WO-" in (
        capsys.readouterr().err)


def test_a_write_off_that_does_not_complete_fails(monkeypatch, capsys):
    org = CliOrg(monkeypatch, fail={"wait": SettlementError("write-off",
                                                            "WriteOffStatus Failed")})
    assert _run() == 1
    out = capsys.readouterr().out
    assert "fetch" not in org.names()
    assert "WriteOffStatus Failed" in out and "a credit memo described 'WO-" in out
    assert out.strip().endswith(f"WRITE-OFF: fail (invoice {INVOICE})")


@pytest.mark.parametrize("report, reason", [
    ({**PASS_REPORT, "ok": False}, "a check failed"),
    ({**PASS_REPORT, "checks": [{"check": "invoice_write_off", "subject": INVOICE,
                                 "status": "skip", "detail": ""}]},
     "the write-off check did not run"),
])
def test_a_failed_or_skipped_write_off_check_fails(monkeypatch, capsys, report, reason):
    CliOrg(monkeypatch, report=report)
    assert _run() == 1
    assert capsys.readouterr().out.strip().endswith(f"{INVOICE}: {reason})")


def test_a_verify_that_cannot_report_is_an_error(monkeypatch, capsys):
    CliOrg(monkeypatch, fail={"fetch": verify_mod.VerifyError("unreadable")})
    assert _run() == 2
    assert f"invoice {INVOICE} was written off" in capsys.readouterr().err


# --------------------------------------------------------------------------- verify

def _written_off(data, *, charge=495, memo_total=495, applied=495, status="Completed",
                 tax=0, memos=1):
    """INV2 (one 495 line, unpaid) as measured after a write-off: one Posted write-off
    memo for the open balance applied to the line, WriteOffStatus Completed."""
    for n in range(memos):
        memo, line = f"50g00000000006{n}AAA", f"9yx00000000006{n}AAA"
        data["CreditMemo"].append({
            "Id": memo, "Status": "Posted", "TotalAmountWithTax": memo_total,
            "NetCreditsApplied": applied, "Balance": memo_total - applied,
            "NetRefundsApplied": 0, "SourceAction": "WriteOffPostedInvoice",
            "ReferenceEntityId": INVOICE})
        data["CreditMemoLine"].append({"Id": line, "CreditMemoId": memo})
        data["CreditMemoLineInvoiceLine"].append({
            "Id": f"4sG00000000006{n}EAA", "InvoiceLineId": "5TV000000000021GAA",
            "CreditMemoLineId": line, "Amount": applied, "Type": "Applied",
            "UnappliedStatus": "No", "RelatedCrMemoLineInvcLineId": None})
    credited = applied * memos
    _row(data, "InvoiceLine", "5TV000000000021GAA").update(
        NetCreditsApplied=credited, Balance=495 - credited)
    _row(data, "Invoice", INVOICE).update(
        NetCreditsApplied=credited, Balance=495 - credited, SettlementLevel="InvoiceLine",
        WriteOffStatus=status, WriteOffTotalChargeAmount=charge,
        WriteOffTotalTaxAmount=tax)
    return _verify(data, [INVOICE])


def _results(report):
    return {r["check"]: r for r in report["checks"]
            if r["subject"].split("/")[0] == INVOICE}


def test_a_written_off_invoice_is_checked_not_skipped():
    report = _written_off(_load("line_level.json"))
    assert report["ok"] is True and report["skipped"] == 0, report["failed_checks"]
    results = _results(report)
    assert results["invoice_write_off"]["detail"] == (
        f"WriteOffStatus Completed; 495 written off by credit memo {MEMO}, applied to "
        "this invoice")
    assert results["invoice_balance"]["detail"] == "0 = 495 - 495 - 0"
    memo = next(r for r in report["checks"] if r["subject"] == MEMO)
    assert memo["status"] == "pass"


def test_an_invoice_with_no_write_off_has_no_write_off_result():
    report = _verify(_load("line_level.json"), [INVOICE])
    assert "invoice_write_off" not in {r["check"] for r in report["checks"]}


@pytest.mark.parametrize("kwargs, text", [
    ({"charge": 400}, "WriteOffTotalChargeAmount 400 != credit memo"),
    ({"status": None, "charge": None}, "but WriteOffStatus null"),
    ({"memo_total": 500, "charge": 500}, f"credit memo {MEMO} rows on this invoice 495 "
                                         "!= its TotalAmountWithTax 500"),
])
def test_a_write_off_that_does_not_add_up_fails(kwargs, text):
    report = _written_off(_load("line_level.json"), **kwargs)
    assert report["failed_checks"] == ["invoice_write_off"]
    assert text in _results(report)["invoice_write_off"]["detail"]


def test_a_completed_write_off_without_its_memo_fails():
    data = _load("line_level.json")
    _row(data, "Invoice", INVOICE).update(WriteOffStatus="Completed")
    report = _verify(data, [INVOICE])
    assert report["failed_checks"] == ["invoice_write_off"]
    assert "no write-off credit memo was read" in _results(report)["invoice_write_off"][
        "detail"]


@pytest.mark.parametrize("kwargs, text", [
    ({"memos": 2, "applied": 247.5, "charge": 247.5, "memo_total": 247.5},
     "2 write-off credit memos"),
    ({"tax": 20}, "WriteOffTotalTaxAmount 20"),
    ({"status": "InProgress"}, "WriteOffStatus InProgress"),
])
def test_an_unmeasured_write_off_is_skipped(kwargs, text):
    report = _written_off(_load("line_level.json"), **kwargs)
    assert report["ok"] is True, report["failed_checks"]
    for check in ("invoice_balance", "invoice_write_off"):
        result = _results(report)[check]
        assert result["status"] == "skip" and text in result["detail"], check


def test_a_header_level_write_off_skips_only_the_write_off_check():
    # Header Level was not measured for a write-off (todo 524 measured the balances).
    data = _load("header_level.json")
    _row(data, "CreditMemo", "50g000000000001AAA").update(
        SourceAction="WriteOffPostedInvoice", ReferenceEntityId="3tt0000000000H1AAI")
    _row(data, "Invoice", "3tt0000000000H1AAI").update(
        WriteOffStatus="Completed", WriteOffTotalChargeAmount=100, WriteOffTotalTaxAmount=0)
    report = _verify(data, ["3tt0000000000H1AAI"])
    results = {r["check"]: r for r in report["checks"]
               if r["subject"] == "3tt0000000000H1AAI"}
    assert results["invoice_write_off"]["status"] == "skip"
    assert "measured at Line Level only" in results["invoice_write_off"]["detail"]
    assert results["invoice_balance"]["status"] == "pass"


def test_cli_verify_reports_the_write_off(monkeypatch, capsys):
    from .test_verify_billing import RecordedClient

    data = _load("line_level.json")
    _written_off(data)
    client = RecordedClient(data)
    monkeypatch.setattr(cli.SfRestClient, "from_alias",
                        classmethod(lambda cls, *a, **k: client))
    assert cli.main(["verify", "--target-org", "fake", "--invoice-ids", INVOICE]) == 0
    assert f"PASS invoice_write_off    {INVOICE}" in capsys.readouterr().out
