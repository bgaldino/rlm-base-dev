"""``cli refund``, its lifecycle calls, and the verify refund checks (todo 522), offline.

Shapes follow the 2026-11-28 measurements on 264 (Line Level), with no payment
gateway: an External, Processed ``Refund`` record is inserted (a Referenced one needs
``PaymentId``), the refund apply action answers ``{appliedDate, id}`` with a
``RefundLinePayment`` row, and a ``CreditMemoLineRefund`` row inserted on a Posted
memo's line moves the memo's ``NetRefundsApplied``. ``Payment.Balance = Amount -
NetApplied - NetRefundApplied``; ``CreditMemo.Balance = TotalAmountWithTax -
NetCreditsApplied - NetRefundsApplied``; ``Refund.Balance = Amount - NetApplied``.
"""

from __future__ import annotations

import pytest

from scripts.txn_data_harness import cli, lifecycle
from scripts.txn_data_harness import verify as verify_mod
from scripts.txn_data_harness.auth import SfApiError
from scripts.txn_data_harness.lifecycle import SettlementError

from .test_credit_memo import FakeOrg
from .test_verify_billing import RecordedClient, _load, _row, _verify

ACCOUNT = "001ACCT000000001AA"
PAYMENT = "0aQ000000000001EAA"   # line_level.json: applied to INV1
MEMO = "50g000000000011AAA"      # line_level.json: applied to INV3
MEMO_LINE = "9yx000000000001AAA"
REFUND = "0cb000000000001AAA"
APPLY_PATH = f"/services/data/v68.0/commerce/billing/refunds/{REFUND}/actions/apply"


# --------------------------------------------------------------------------- lifecycle

def test_a_referenced_refund_is_an_external_processed_record_on_the_payment():
    org = FakeOrg(posts=[{"id": REFUND, "success": True, "errors": []}])
    assert lifecycle.create_refund(org, ACCOUNT, 30.0, "RF-1", "USD", payment_id=PAYMENT) == REFUND
    path, body = org.posts[0]
    assert path.endswith("/sobjects/Refund")
    assert {k: body[k] for k in ("AccountId", "Amount", "Type", "ProcessingMode", "Status",
                                 "GatewayRefNumber", "PaymentId", "CurrencyIsoCode")} == {
        "AccountId": ACCOUNT, "Amount": 30.0, "Type": "Referenced",
        "ProcessingMode": "External", "Status": "Processed", "GatewayRefNumber": "RF-1",
        "PaymentId": PAYMENT, "CurrencyIsoCode": "USD"}


def test_an_unreferenced_refund_has_no_payment_or_currency_when_none_is_given():
    org = FakeOrg(posts=[{"id": REFUND, "success": True, "errors": []}])
    lifecycle.create_refund(org, ACCOUNT, 30.0, "RF-1")
    body = org.posts[0][1]
    assert body["Type"] == "NonReferenced"
    assert "PaymentId" not in body and "CurrencyIsoCode" not in body


def test_a_refund_create_without_an_id_raises():
    with pytest.raises(SettlementError, match="without an id"):
        lifecycle.create_refund(FakeOrg(posts=[{"success": True}]), ACCOUNT, 1.0, "RF-1")


def test_apply_to_payment_sends_the_payment_and_amount_and_returns_the_row():
    org = FakeOrg(posts=[{"appliedDate": "2026-11-28T13:03:49.000Z", "id": "0dR1"}])
    assert lifecycle.apply_refund_to_payment(org, REFUND, PAYMENT, 30.0) == "0dR1"
    path, body = org.posts[0]
    assert path == APPLY_PATH
    assert (body["appliedToId"], body["amount"]) == (PAYMENT, 30.0)


def test_a_refused_apply_raises_with_the_platform_message():
    body = ('[{"errorCode":"FIELD_INTEGRITY_EXCEPTION","message":"Amount can\'t be '
            'greater than payment balance: Payment Balance"}]')
    org = FakeOrg(posts=[SfApiError(400, body, "POST", APPLY_PATH)])
    with pytest.raises(SettlementError, match="apply refused: .*greater than payment balance"):
        lifecycle.apply_refund_to_payment(org, REFUND, PAYMENT, 50.0)


def test_an_apply_answer_without_an_id_raises():
    with pytest.raises(SettlementError, match="apply answered"):
        lifecycle.apply_refund_to_payment(FakeOrg(posts=[{}]), REFUND, PAYMENT, 1.0)


def test_a_memo_line_refund_is_an_applied_row():
    org = FakeOrg(posts=[{"id": "4sI1", "success": True, "errors": []}])
    assert lifecycle.apply_refund_to_memo_line(org, REFUND, MEMO_LINE, 20.0, "USD") == "4sI1"
    path, body = org.posts[0]
    assert path.endswith("/sobjects/CreditMemoLineRefund")
    assert {k: body[k] for k in ("CreditMemoLineId", "RefundId", "Amount", "Type",
                                 "UnappliedStatus", "CurrencyIsoCode")} == {
        "CreditMemoLineId": MEMO_LINE, "RefundId": REFUND, "Amount": 20.0,
        "Type": "Applied", "UnappliedStatus": "No", "CurrencyIsoCode": "USD"}


def test_fetch_with_currency_retries_without_it_only_when_the_column_is_missing():
    missing = SfApiError(400, "INVALID_FIELD No such column 'CurrencyIsoCode'", "GET", "q")
    calls = []

    class Org:
        def query(self, soql):
            calls.append(soql)
            if "CurrencyIsoCode" in soql:
                raise missing
            return [{"Id": PAYMENT}]
    assert lifecycle.fetch_with_currency(Org(), "Payment", "Id", PAYMENT) == {"Id": PAYMENT}
    assert len(calls) == 2


# --------------------------------------------------------------------------- cli

PASS_CHECKS = [{"check": "payment_balance", "subject": PAYMENT, "status": "pass", "detail": ""},
               {"check": "credit_memo_balance", "subject": MEMO, "status": "pass", "detail": ""},
               {"check": "refund_balance", "subject": REFUND, "status": "pass", "detail": ""}]
PASS_REPORT = {"ok": True, "checked": 2, "skipped": 0, "level": None,
               "level_source": "undetermined", "failed_checks": [], "checks": PASS_CHECKS}


class CliOrg:
    """The calls ``cli refund`` makes, with what each returned."""

    def __init__(self, monkeypatch, *, record=None, lines=None, level="line", fail=None,
                 report=None):
        self.calls: list[tuple] = []
        self.record = {"Id": PAYMENT, "Status": "Processed", "Balance": 74.25,
                       "AccountId": ACCOUNT, "BillingAccountId": ACCOUNT,
                       "CurrencyIsoCode": "USD", **(record or {})}
        self.lines = lines if lines is not None else [{"Id": MEMO_LINE, "Balance": 80.0}]
        self.report = report or PASS_REPORT
        self.fail = fail or {}

        def call(name, result=None):
            def fn(*args, **kwargs):
                self.calls.append((name,) + args[1:] + tuple(sorted(kwargs.items())))
                if name in self.fail:
                    raise self.fail[name]
                return result(*args) if callable(result) else result
            return fn

        m = monkeypatch
        m.setattr(cli.SfRestClient, "from_alias", classmethod(lambda c, *a, **k: self))
        m.setattr(lifecycle, "fetch_with_currency", call("read", lambda *a: self.record))
        m.setattr(lifecycle, "currency_decimal_places", lambda *a: 2)
        m.setattr(lifecycle, "read_application_level", call("level", (level, "billing_settings")))
        m.setattr(lifecycle, "refundable_memo_lines", call("lines", lambda *a: self.lines))
        m.setattr(lifecycle, "create_refund", call("create", REFUND))
        m.setattr(lifecycle, "apply_refund_to_payment", call("apply", "0dR1"))
        m.setattr(lifecycle, "apply_refund_to_memo_line", call("apply_line", "4sI1"))
        m.setattr(cli.billing_verify, "fetch_records", call("fetch", {}))
        m.setattr(cli.billing_verify, "run_checks", lambda records: self.report)
        m.setattr(cli.billing_verify, "render_text", lambda report: "RESULT: stub")

    def names(self):
        return [c[0] for c in self.calls]

    def first(self, name):
        return next(c for c in self.calls if c[0] == name)


def _run(*extra):
    return cli.main(["refund", "--target-org", "fake", *extra])


def test_refunds_a_payments_whole_balance_and_verifies(monkeypatch, capsys):
    org = CliOrg(monkeypatch)
    assert _run("--payment", PAYMENT) == 0
    assert org.names() == ["read", "create", "apply", "fetch"]
    create = org.first("create")
    assert create[1:4] == (ACCOUNT, 74.25, create[3]) and create[3].startswith("RF-")
    assert create[4] == "USD" and ("payment_id", PAYMENT) in create
    assert org.first("apply")[1:] == (REFUND, PAYMENT, 74.25)
    assert org.first("fetch")[1:] == ([], [PAYMENT], None)
    out = capsys.readouterr().out
    assert f"REFUND: {REFUND} (Referenced, External, 74.25)" in out
    assert out.strip().endswith(f"REFUND: pass (74.25 refunded from payment {PAYMENT} by "
                                f"refund {REFUND})")


def test_amount_refunds_part_of_the_balance(monkeypatch):
    org = CliOrg(monkeypatch)
    assert _run("--payment", PAYMENT, "--amount", "10") == 0
    assert org.first("apply")[3] == 10.0


@pytest.mark.parametrize("record, extra, text", [
    ({"Status": "Draft"}, (), "is Draft, not Processed"),
    ({"Balance": 0.0}, (), "amount 0 must be above 0"),
    ({"Balance": None}, (), "amount 0 must be above 0"),
    ({}, ("--amount", "80"), "amount 80.0 must be above 0 and at most the payment "
                             "balance 74.25"),
])
def test_refuses_before_any_write(monkeypatch, capsys, record, extra, text):
    org = CliOrg(monkeypatch, record=record)
    assert _run("--payment", PAYMENT, *extra) == 2
    assert "create" not in org.names()
    assert text in capsys.readouterr().err


def test_an_unreadable_record_writes_nothing(monkeypatch, capsys):
    org = CliOrg(monkeypatch)
    org.record = None
    assert _run("--payment", PAYMENT) == 2
    assert "not found or not readable" in capsys.readouterr().err


def test_payment_and_credit_memo_are_exclusive_and_one_is_required(capsys):
    with pytest.raises(SystemExit):
        cli.main(["refund", "--target-org", "fake"])
    with pytest.raises(SystemExit):
        cli.main(["refund", "--target-org", "fake", "--payment", PAYMENT, "--credit-memo", MEMO])


def test_refunds_a_credit_memo_across_its_lines(monkeypatch, capsys):
    org = CliOrg(monkeypatch, record={"Id": MEMO, "Status": "Posted", "Balance": 50.0},
                 lines=[{"Id": "9yxA", "Balance": 30.0}, {"Id": "9yxB", "Balance": 40.0}])
    assert _run("--credit-memo", MEMO) == 0
    assert ("payment_id", None) in org.first("create")
    assert [c[1:5] for c in org.calls if c[0] == "apply_line"] == [
        (REFUND, "9yxA", 30.0, "USD"), (REFUND, "9yxB", 20.0, "USD")]
    assert org.first("fetch")[1:] == ([], None, [MEMO])
    out = capsys.readouterr().out
    assert f"REFUND: {REFUND} (NonReferenced, External, 50.0)" in out
    assert out.strip().endswith(f"REFUND: pass (50.0 refunded from credit memo {MEMO} by "
                                f"refund {REFUND})")


@pytest.mark.parametrize("record, level, lines, text", [
    ({"Status": "Draft"}, "line", None, "is Draft, not Posted"),
    ({}, "header", None, "measured at Line Level only"),
    ({}, "line", [{"Id": "9yxA", "Balance": 10.0}], "the memo's lines hold less than 50.0"),
])
def test_refuses_a_credit_memo_before_any_write(monkeypatch, capsys, record, level, lines,
                                                text):
    org = CliOrg(monkeypatch, record={"Id": MEMO, "Status": "Posted", "Balance": 50.0,
                                      **record}, level=level, lines=lines)
    assert _run("--credit-memo", MEMO) == 2
    assert "create" not in org.names()
    assert text in capsys.readouterr().err


def test_a_refused_create_wrote_nothing(monkeypatch, capsys):
    CliOrg(monkeypatch, fail={"create": SfApiError(
        400, '[{"errorCode":"INVALID_FIELD_FOR_INSERT_UPDATE",'
             '"message":"The payment must be present in the refund"}]', "POST", "x")})
    assert _run("--payment", PAYMENT) == 2
    err = capsys.readouterr().err
    assert "create refused" in err and "GatewayRefNumber" not in err


def test_a_create_with_no_answer_names_the_tag_to_look_for(monkeypatch, capsys):
    CliOrg(monkeypatch, fail={"create": SfApiError(500, "boom", "POST", "x")})
    assert _run("--payment", PAYMENT) == 2
    assert "look for a refund with GatewayRefNumber 'RF-" in capsys.readouterr().err


def test_a_failed_apply_names_the_open_refund(monkeypatch, capsys):
    org = CliOrg(monkeypatch, fail={"apply": SettlementError("refund", "apply refused: no")})
    assert _run("--payment", PAYMENT) == 1
    out = capsys.readouterr().out
    assert "fetch" not in org.names()
    assert f"refund {REFUND} keeps its open balance" in out
    assert out.strip().endswith(f"REFUND: fail (payment {PAYMENT})")


@pytest.mark.parametrize("report, reason", [
    ({**PASS_REPORT, "ok": False}, "a check failed"),
    ({**PASS_REPORT, "checks": PASS_CHECKS[:2]}, "the payment or refund balance check "
                                                 "did not run"),
    ({**PASS_REPORT, "checks": PASS_CHECKS[1:]}, "the payment or refund balance check "
                                                 "did not run"),
])
def test_a_failed_or_skipped_check_fails(monkeypatch, capsys, report, reason):
    CliOrg(monkeypatch, report=report)
    assert _run("--payment", PAYMENT) == 1
    assert capsys.readouterr().out.strip().endswith(f"{PAYMENT}: {reason})")


def test_a_verify_that_cannot_report_is_an_error(monkeypatch, capsys):
    CliOrg(monkeypatch, fail={"fetch": verify_mod.VerifyError("unreadable")})
    assert _run("--payment", PAYMENT) == 2
    assert f"refund {REFUND} was applied" in capsys.readouterr().err


# --------------------------------------------------------------------------- verify

def _refund(data, rid=REFUND, *, rtype="Referenced", amount=200, applied=200, balance=None,
            status="Processed"):
    data.setdefault("Refund", []).append({
        "Id": rid, "Status": status, "Type": rtype, "Amount": amount, "NetApplied": applied,
        "Balance": amount - applied if balance is None else balance})


def _payment_row(data, rid=REFUND, amount=200, *, row="0dR000000000001AAA", rtype="Applied",
                 flag="No", related=None, payment=PAYMENT):
    data.setdefault("RefundLinePayment", []).append({
        "Id": row, "PaymentId": payment, "RefundId": rid, "Amount": amount, "Type": rtype,
        "HasBeenUnapplied": flag, "AssociatedRefundLinePaymentId": related})


def _refunded_payment(data, *, rollup=200, rows=200):
    """PAYMENT (1000 applied to INV1) as measured after a referenced refund: Amount 1200,
    NetApplied 1000, NetRefundApplied 200, Balance 0."""
    _row(data, "Payment", PAYMENT).update(Amount=1200, NetRefundApplied=rollup,
                                          Balance=200 - rollup)
    _refund(data, amount=rows, applied=rows)
    _payment_row(data, amount=rows)


def _by(report, check, subject):
    return next(r for r in report["checks"] if r["check"] == check and r["subject"] == subject)


def test_a_refunded_payment_and_its_refund_are_checked():
    data = _load("line_level.json")
    _refunded_payment(data)
    report = _verify(data, [], [PAYMENT])
    assert report["ok"] is True and report["skipped"] == 0, report["failed_checks"]
    assert _by(report, "payment_balance", PAYMENT)["detail"] == (
        "Status Processed; 0 = 1200 - 1000 - 200")
    assert _by(report, "refund_balance", REFUND)["detail"] == "Referenced refund; 0 = 200 - 200"
    assert report["refund_ids"] == [REFUND]


def test_the_refunded_payments_invoice_stays_checked():
    data = _load("line_level.json")
    _refunded_payment(data)
    report = _verify(data, ["3tt000000000001AAA"])
    assert _by(report, "invoice_balance", "3tt000000000001AAA")["status"] == "pass"
    assert _by(report, "payment_balance", PAYMENT)["status"] == "pass"


def test_a_payment_with_only_refunds_is_checked():
    # Measured: a payment with no invoice applications can be refunded.
    data = _load("line_level.json")
    _row(data, "Payment", "0aQ000000000002EAA").update(
        Status="Processed", Amount=100, NetRefundApplied=40, Balance=60)
    _refund(data, amount=40, applied=40)
    _payment_row(data, amount=40, payment="0aQ000000000002EAA")
    report = _verify(data, [], ["0aQ000000000002EAA"])
    assert _by(report, "payment_balance", "0aQ000000000002EAA")["status"] == "pass"


@pytest.mark.parametrize("kwargs, text", [
    ({"rollup": 150}, "Balance 50 != Amount 1200 - NetApplied 1000 - NetRefundApplied 150 "
                      "= 50"),
    ({"rows": 150}, "NetRefundApplied 200 != RefundLinePayment rows 150"),
])
def test_a_payment_refund_that_does_not_add_up_fails(kwargs, text):
    data = _load("line_level.json")
    _refunded_payment(data, **kwargs)
    if "rollup" in kwargs:  # keep Balance consistent with the rollup, break the rows
        _row(data, "Payment", PAYMENT)["Balance"] = 0
        text = "NetRefundApplied 150 != RefundLinePayment rows 200"
    report = _verify(data, [], [PAYMENT])
    assert report["failed_checks"] == ["payment_balance"]
    assert text in _by(report, "payment_balance", PAYMENT)["detail"]


def test_net_refund_applied_with_no_rows_read_fails_rather_than_skips():
    # Before todo 522 this was an unmeasured field and the payment skipped.
    data = _load("line_level.json")
    _row(data, "Payment", PAYMENT).update(Amount=1200, NetRefundApplied=200)
    report = _verify(data, [], [PAYMENT])
    assert report["failed_checks"] == ["payment_balance"]
    assert "NetRefundApplied 200 != RefundLinePayment rows 0" in _by(
        report, "payment_balance", PAYMENT)["detail"]


@pytest.mark.parametrize("kwargs, text", [
    ({"balance": 5}, "Balance 5 != Amount 200 - NetApplied 200 = 0"),
    ({"applied": 150}, "NetApplied 150 != refund rows 200"),
])
def test_a_refund_that_does_not_add_up_fails(kwargs, text):
    data = _load("line_level.json")
    _refunded_payment(data)
    data["Refund"] = []
    _refund(data, **kwargs)
    report = _verify(data, [], [PAYMENT])
    assert report["failed_checks"] == ["refund_balance"]
    assert text in _by(report, "refund_balance", REFUND)["detail"]


def test_a_refund_not_processed_skips_only_the_refund():
    data = _load("line_level.json")
    _refunded_payment(data)
    data["Refund"][0]["Status"] = "Pending"
    report = _verify(data, [], [PAYMENT])
    assert _by(report, "refund_balance", REFUND)["status"] == "skip"
    assert "Status Pending" in _by(report, "refund_balance", REFUND)["detail"]
    assert _by(report, "payment_balance", PAYMENT)["status"] == "pass"


def test_a_reversed_refund_pair_is_checked_and_nets_to_zero():
    # Measured: an Unapplied RefundLinePayment naming the Applied row (flagged Yes)
    # takes the amount back off NetRefundApplied and the refund's NetApplied.
    data = _load("line_level.json")
    _refunded_payment(data)
    _payment_row(data, amount=5, row="0dR000000000002AAA", flag="Yes")
    _payment_row(data, amount=5, row="0dR000000000003AAA", rtype="Unapplied", flag="NA",
                 related="0dR000000000002AAA")
    report = _verify(data, [], [PAYMENT])
    assert report["ok"] is True and report["skipped"] == 0, report["checks"]


def test_an_unpaired_unapplied_refund_row_skips_payment_and_refund():
    data = _load("line_level.json")
    _refunded_payment(data)
    data["RefundLinePayment"][0]["HasBeenUnapplied"] = "Yes"
    report = _verify(data, [], [PAYMENT])
    for check, subject in (("payment_balance", PAYMENT), ("refund_balance", REFUND)):
        result = _by(report, check, subject)
        assert result["status"] == "skip" and "HasBeenUnapplied Yes" in result["detail"]


def _refunded_memo(data, *, rollup=30, rows=30, status="Posted"):
    """MEMO (40 applied to INV3) as measured after an unreferenced refund of 30 on its
    line: TotalAmountWithTax 70, NetCreditsApplied 40, NetRefundsApplied 30."""
    _row(data, "CreditMemo", MEMO).update(TotalAmountWithTax=70, NetRefundsApplied=rollup,
                                          Balance=30 - rollup, Status=status)
    _refund(data, rtype="NonReferenced", amount=rows, applied=rows)
    data.setdefault("CreditMemoLineRefund", []).append({
        "Id": "4sI000000000001AAA", "CreditMemoLineId": MEMO_LINE, "RefundId": REFUND,
        "Amount": rows, "Type": "Applied", "UnappliedStatus": "No"})


def _memo_verify(data):
    client = RecordedClient(data)
    return verify_mod.run_checks(verify_mod.fetch_records(client, [], [], [MEMO]))


def test_a_refunded_credit_memo_and_its_refund_are_checked():
    data = _load("line_level.json")
    _refunded_memo(data)
    report = _memo_verify(data)
    assert report["ok"] is True and report["skipped"] == 0, report["failed_checks"]
    assert _by(report, "credit_memo_balance", MEMO)["detail"] == (
        "Status Posted; 0 = 70 - 40 - 30")
    assert _by(report, "refund_balance", REFUND)["detail"] == (
        "NonReferenced refund; 0 = 30 - 30")


def test_a_memo_refund_rollup_that_disagrees_with_its_rows_fails():
    data = _load("line_level.json")
    _refunded_memo(data, rows=20)
    _row(data, "CreditMemo", MEMO)["Balance"] = 0
    report = _memo_verify(data)
    assert report["failed_checks"] == ["credit_memo_balance"]
    assert "NetRefundsApplied 30 != CreditMemoLineRefund rows 20" in _by(
        report, "credit_memo_balance", MEMO)["detail"]


def test_a_header_level_memo_refund_is_skipped():
    data = _load("line_level.json")
    _refunded_memo(data)
    data["CreditMemoLineRefund"] = []
    data["CreditMemoRefund"] = [{
        "Id": "4sJ000000000001AAA", "CreditMemoId": MEMO, "RefundId": REFUND, "Amount": 30,
        "Type": "Applied", "UnappliedStatus": "No"}]
    report = _memo_verify(data)
    assert report["ok"] is True
    for check, subject in (("credit_memo_balance", MEMO), ("refund_balance", REFUND)):
        result = _by(report, check, subject)
        assert result["status"] == "skip" and "CreditMemoRefund" in result["detail"]


def test_cli_verify_reports_the_refund(monkeypatch, capsys):
    data = _load("line_level.json")
    _refunded_payment(data)
    client = RecordedClient(data)
    monkeypatch.setattr(cli.SfRestClient, "from_alias",
                        classmethod(lambda cls, *a, **k: client))
    assert cli.main(["verify", "--target-org", "fake", "--payment-ids", PAYMENT]) == 0
    assert f"PASS refund_balance       {REFUND}" in capsys.readouterr().out
