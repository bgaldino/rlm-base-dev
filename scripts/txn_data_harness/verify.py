"""Read-only billing verifier: invoice, line, payment and credit memo balances against
their applications.

``cli verify`` reads invoice and payment ids from harness manifests (or from
``--invoice-ids`` / ``--payment-ids`` / ``--credit-memo-ids``), runs SOQL reads only,
and checks the billing
records against each other. It never writes. Exit 0 when every check passes or is
skipped, 1 when any check fails, 2 on bad input or a refused request.

Checks (formulas are documented in
``skills/billing-operations/references/verification.md``):

``application_level``
    Line Level orgs put applications in ``PaymentLineInvoiceLine`` /
    ``CreditMemoLineInvoiceLine``; Header Level orgs in ``PaymentLineInvoice`` /
    ``CreditMemoInvApplication``. An invoice fails when it has rows of the other
    level, or when its ``SettlementLevel`` names the other level. Skipped for an
    invoice with neither application rows nor a ``SettlementLevel``, however the
    level was chosen.
``invoice_balance``
    ``Balance = TotalAmountWithTax - NetCreditsApplied - NetPaymentsApplied +
    TotalConvertedNegAmount``, and each rollup equals the net of the invoice's
    application rows at its own level (header rows when its evidence is header
    level, otherwise line rows).
``invoice_line_balance``
    ``Balance = LineAmount - NetCreditsApplied - NetPaymentsApplied +
    ConvertedNegAmount`` per line, and
    each rollup equals the net of the line's application rows. Also needs the
    invoice's own evidence to be line level (line rows or ``SettlementLevel``
    InvoiceLine); an invoice with no evidence is skipped, and so is a header-level
    one (Header Level leaves the line rollups at zero, measured). An invoice with no
    lines fails.
``payment_balance``
    ``Balance = Amount - NetApplied - NetRefundApplied``; ``NetApplied`` equals the
    net of the payment's application rows on any invoice, and ``NetRefundApplied`` the
    net of its ``RefundLinePayment`` rows (todo 522).
``credit_memo_balance``
    ``Balance = TotalAmountWithTax - NetCreditsApplied - NetRefundsApplied``;
    ``NetCreditsApplied`` equals the net of the memo's application rows on any invoice
    (todo 520), and ``NetRefundsApplied`` the net of the ``CreditMemoLineRefund`` rows
    on its lines (todo 522).
``refund_balance``
    ``Balance = Amount - NetApplied`` per refund, and ``NetApplied`` equals the net of
    the refund's rows on any payment or credit memo line (todo 522). Refunds are found
    through the payments' and credit memos' refund rows.
``invoice_write_off``
    For an invoice with a ``WriteOffStatus`` or a write-off credit memo (``SourceAction``
    WriteOffPostedInvoice, ``ReferenceEntityId`` the invoice): ``WriteOffStatus`` is
    Completed, and ``WriteOffTotalChargeAmount``, the memo's ``TotalAmountWithTax`` and
    the net of the memo's rows on the invoice are equal (todo 521). The write-off memo's
    rows count in ``NetCreditsApplied``, so the balance formulas above are unchanged.
    Skipped at Header Level (not measured).
``payment_schedule``
    Only for the payment schedules asked for (``--payment-schedule-ids``; todo 523):
    ``TotalPaymentScheduleItemAmount`` equals the net of its items' ``RequestedAmount``
    (Canceled items out), ``TotalCanceledAmount`` the Canceled items' (null when none),
    ``AvailableRequestedAmount = TotalRequestedAmount - TotalPaymentScheduleItemAmount``
    and ``RemainingAmountToBeProcessed = TotalPaymentScheduleItemAmount -
    TotalProcessedAmount``. Measured only for a schedule in Draft, Open or Canceled
    whose items are Draft or Canceled and name no payment (no payment run ran: that
    needs a payment gateway); anything else skips.

The balance checks run only on what was measured (Line Level and Header Level, 264),
defined once as an allow-list in ``_unmeasured_causes``:

- application row: ``Type`` Applied and no unapplied flag (``UnappliedStatus`` /
  ``HasBeenUnapplied``) of Yes; or a reversed pair (todo 490 at Line Level, todo 524
  at Header Level): an Applied row flagged Yes and the one ``Type`` Unapplied row
  (its own flag NA) whose ``Related...InvcLineId`` (line) or ``AssociatedLineId`` /
  ``AssociatedPaymentLineId`` (header) names it, on the same invoice or invoice line
  and payment, credit memo or credit memo line, with the same ``Amount`` (both read).
  Rows net as Applied minus Unapplied, so a pair nets to zero. Refund rows likewise:
  ``RefundLinePayment`` Applied with ``HasBeenUnapplied`` No, or a reversed pair whose
  Unapplied row's ``AssociatedRefundLinePaymentId`` names it (same payment, refund and
  amount); ``CreditMemoLineRefund`` Applied with ``UnappliedStatus`` No;
- invoice line: ``Type`` Charge, no adjustment amount, and nothing converted or a
  negative line converted whole with no tax part (``ConvertedNegAmount`` =
  ``ChargeConvertedNegAmount`` = ``-LineAmount``);
- invoice: ``Status`` Posted; its own evidence is not both levels; no
  ``WriteOffStatus``, or Completed with at most one write-off credit memo (todo 521);
  ``WriteOffTotalChargeAmount`` null or zero unless ``WriteOffStatus`` is set;
  ``WriteOffTotalTaxAmount``, adjustment and header-tax totals null or zero;
  ``TotalConvertedNegAmount`` equal to its lines' ``ConvertedNegAmount``;
  every line and application row measured;
- payment: ``Status`` Processed with application or refund rows, or Canceled with
  neither; rows of one level only; ``NetPaymentCreditApplied`` null or zero; every
  application and refund row measured;
- credit memo: ``Status`` Posted, or Draft with no application or refund rows; rows of
  one level only; no header-level refund rows (``CreditMemoRefund``, not measured);
  every application and refund row measured;
- refund: ``Status`` Processed; no ``CreditMemoRefund`` rows; every row measured. A
  refund's skip does not reach its payment or credit memo (each checks its own rows).

An invoice and a payment or credit memo joined by an application row are measured only
together: one unmeasured side makes the other unmeasured too, to a fixpoint, so a memo
or payment applied to two invoices links them. Each skipped balance check names the
first cause found; a linked skip names the neighbour and the origin, for example
"linked payment 0aQ...; origin invoice 3tt...: Status Draft; ...". Invoices and
payments outside the set are not read and do not propagate.

The report counts the balance-check results that ran (``checked``) and were skipped
(``skipped``): one per invoice for ``invoice_balance``, one per line when
``invoice_line_balance`` runs and one per invoice when it skips (or fails because no
lines could be read, counted as checked), one per payment for ``payment_balance``,
one per credit memo for ``credit_memo_balance``, one per written-off invoice for
``invoice_write_off``, one per refund for ``refund_balance``, and one per payment
schedule for ``payment_schedule``. Exit 0 means nothing
failed, which includes a run where every balance check skipped. Amounts compare exactly as Decimals; ids may be 15
or 18 characters and are normalized to 18 before querying; an 18-character id's
case is restored from its suffix, as Salesforce does.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable, Optional

__all__ = [
    "CHECK_NAMES",
    "VerifyError",
    "fetch_records",
    "ids_from_manifest",
    "render_text",
    "run_checks",
]

CHECK_NAMES = (
    "application_level",
    "invoice_balance",
    "invoice_line_balance",
    "payment_balance",
    "credit_memo_balance",
    "invoice_write_off",
    "refund_balance",
    "payment_schedule",
)

LEVELS = ("line", "header")

# Amounts compare exactly as Decimals, with no tolerance, so no currency precision is
# assumed (JPY has none, some currencies carry three places). The REST client parses
# JSON numbers as floats; each is converted with ``Decimal(str(value))``, and ``str`` of
# a float gives the shortest text that reads back as the same float. For currency
# amounts (at most about 15 significant digits) that is the value the API sent, so the
# Decimal arithmetic below is exact.
_ID_RE = re.compile(r"^[A-Za-z0-9]{15}(?:[A-Za-z0-9]{3})?$")
_SUFFIX_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ012345"
_IN_CHUNK = 200

# Fields that may settle or change a balance outside the four application objects.
# Their effect has not been measured: a non-zero value makes the record unmeasured.
_UNMEASURED_INVOICE_FIELDS = (
    "WriteOffTotalTaxAmount",
    "TotalAdjustmentAmount", "TotalTaxesCapturedAtHeader",
)
# Write-off (todo 521): measured when WriteOffStatus is set (Completed); without it a
# non-zero value is unmeasured like the fields above.
_WRITE_OFF_INVOICE_FIELDS = ("WriteOffTotalChargeAmount",)
_UNMEASURED_LINE_FIELDS = ("AdjustmentAmount",)
# Negative-line conversion (todo 520): measured for a negative line converted whole
# with no tax part; it adds the converted amount back to Balance.
_CONVERTED_INVOICE_FIELDS = ("TotalConvertedNegAmount",)
_CONVERTED_LINE_FIELDS = ("ConvertedNegAmount", "ChargeConvertedNegAmount")

INVOICE_FIELDS = (
    "Id", "Status", "SettlementLevel", "TotalAmountWithTax",
    "NetCreditsApplied", "NetPaymentsApplied", "Balance", "WriteOffStatus",
) + _CONVERTED_INVOICE_FIELDS + _WRITE_OFF_INVOICE_FIELDS + _UNMEASURED_INVOICE_FIELDS
INVOICE_LINE_FIELDS = (
    "Id", "InvoiceId", "Type", "LineAmount", "NetCreditsApplied", "NetPaymentsApplied",
    "Balance",
) + _CONVERTED_LINE_FIELDS + _UNMEASURED_LINE_FIELDS
PAYMENT_FIELDS = ("Id", "Status", "Amount", "NetApplied", "Balance", "NetRefundApplied",
                  "NetPaymentCreditApplied")
CREDIT_MEMO_LINE_FIELDS = ("Id", "CreditMemoId")
CREDIT_MEMO_FIELDS = ("Id", "Status", "TotalAmountWithTax", "NetCreditsApplied", "Balance",
                      "NetRefundsApplied", "SourceAction", "ReferenceEntityId")
REFUND_FIELDS = ("Id", "Status", "Type", "Amount", "NetApplied", "Balance")
PAYMENT_SCHEDULE_FIELDS = ("Id", "Status", "TotalRequestedAmount",
                           "TotalPaymentScheduleItemAmount", "TotalCanceledAmount",
                           "AvailableRequestedAmount", "TotalProcessedAmount",
                           "RemainingAmountToBeProcessed")
PAYMENT_SCHEDULE_ITEM_FIELDS = ("Id", "PaymentScheduleId", "Status", "RequestedAmount",
                                "PaymentId")
BALANCE_CHECKS = ("invoice_balance", "invoice_line_balance", "payment_balance",
                  "credit_memo_balance", "invoice_write_off", "refund_balance",
                  "payment_schedule")
# Payment schedules (todo 523): the statuses measured without a payment run.
_CHECKED_SCHEDULE_STATUSES = ("Draft", "Open", "Canceled")
_CHECKED_SCHEDULE_ITEM_STATUSES = ("Draft", "Canceled")
_CANCELED_SCHEDULE_ITEM_STATUS = "Canceled"
# Payment fields whose effect on Balance has not been measured.
_UNMEASURED_PAYMENT_FIELDS = ("NetPaymentCreditApplied",)


@dataclass(frozen=True)
class _AppObject:
    """One of the four application junction objects and the fields that matter."""

    name: str
    level: str          # "line" | "header"
    kind: str           # "payment" | "credit"
    target_field: str   # InvoiceLineId (line) or InvoiceId (header)
    source_field: str   # PaymentId / CreditMemoLineId / CreditMemoId
    unapplied_flag: str  # UnappliedStatus / HasBeenUnapplied
    related_field: Optional[str] = None  # the reversed row, on a Type Unapplied row

    @property
    def fields(self) -> tuple[str, ...]:
        return ("Id", self.target_field, self.source_field, "Amount", "Type",
                self.unapplied_flag) + ((self.related_field,) if self.related_field else ())


APP_OBJECTS = (
    _AppObject("PaymentLineInvoiceLine", "line", "payment", "InvoiceLineId", "PaymentId",
               "UnappliedStatus", "RelatedPaymentLineInvcLineId"),
    _AppObject("CreditMemoLineInvoiceLine", "line", "credit", "InvoiceLineId",
               "CreditMemoLineId", "UnappliedStatus", "RelatedCrMemoLineInvcLineId"),
    _AppObject("PaymentLineInvoice", "header", "payment", "InvoiceId", "PaymentId",
               "HasBeenUnapplied", "AssociatedPaymentLineId"),
    _AppObject("CreditMemoInvApplication", "header", "credit", "InvoiceId", "CreditMemoId",
               "HasBeenUnapplied", "AssociatedLineId"),
)
_UNAPPLIED_FLAGS = tuple(sorted({o.unapplied_flag for o in APP_OBJECTS}))
_PAYMENT_APP_OBJECTS = tuple(o for o in APP_OBJECTS if o.kind == "payment")


@dataclass(frozen=True)
class _RefundObject:
    """A refund junction: a refund applied to a payment or a credit memo (line)."""

    name: str
    target_field: str    # PaymentId / CreditMemoLineId / CreditMemoId
    unapplied_flag: str
    related_field: Optional[str] = None  # the reversed row, on a Type Unapplied row

    @property
    def fields(self) -> tuple[str, ...]:
        return ("Id", self.target_field, "RefundId", "Amount", "Type",
                self.unapplied_flag) + ((self.related_field,) if self.related_field else ())


# Measured on 264 at Line Level (todo 522). CreditMemoRefund is the Header Level row: it
# is read so that a memo or refund carrying one skips (not measured).
REFUND_OBJECTS = (
    _RefundObject("RefundLinePayment", "PaymentId", "HasBeenUnapplied",
                  "AssociatedRefundLinePaymentId"),
    _RefundObject("CreditMemoLineRefund", "CreditMemoLineId", "UnappliedStatus"),
    _RefundObject("CreditMemoRefund", "CreditMemoId", "UnappliedStatus"),
)
_HEADER_REFUND_OBJECT = "CreditMemoRefund"
_SETTLEMENT_LEVEL = {"InvoiceLine": "line", "Invoice": "header"}
# The allow-list values (see the module docstring).
_CHECKED_INVOICE_STATUS = "Posted"
_CHECKED_LINE_TYPE = "Charge"
_CHECKED_ROW_TYPE = "Applied"
_REVERSAL_ROW_TYPE = "Unapplied"   # paired with the row it reverses
_RELATED_FIELDS = tuple(o.related_field for o in APP_OBJECTS + REFUND_OBJECTS
                        if o.related_field)
_CHECKED_REFUND_STATUS = "Processed"
_CHECKED_PAYMENT_STATUS = "Processed"   # with application rows
_CANCELED_PAYMENT_STATUS = "Canceled"   # with none
_CHECKED_MEMO_STATUS = "Posted"
_DRAFT_MEMO_STATUS = "Draft"     # with no application or refund rows
_WRITE_OFF_STATUS = "Completed"
_WRITE_OFF_SOURCE_ACTION = "WriteOffPostedInvoice"   # CreditMemo.SourceAction


class VerifyError(ValueError):
    """Bad input (bad or unknown id, unreadable manifest). ``cli verify`` prints it, exits 2."""


# --------------------------------------------------------------------------- inputs

def _id18(value: str) -> str:
    """Return the 18-character form the API returns, from a 15- or 18-character id."""
    base = value[:15]
    suffix = ""
    for start in (0, 5, 10):
        bits = sum(1 << i for i, ch in enumerate(base[start:start + 5]) if "A" <= ch <= "Z")
        suffix += _SUFFIX_CHARS[bits]
    return base + suffix


def _restore_case(value: str) -> Optional[str]:
    """Return an 18-character id with the case of its first 15 characters restored.

    As Salesforce does, the suffix decides the case: each suffix character marks which
    of five characters are upper case. None when no casing matches (a marked
    character is a digit, or a suffix character is outside the alphabet).
    """
    chars = list(value[:15])
    for chunk, mark in enumerate(value[15:].upper()):
        if mark not in _SUFFIX_CHARS:
            return None
        bits = _SUFFIX_CHARS.index(mark)
        for i in range(5):
            pos = chunk * 5 + i
            upper = bool(bits & (1 << i))
            if upper and not chars[pos].isalpha():
                return None
            chars[pos] = chars[pos].upper() if upper else chars[pos].lower()
    return "".join(chars) + value[15:].upper()


def _check_ids(ids: Iterable[str], label: str) -> list[str]:
    """Validate ids and return them in 18-character form, deduplicated, in order."""
    out: list[str] = []
    for raw in ids:
        value = (raw or "").strip()
        if not value:
            continue
        if not _ID_RE.match(value):
            raise VerifyError(f"{label}: {value!r} is not a Salesforce id")
        if len(value) == 18:
            canonical = _restore_case(value)
            if canonical is None:
                raise VerifyError(f"{label}: {value!r} has a checksum suffix that matches "
                                  "no casing of its first 15 characters")
        else:
            canonical = _id18(value)
        if canonical not in out:
            out.append(canonical)
    return out


def split_ids(values: Optional[Iterable[str]], label: str) -> list[str]:
    """Accept ``--invoice-ids a,b``, a quoted ``--invoice-ids "a b"``, or the flag repeated."""
    parts: list[str] = []
    for value in values or []:
        parts.extend(re.split(r"[\s,]+", value))
    return _check_ids(parts, label)


def _as_list(value: Any, where: str) -> list[str]:
    """Return a manifest id value as a list of strings; anything else is bad input."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return value
    raise VerifyError(f"{where} must be a string id or a list of string ids, "
                      f"not {json.dumps(value)}")


def ids_from_manifest(path: Path) -> tuple[list[str], list[str]]:
    """Return ``(invoice_ids, payment_ids)`` named by a manifest file.

    Reads the raw JSON rather than ``Manifest.from_dict`` so that keys added by
    later stages (payment ids, for example) are read without a model change.
    """
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        raise VerifyError(f"manifest not found: {path}") from None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise VerifyError(f"manifest {path} could not be read as JSON: {exc}") from None
    if not isinstance(data, dict):
        raise VerifyError(f"manifest {path} is not a JSON object")
    invoices: list[str] = []
    payments: list[str] = []
    for key, out in (("invoice_id", invoices), ("invoice_ids", invoices),
                     ("payment_id", payments), ("payment_ids", payments)):
        out.extend(_as_list(data.get(key), f"manifest {path} {key}"))
    return (_check_ids(invoices, f"{path.name} invoice id"),
            _check_ids(payments, f"{path.name} payment id"))


# --------------------------------------------------------------------------- fetch

def _query_in(client, obj: str, fields: Iterable[str], where_field: str,
              ids: list[str]) -> list[dict]:
    rows: list[dict] = []
    for start in range(0, len(ids), _IN_CHUNK):
        chunk = ids[start:start + _IN_CHUNK]
        quoted = ", ".join(f"'{i}'" for i in chunk)
        soql = (f"SELECT {', '.join(fields)} FROM {obj} "
                f"WHERE {where_field} IN ({quoted})")
        for row in client.query(soql):
            row = {k: v for k, v in row.items() if k != "attributes"}
            rows.append(row)
    return rows


def _unique(values: Iterable[Optional[str]]) -> list[str]:
    """Distinct non-empty values, in first-seen order."""
    out: list[str] = []
    for value in values:
        if value and value not in out:
            out.append(value)
    return out


def _merge(rows: list[dict], more: list[dict]) -> list[dict]:
    seen = {r["Id"] for r in rows}
    return rows + [r for r in more if r["Id"] not in seen]


def fetch_records(client, invoice_ids: list[str],
                  payment_ids: Optional[list[str]] = None,
                  credit_memo_ids: Optional[list[str]] = None,
                  payment_schedule_ids: Optional[list[str]] = None) -> dict[str, list[dict]]:
    """Read everything the checks need, by id. SOQL reads only.

    Returns ``{object name: rows}`` for Invoice, InvoiceLine, Payment, CreditMemoLine,
    CreditMemo, the four application objects, Refund and the three refund junctions.
    Payments are the ones asked for plus every payment that has an application row on
    these invoices; for each payment, all of its payment application rows are read
    too, so ``NetApplied`` can be checked
    against rows on invoices outside the set. Credit memos likewise: the ones asked
    for plus every memo applied to these invoices, with all of their lines and
    application rows, so ``NetCreditsApplied`` can be checked. Refunds: the refund
    rows on these payments and credit memos (lines), the refunds they name, and every
    row of those refunds. Payment schedules (todo 523): only the ones asked for, with
    their items.
    """
    invoice_ids = _check_ids(invoice_ids, "invoice id")
    payment_ids = _check_ids(payment_ids or [], "payment id")
    asked_memos = _check_ids(credit_memo_ids or [], "credit memo id")
    schedule_ids = _check_ids(payment_schedule_ids or [], "payment schedule id")
    if not invoice_ids and not payment_ids and not asked_memos and not schedule_ids:
        raise VerifyError("no invoice, payment, credit memo or payment schedule ids to verify")

    records: dict[str, list[dict]] = {}
    invoices = _query_in(client, "Invoice", INVOICE_FIELDS, "Id", invoice_ids)
    missing = sorted(set(invoice_ids) - {r["Id"] for r in invoices})
    if missing:
        raise VerifyError(f"invoice ids not found or not readable: {', '.join(missing)}")
    records["Invoice"] = invoices
    lines = (_query_in(client, "InvoiceLine", INVOICE_LINE_FIELDS, "InvoiceId", invoice_ids)
             if invoice_ids else [])
    records["InvoiceLine"] = lines
    line_ids = [r["Id"] for r in lines]

    for obj in APP_OBJECTS:
        targets = line_ids if obj.level == "line" else invoice_ids
        records[obj.name] = (_query_in(client, obj.name, obj.fields, obj.target_field, targets)
                             if targets else [])

    for obj in _PAYMENT_APP_OBJECTS:
        for row in records[obj.name]:
            pid = row.get(obj.source_field)
            if pid and pid not in payment_ids:
                payment_ids.append(pid)
    memo_line_ids = _unique(r.get("CreditMemoLineId")
                            for r in records["CreditMemoLineInvoiceLine"])
    memo_lines = _query_in(client, "CreditMemoLine", CREDIT_MEMO_LINE_FIELDS, "Id",
                           memo_line_ids) if memo_line_ids else []
    missing = sorted(set(memo_line_ids) - {r["Id"] for r in memo_lines})
    if missing:
        raise VerifyError(f"credit memo line ids not found or not readable: {', '.join(missing)}")
    records["CreditMemoLine"] = memo_lines
    memo_ids = _unique([r.get("CreditMemoId") for r in memo_lines]
                       + [r.get("CreditMemoId") for r in records["CreditMemoInvApplication"]]
                       + asked_memos)
    memos = _query_in(client, "CreditMemo", CREDIT_MEMO_FIELDS, "Id", memo_ids) if memo_ids else []
    missing = sorted(set(memo_ids) - {r["Id"] for r in memos})
    if missing:
        raise VerifyError(f"credit memo ids not found or not readable: {', '.join(missing)}")
    records["CreditMemo"] = memos
    if memo_ids:
        # Every line and application row of each memo, on any invoice.
        memo_lines = _merge(memo_lines, _query_in(client, "CreditMemoLine",
                                                  CREDIT_MEMO_LINE_FIELDS, "CreditMemoId",
                                                  memo_ids))
        records["CreditMemoLine"] = memo_lines
        for obj in APP_OBJECTS:
            if obj.kind != "credit":
                continue
            sources = [r["Id"] for r in memo_lines] if obj.level == "line" else memo_ids
            if sources:
                more = _query_in(client, obj.name, obj.fields, obj.source_field, sources)
                records[obj.name] = _merge(records[obj.name], more)

    payments = _query_in(client, "Payment", PAYMENT_FIELDS, "Id", payment_ids) if payment_ids else []
    missing = sorted(set(payment_ids) - {r["Id"] for r in payments})
    if missing:
        raise VerifyError(f"payment ids not found or not readable: {', '.join(missing)}")
    records["Payment"] = payments
    if payment_ids:
        for obj in _PAYMENT_APP_OBJECTS:
            more = _query_in(client, obj.name, obj.fields, obj.source_field, payment_ids)
            records[obj.name] = _merge(records[obj.name], more)

    # Refunds (todo 522): the refund rows on these payments and credit memos, the
    # refunds they name, and every row of those refunds.
    targets = {"PaymentId": payment_ids, "CreditMemoId": memo_ids,
               "CreditMemoLineId": [r["Id"] for r in records["CreditMemoLine"]]}
    for obj in REFUND_OBJECTS:
        ids = targets[obj.target_field]
        records[obj.name] = (_query_in(client, obj.name, obj.fields, obj.target_field, ids)
                             if ids else [])
    refund_ids = _unique(r.get("RefundId") for obj in REFUND_OBJECTS
                         for r in records[obj.name])
    refunds = (_query_in(client, "Refund", REFUND_FIELDS, "Id", refund_ids)
               if refund_ids else [])
    missing = sorted(set(refund_ids) - {r["Id"] for r in refunds})
    if missing:
        raise VerifyError(f"refund ids not found or not readable: {', '.join(missing)}")
    records["Refund"] = refunds
    if refund_ids:
        for obj in REFUND_OBJECTS:
            more = _query_in(client, obj.name, obj.fields, "RefundId", refund_ids)
            records[obj.name] = _merge(records[obj.name], more)

    # Payment schedules (todo 523): the ones asked for and all of their items.
    schedules = (_query_in(client, "PaymentSchedule", PAYMENT_SCHEDULE_FIELDS, "Id",
                           schedule_ids) if schedule_ids else [])
    missing = sorted(set(schedule_ids) - {r["Id"] for r in schedules})
    if missing:
        raise VerifyError(f"payment schedule ids not found or not readable: "
                          f"{', '.join(missing)}")
    records["PaymentSchedule"] = schedules
    records["PaymentScheduleItem"] = (
        _query_in(client, "PaymentScheduleItem", PAYMENT_SCHEDULE_ITEM_FIELDS,
                  "PaymentScheduleId", schedule_ids) if schedule_ids else [])
    return records


# --------------------------------------------------------------------------- checks

def _dec(value: Any) -> Optional[Decimal]:
    if value is None:
        return None
    return Decimal(str(value))


def _zero(value: Any) -> Decimal:
    d = _dec(value)
    return d if d is not None else Decimal("0")


def _eq(a: Optional[Decimal], b: Optional[Decimal]) -> bool:
    return a is not None and b is not None and a == b


def _fmt(value: Optional[Decimal]) -> str:
    return "null" if value is None else format(value, "f")


def _plus(value: Decimal, name: str = "") -> str:
    """`` + [name] value`` for a converted negative amount; nothing when it is zero."""
    if not value:
        return ""
    return f" + {name + ' ' if name else ''}{_fmt(value)}"


def _minus(value: Decimal, name: str = "") -> str:
    """`` - [name] value`` for a refunded amount; nothing when it is zero (todo 522)."""
    if not value:
        return ""
    return f" - {name + ' ' if name else ''}{_fmt(value)}"


def _net(rows: Iterable[dict]) -> Decimal:
    """Applied minus Unapplied amounts; a check runs only when every row is measured.

    A measured Unapplied row reverses an Applied row of the same amount (both
    positive), so the pair nets to zero, as the rollups do (measured, todo 490).
    """
    total = Decimal("0")
    for r in rows:
        amount = _zero(r.get("Amount"))
        total += -amount if r.get("Type") == _REVERSAL_ROW_TYPE else amount
    return total


def _nonzero(row: dict, fields: Iterable[str]) -> Optional[str]:
    """The first listed field that is non-zero on ``row``, with its value."""
    for f in fields:
        if _zero(row.get(f)) != 0:
            return f"{f} {_fmt(_dec(row.get(f)))}"
    return None


@dataclass
class _Index:
    invoices: list[dict]
    lines_by_invoice: dict[str, list[dict]] = field(default_factory=dict)
    line_rows: dict[str, dict[str, list[dict]]] = field(default_factory=dict)  # kind -> line id -> rows
    header_rows: dict[str, dict[str, list[dict]]] = field(default_factory=dict)  # kind -> invoice id -> rows
    rows_by_payment: dict[str, list[dict]] = field(default_factory=dict)
    rows_by_id: dict[str, dict] = field(default_factory=dict)
    reversals: dict[str, list[dict]] = field(default_factory=dict)  # reversed row id -> Unapplied rows
    header_rows_by_payment: dict[str, int] = field(default_factory=dict)  # payment id -> count
    rows_by_memo: dict[str, list[dict]] = field(default_factory=dict)  # credit memo id -> rows
    header_rows_by_memo: dict[str, int] = field(default_factory=dict)  # credit memo id -> count
    write_off_memos: dict[str, list[dict]] = field(default_factory=dict)  # invoice id -> memos
    # Refund rows (todo 522), each indexed under its payment or credit memo and its refund.
    refund_rows: dict[str, list[dict]] = field(default_factory=dict)  # payment/memo id -> rows
    rows_by_refund: dict[str, list[dict]] = field(default_factory=dict)  # refund id -> rows
    header_refund_rows: set[str] = field(default_factory=set)  # CreditMemoRefund row ids


def _index_refunds(idx: _Index, records: dict[str, list[dict]],
                   memo_of_line: dict[str, str]) -> None:
    for obj in REFUND_OBJECTS:
        for row in records.get(obj.name, []):
            target = row.get(obj.target_field)
            owner = memo_of_line.get(target) if obj.target_field == "CreditMemoLineId" else target
            idx.refund_rows.setdefault(owner, []).append(row)
            idx.rows_by_refund.setdefault(row.get("RefundId"), []).append(row)
            idx.rows_by_id[row.get("Id")] = row
            if obj.related_field and row.get("Type") == _REVERSAL_ROW_TYPE:
                idx.reversals.setdefault(row.get(obj.related_field), []).append(row)
            if obj.name == _HEADER_REFUND_OBJECT:
                idx.header_refund_rows.add(row.get("Id"))


def _index(records: dict[str, list[dict]]) -> _Index:
    idx = _Index(invoices=records.get("Invoice", []))
    for memo in records.get("CreditMemo", []):
        if memo.get("SourceAction") == _WRITE_OFF_SOURCE_ACTION:
            idx.write_off_memos.setdefault(memo.get("ReferenceEntityId"), []).append(memo)
    for line in records.get("InvoiceLine", []):
        idx.lines_by_invoice.setdefault(line["InvoiceId"], []).append(line)
    for kind in ("payment", "credit"):
        idx.line_rows[kind] = {}
        idx.header_rows[kind] = {}
    memo_of_line = {line["Id"]: line["CreditMemoId"]
                    for line in records.get("CreditMemoLine", [])}
    for obj in APP_OBJECTS:
        for row in records.get(obj.name, []):
            # Rows a payment has on invoices outside the set are indexed too; lookups go
            # by this set's invoice and line ids, so they count for the payment only.
            bucket = idx.line_rows if obj.level == "line" else idx.header_rows
            bucket[obj.kind].setdefault(row.get(obj.target_field), []).append(row)
            idx.rows_by_id[row.get("Id")] = row
            if obj.related_field and row.get("Type") == _REVERSAL_ROW_TYPE:
                idx.reversals.setdefault(row.get(obj.related_field), []).append(row)
            if obj.kind == "payment":
                idx.rows_by_payment.setdefault(row.get(obj.source_field), []).append(row)
                if obj.level == "header":
                    pid = row.get(obj.source_field)
                    idx.header_rows_by_payment[pid] = idx.header_rows_by_payment.get(pid, 0) + 1
            else:
                source = row.get(obj.source_field)
                mid = memo_of_line.get(source) if obj.level == "line" else source
                idx.rows_by_memo.setdefault(mid, []).append(row)
                if obj.level == "header":
                    idx.header_rows_by_memo[mid] = idx.header_rows_by_memo.get(mid, 0) + 1
    _index_refunds(idx, records, memo_of_line)
    return idx


def _invoice_rows(idx: _Index, invoice_id: str, kind: str, level: str) -> list[dict]:
    if level == "header":
        return idx.header_rows[kind].get(invoice_id, [])
    rows: list[dict] = []
    for line in idx.lines_by_invoice.get(invoice_id, []):
        rows.extend(idx.line_rows[kind].get(line["Id"], []))
    return rows


def _all_invoice_rows(idx: _Index, invoice_id: str) -> list[dict]:
    return [r for kind in ("payment", "credit") for level in LEVELS
            for r in _invoice_rows(idx, invoice_id, kind, level)]


def _facts(idx: _Index, invoice: dict) -> str:
    iid = invoice["Id"]
    line_n = sum(len(_invoice_rows(idx, iid, k, "line")) for k in ("payment", "credit"))
    head_n = sum(len(_invoice_rows(idx, iid, k, "header")) for k in ("payment", "credit"))
    return (f"{line_n} line application row(s), {head_n} header application row(s), "
            f"SettlementLevel {invoice.get('SettlementLevel') or 'null'}")


def _evidence(idx: _Index, invoice: dict) -> set[str]:
    found: set[str] = set()
    iid = invoice["Id"]
    for level in LEVELS:
        if any(_invoice_rows(idx, iid, kind, level) for kind in ("payment", "credit")):
            found.add(level)
    settlement = _SETTLEMENT_LEVEL.get(invoice.get("SettlementLevel") or "")
    if settlement:
        found.add(settlement)
    return found


def _detect_level(idx: _Index) -> tuple[Optional[str], str]:
    found: set[str] = set()
    for invoice in idx.invoices:
        found |= _evidence(idx, invoice)
    if len(found) == 1:
        return next(iter(found)), "records"
    if not found:
        return None, "undetermined"
    return None, "mixed"


def _result(check: str, subject: str, status: str, detail: str) -> dict:
    return {"check": check, "subject": subject, "status": status, "detail": detail}


def _check_level(idx: _Index, expected: Optional[str], source: str) -> list[dict]:
    out = []
    for invoice in idx.invoices:
        iid = invoice["Id"]
        line_n = sum(len(_invoice_rows(idx, iid, k, "line")) for k in ("payment", "credit"))
        head_n = sum(len(_invoice_rows(idx, iid, k, "header")) for k in ("payment", "credit"))
        settlement = invoice.get("SettlementLevel")
        facts = _facts(idx, invoice)
        own = _evidence(idx, invoice)
        if not own:
            # Nothing on this invoice shows a level, whether the level was detected,
            # forced or undetermined: skip rather than pass on no evidence.
            out.append(_result("application_level", iid, "skip",
                               f"no application rows and no SettlementLevel to compare; {facts}"))
            continue
        if expected is None:
            if len(own) > 1:
                out.append(_result("application_level", iid, "fail",
                                   f"this invoice shows both levels; {facts}"))
            else:
                # Mixed: this invoice is consistent with itself but another invoice in
                # the set shows the other level. Fail the ones that have rows.
                out.append(_result("application_level", iid, "fail",
                                   f"this invoice is {next(iter(own))} level but other "
                                   f"invoices in the set are not; {facts}"))
            continue
        other = "header" if expected == "line" else "line"
        wrong_rows = head_n if expected == "line" else line_n
        settled = _SETTLEMENT_LEVEL.get(settlement or "")
        problems = []
        if wrong_rows:
            problems.append(f"{wrong_rows} {other}-level row(s)")
        if settled == other:
            problems.append(f"SettlementLevel is {settlement}")
        if problems:
            out.append(_result("application_level", iid, "fail",
                               f"expected {expected} level ({source}) but found "
                               f"{' and '.join(problems)}; {facts}"))
        else:
            out.append(_result("application_level", iid, "pass",
                               f"{expected} level ({source}); {facts}"))
    return out


_PAIR_SAME_FIELDS = ("InvoiceLineId", "InvoiceId", "PaymentId", "CreditMemoLineId",
                     "CreditMemoId", "RefundId")


def _reversed_pair(idx: _Index, applied: dict) -> bool:
    """``applied`` is an Applied row flagged unapplied with exactly one Unapplied
    row (its own flag NA) reversing it, on the same invoice or invoice line and
    payment, credit memo or credit memo line, of the same amount (the measured
    shape at both levels)."""
    flag = "UnappliedStatus" if "UnappliedStatus" in applied else "HasBeenUnapplied"
    rev = idx.reversals.get(applied.get("Id"), [])
    return (applied.get("Type") == _CHECKED_ROW_TYPE
            and applied.get(flag) == "Yes"
            and len(rev) == 1
            and rev[0].get(flag) == "NA"
            and _dec(rev[0].get("Amount")) == _dec(applied.get("Amount"))
            and all(rev[0].get(f) == applied.get(f) for f in _PAIR_SAME_FIELDS))


def _row_cause(idx: _Index, row: dict) -> Optional[str]:
    """Why an application row is unmeasured, or None.

    Measured: Type Applied with no flag Yes; or one side of a reversed pair
    (:func:`_reversed_pair`).
    """
    flags = [f for f in _UNAPPLIED_FLAGS if row.get(f) == "Yes"]
    if row.get("Type") == _CHECKED_ROW_TYPE and not flags:
        return None
    if row.get("Type") == _CHECKED_ROW_TYPE and _reversed_pair(idx, row):
        return None
    related = next((row.get(f) for f in _RELATED_FIELDS if row.get(f)), None)
    if (row.get("Type") == _REVERSAL_ROW_TYPE and related in idx.rows_by_id
            and _reversed_pair(idx, idx.rows_by_id[related])):
        return None
    what = f"{flags[0]} Yes" if flags else f"Type {row.get('Type') or 'null'}"
    return (f"application row {row.get('Id')} has {what}; only Applied rows not flagged "
            "unapplied, and Applied/Unapplied pairs that reverse each other, "
            "are measured on 264")


def _line_cause(line: dict) -> Optional[str]:
    """Why an invoice line is unmeasured, or None.

    Measured: Type Charge with no adjustment, and either nothing converted or a
    negative line converted whole with no tax part (``ConvertedNegAmount`` and
    ``ChargeConvertedNegAmount`` both equal to ``-LineAmount``; todo 520).
    """
    if line.get("Type") != _CHECKED_LINE_TYPE:
        return (f"line {line['Id']} has Type {line.get('Type') or 'null'}; only "
                f"{_CHECKED_LINE_TYPE} lines are measured")
    field_value = _nonzero(line, _UNMEASURED_LINE_FIELDS)
    if field_value:
        return f"line {line['Id']} {field_value}: the effect on Balance is not measured"
    converted = _zero(line.get("ConvertedNegAmount"))
    charge = _zero(line.get("ChargeConvertedNegAmount"))
    if converted or charge:
        amount = _dec(line.get("LineAmount"))
        if not (amount is not None and amount < 0 and converted == -amount
                and charge == converted):
            return (f"line {line['Id']} ConvertedNegAmount {_fmt(converted)}, "
                    f"ChargeConvertedNegAmount {_fmt(charge)}, LineAmount {_fmt(amount)}: "
                    "only a negative line converted whole with no tax part is measured")
    return None


def _invoice_cause(idx: _Index, invoice: dict) -> Optional[str]:
    """Why an invoice's balances are unmeasured on their own, or None."""
    iid = invoice["Id"]
    status = invoice.get("Status")
    if status != _CHECKED_INVOICE_STATUS:
        return (f"Status {status or 'null'}; balances are checked on "
                f"{_CHECKED_INVOICE_STATUS} invoices only")
    if len(_evidence(idx, invoice)) > 1:
        return (f"this invoice's own evidence shows both levels "
                f"({_facts(idx, invoice)}); balances are measured at one level only")
    write_off = invoice.get("WriteOffStatus")
    if write_off and write_off != _WRITE_OFF_STATUS:
        return (f"WriteOffStatus {write_off}: only a {_WRITE_OFF_STATUS} write-off is "
                "measured")
    unmeasured = _UNMEASURED_INVOICE_FIELDS + (() if write_off else _WRITE_OFF_INVOICE_FIELDS)
    field_value = _nonzero(invoice, unmeasured)
    if field_value:
        return f"{field_value}: the effect on Balance is not measured"
    write_offs = idx.write_off_memos.get(iid, [])
    if len(write_offs) > 1:
        return (f"{len(write_offs)} write-off credit memos "
                f"({', '.join(m['Id'] for m in write_offs)}); one write-off per invoice "
                "is measured")
    lines_converted = sum((_zero(line.get("ConvertedNegAmount"))
                           for line in idx.lines_by_invoice.get(iid, [])), Decimal("0"))
    if _zero(invoice.get("TotalConvertedNegAmount")) != lines_converted:
        return (f"TotalConvertedNegAmount {_fmt(_dec(invoice.get('TotalConvertedNegAmount')))} "
                f"is not the lines' ConvertedNegAmount total {_fmt(lines_converted)}")
    for line in idx.lines_by_invoice.get(iid, []):
        cause = _line_cause(line)
        if cause:
            return cause
    for row in _all_invoice_rows(idx, iid):
        cause = _row_cause(idx, row)
        if cause:
            return cause
    return None


def _payment_cause(idx: _Index, payment: dict) -> Optional[str]:
    """Why a payment's balance is unmeasured on its own, or None."""
    pid = payment["Id"]
    status = payment.get("Status") or "null"
    rows = idx.rows_by_payment.get(pid, [])
    refunds = idx.refund_rows.get(pid, [])
    header_n = idx.header_rows_by_payment.get(pid, 0)
    if header_n and header_n < len(rows):
        return (f"Status {status}; {len(rows) - header_n} line-level and {header_n} "
                "header-level application row(s); balances are measured at one level only")
    if not ((status == _CHECKED_PAYMENT_STATUS and (rows or refunds))
            or (status == _CANCELED_PAYMENT_STATUS and not rows and not refunds)):
        return (f"Status {status} with {len(rows)} application row(s) and {len(refunds)} "
                f"refund row(s); only a {_CHECKED_PAYMENT_STATUS} payment with "
                f"applications or refunds and a {_CANCELED_PAYMENT_STATUS} payment with "
                "neither are measured")
    field_value = _nonzero(payment, _UNMEASURED_PAYMENT_FIELDS)
    if field_value:
        return f"Status {status}; {field_value}: the effect on Balance is not measured"
    for row in rows + refunds:
        cause = _row_cause(idx, row)
        if cause:
            return cause
    return None


def _memo_cause(idx: _Index, memo: dict) -> Optional[str]:
    """Why a credit memo is unmeasured, or None.

    Measured: Posted, or Draft with no application or refund rows; rows of one level
    only (todo 524 measured Header Level); no header-level refund rows (todo 522
    measured Line Level only); every application and refund row measured.
    """
    mid = memo["Id"]
    status = memo.get("Status") or "null"
    rows = idx.rows_by_memo.get(mid, [])
    refunds = idx.refund_rows.get(mid, [])
    header_n = idx.header_rows_by_memo.get(mid, 0)
    if header_n and header_n < len(rows):
        return (f"Status {status}; {len(rows) - header_n} line-level and {header_n} "
                "header-level application row(s); balances are measured at one level only")
    if not (status == _CHECKED_MEMO_STATUS
            or (status == _DRAFT_MEMO_STATUS and not rows and not refunds)):
        return (f"Status {status} with {len(rows)} application row(s); only "
                f"{_CHECKED_MEMO_STATUS} credit memos and {_DRAFT_MEMO_STATUS} ones with "
                "no applications or refunds are measured")
    header_refunds = [r["Id"] for r in refunds if r.get("Id") in idx.header_refund_rows]
    if header_refunds:
        return (f"Status {status}; header-level refund row(s) {', '.join(header_refunds)} "
                f"({_HEADER_REFUND_OBJECT}): refunds are measured at Line Level only")
    for row in rows + refunds:
        cause = _row_cause(idx, row)
        if cause:
            return cause
    return None


def _refund_cause(idx: _Index, refund: dict) -> Optional[str]:
    """Why a refund is unmeasured, or None (todo 522).

    Measured: Processed; no header-level (``CreditMemoRefund``) rows; every row
    measured.
    """
    status = refund.get("Status") or "null"
    if status != _CHECKED_REFUND_STATUS:
        return f"Status {status}; only {_CHECKED_REFUND_STATUS} refunds are measured"
    rows = idx.rows_by_refund.get(refund["Id"], [])
    header_refunds = [r["Id"] for r in rows if r.get("Id") in idx.header_refund_rows]
    if header_refunds:
        return (f"header-level refund row(s) {', '.join(header_refunds)} "
                f"({_HEADER_REFUND_OBJECT}): refunds are measured at Line Level only")
    for row in rows:
        cause = _row_cause(idx, row)
        if cause:
            return cause
    return None


def _links(records: dict[str, list[dict]]) -> list[tuple[str, str, str, dict]]:
    """Every application row as (payment or memo id, kind, invoice id, row)."""
    invoice_of_line = {line["Id"]: line["InvoiceId"] for line in records.get("InvoiceLine", [])}
    memo_of_line = {line["Id"]: line["CreditMemoId"]
                    for line in records.get("CreditMemoLine", [])}
    out = []
    for obj in APP_OBJECTS:
        for row in records.get(obj.name, []):
            target = row.get(obj.target_field)
            iid = invoice_of_line.get(target) if obj.level == "line" else target
            source = row.get(obj.source_field)
            if obj.kind == "payment":
                out.append((source, "payment", iid, row))
            else:
                memo = memo_of_line.get(source) if obj.level == "line" else source
                out.append((memo, "credit memo", iid, row))
    return out


def _unmeasured_causes(records: dict[str, list[dict]], idx: _Index) -> dict[str, str]:
    """Map each unmeasured invoice, payment or credit memo id to the first cause found.

    Own causes come from the allow-list; then an invoice and a payment or credit memo
    joined by an application row (both read) share unmeasuredness, to a fixpoint. A
    linked cause names the neighbour and the origin record. Computed once; every
    balance check asks this map.
    """
    links = _links(records)
    kinds: dict[str, str] = {}
    causes: dict[str, str] = {}
    origins: dict[str, str] = {}  # "<kind> <id>: <cause>" of the record a skip came from

    def own(record_id: str, kind: str, cause: Optional[str]) -> None:
        kinds[record_id] = kind
        if cause:
            causes[record_id] = cause
            origins[record_id] = f"{kind} {record_id}: {cause}"

    for invoice in idx.invoices:
        own(invoice["Id"], "invoice", _invoice_cause(idx, invoice))
    for payment in records.get("Payment", []):
        own(payment["Id"], "payment", _payment_cause(idx, payment))
    for memo in records.get("CreditMemo", []):
        own(memo["Id"], "credit memo", _memo_cause(idx, memo))
    for refund in records.get("Refund", []):
        own(refund["Id"], "refund", _refund_cause(idx, refund))
    pairs = sorted({(source, iid) for source, _, iid, _ in links
                    if source in kinds and kinds.get(iid) == "invoice"})
    changed = True
    while changed:
        changed = False
        for source, iid in pairs:
            for src, dst in ((source, iid), (iid, source)):
                if src in causes and dst not in causes:
                    causes[dst] = f"linked {kinds[src]} {src}; origin {origins[src]}"
                    origins[dst] = origins[src]
                    changed = True
    return causes


def _check_invoice_balance(idx: _Index, causes: dict[str, str]) -> list[dict]:
    out = []
    for invoice in idx.invoices:
        iid = invoice["Id"]
        if iid in causes:
            out.append(_result("invoice_balance", iid, "skip", causes[iid]))
            continue
        total = _dec(invoice.get("TotalAmountWithTax"))
        credits = _zero(invoice.get("NetCreditsApplied"))
        payments = _zero(invoice.get("NetPaymentsApplied"))
        converted = _zero(invoice.get("TotalConvertedNegAmount"))
        balance = _dec(invoice.get("Balance"))
        # A measured invoice shows at most one level; an unpaid one has no rows.
        level = "header" if _evidence(idx, invoice) == {"header"} else "line"
        rec_pay = _net(_invoice_rows(idx, iid, "payment", level))
        rec_cred = _net(_invoice_rows(idx, iid, "credit", level))
        expected = None if total is None else total - credits - payments + converted
        problems = []
        if not _eq(balance, expected):
            problems.append(f"Balance {_fmt(balance)} != TotalAmountWithTax {_fmt(total)} "
                            f"- NetCreditsApplied {_fmt(credits)} - NetPaymentsApplied "
                            f"{_fmt(payments)}{_plus(converted, 'TotalConvertedNegAmount')} "
                            f"= {_fmt(expected)}")
        if not _eq(payments, rec_pay):
            problems.append(f"NetPaymentsApplied {_fmt(payments)} != payment rows {_fmt(rec_pay)}")
        if not _eq(credits, rec_cred):
            problems.append(f"NetCreditsApplied {_fmt(credits)} != credit rows {_fmt(rec_cred)}")
        if problems:
            out.append(_result("invoice_balance", iid, "fail", "; ".join(problems)))
        else:
            out.append(_result("invoice_balance", iid, "pass",
                               f"{_fmt(balance)} = {_fmt(total)} - {_fmt(credits)} - "
                               f"{_fmt(payments)}{_plus(converted)}"))
    return out


def _check_line_balance(idx: _Index, causes: dict[str, str]) -> list[dict]:
    out = []
    for invoice in idx.invoices:
        iid = invoice["Id"]
        if iid in causes:
            out.append(_result("invoice_line_balance", iid, "skip", causes[iid]))
            continue
        # The line check needs line evidence on this invoice. At Header Level the
        # lines kept Balance = LineAmount with both rollups 0 (measured, todo 524):
        # they carry no settlement to check.
        own = _evidence(idx, invoice)
        if own == {"header"}:
            out.append(_result("invoice_line_balance", iid, "skip",
                               f"header level ({_facts(idx, invoice)}); Header Level does "
                               "not roll applications onto invoice lines"))
            continue
        if own != {"line"}:
            out.append(_result("invoice_line_balance", iid, "skip",
                               f"this invoice's own evidence shows no level "
                               f"({_facts(idx, invoice)}); line balances are checked only "
                               "when it is line level alone"))
            continue
        lines = idx.lines_by_invoice.get(iid, [])
        if not lines:
            # A posted invoice always has lines; none read means the lines are missing
            # or not readable, so the line check cannot pass.
            out.append(_result("invoice_line_balance", iid, "fail",
                               "invoice has no lines (none readable)"))
            continue
        for line in lines:  # every line of a measured invoice is measured
            lid = line["Id"]
            subject = f"{iid}/{lid}"
            amount = _dec(line.get("LineAmount"))
            credits = _zero(line.get("NetCreditsApplied"))
            payments = _zero(line.get("NetPaymentsApplied"))
            converted = _zero(line.get("ConvertedNegAmount"))
            balance = _dec(line.get("Balance"))
            rec_pay = _net(idx.line_rows["payment"].get(lid, []))
            rec_cred = _net(idx.line_rows["credit"].get(lid, []))
            expected = None if amount is None else amount - credits - payments + converted
            problems = []
            if not _eq(balance, expected):
                problems.append(f"Balance {_fmt(balance)} != LineAmount {_fmt(amount)} "
                                f"- NetCreditsApplied {_fmt(credits)} - NetPaymentsApplied "
                                f"{_fmt(payments)}{_plus(converted, 'ConvertedNegAmount')} "
                                f"= {_fmt(expected)}")
            if not _eq(payments, rec_pay):
                problems.append(f"NetPaymentsApplied {_fmt(payments)} != "
                                f"PaymentLineInvoiceLine rows {_fmt(rec_pay)}")
            if not _eq(credits, rec_cred):
                problems.append(f"NetCreditsApplied {_fmt(credits)} != "
                                f"CreditMemoLineInvoiceLine rows {_fmt(rec_cred)}")
            if problems:
                out.append(_result("invoice_line_balance", subject, "fail", "; ".join(problems)))
            else:
                out.append(_result("invoice_line_balance", subject, "pass",
                                   f"{_fmt(balance)} = {_fmt(amount)} - {_fmt(credits)} - "
                                   f"{_fmt(payments)}{_plus(converted)}"))
    return out


def _check_payment_balance(records: dict[str, list[dict]], idx: _Index,
                           causes: dict[str, str]) -> list[dict]:
    out = []
    for payment in records.get("Payment", []):
        pid = payment["Id"]
        status = payment.get("Status") or "null"
        if pid in causes:
            out.append(_result("payment_balance", pid, "skip", causes[pid]))
            continue
        rows = idx.rows_by_payment.get(pid, [])
        amount = _dec(payment.get("Amount"))
        applied = _zero(payment.get("NetApplied"))
        refunded = _zero(payment.get("NetRefundApplied"))
        balance = _dec(payment.get("Balance"))
        rec = _net(rows)
        rec_refund = _net(idx.refund_rows.get(pid, []))
        expected = None if amount is None else amount - applied - refunded
        problems = []
        if not _eq(balance, expected):
            problems.append(f"Balance {_fmt(balance)} != Amount {_fmt(amount)} - NetApplied "
                            f"{_fmt(applied)}{_minus(refunded, 'NetRefundApplied')} = "
                            f"{_fmt(expected)}")
        if not _eq(applied, rec):
            problems.append(f"NetApplied {_fmt(applied)} != application rows {_fmt(rec)}")
        if not _eq(refunded, rec_refund):
            problems.append(f"NetRefundApplied {_fmt(refunded)} != RefundLinePayment rows "
                            f"{_fmt(rec_refund)}")
        if problems:
            out.append(_result("payment_balance", pid, "fail",
                               f"Status {status}; " + "; ".join(problems)))
        else:
            out.append(_result("payment_balance", pid, "pass",
                               f"Status {status}; {_fmt(balance)} = {_fmt(amount)} - "
                               f"{_fmt(applied)}{_minus(refunded)}"))
    return out


def _check_memo_balance(records: dict[str, list[dict]], idx: _Index,
                        causes: dict[str, str]) -> list[dict]:
    out = []
    for memo in records.get("CreditMemo", []):
        mid = memo["Id"]
        status = memo.get("Status") or "null"
        if mid in causes:
            out.append(_result("credit_memo_balance", mid, "skip", causes[mid]))
            continue
        total = _dec(memo.get("TotalAmountWithTax"))
        applied = _zero(memo.get("NetCreditsApplied"))
        refunded = _zero(memo.get("NetRefundsApplied"))
        balance = _dec(memo.get("Balance"))
        rec = _net(idx.rows_by_memo.get(mid, []))
        rec_refund = _net(idx.refund_rows.get(mid, []))
        expected = None if total is None else total - applied - refunded
        problems = []
        if not _eq(balance, expected):
            problems.append(f"Balance {_fmt(balance)} != TotalAmountWithTax {_fmt(total)} - "
                            f"NetCreditsApplied {_fmt(applied)}"
                            f"{_minus(refunded, 'NetRefundsApplied')} = {_fmt(expected)}")
        if not _eq(applied, rec):
            problems.append(f"NetCreditsApplied {_fmt(applied)} != application rows {_fmt(rec)}")
        if not _eq(refunded, rec_refund):
            problems.append(f"NetRefundsApplied {_fmt(refunded)} != CreditMemoLineRefund rows "
                            f"{_fmt(rec_refund)}")
        if problems:
            out.append(_result("credit_memo_balance", mid, "fail",
                               f"Status {status}; " + "; ".join(problems)))
        else:
            out.append(_result("credit_memo_balance", mid, "pass",
                               f"Status {status}; {_fmt(balance)} = {_fmt(total)} - "
                               f"{_fmt(applied)}{_minus(refunded)}"))
    return out


def _check_refund_balance(records: dict[str, list[dict]], idx: _Index,
                          causes: dict[str, str]) -> list[dict]:
    """One result per refund: ``Balance = Amount - NetApplied``, and ``NetApplied``
    equals the net of its rows on any payment or credit memo line (todo 522)."""
    out = []
    for refund in records.get("Refund", []):
        rid = refund["Id"]
        if rid in causes:
            out.append(_result("refund_balance", rid, "skip", causes[rid]))
            continue
        amount = _dec(refund.get("Amount"))
        applied = _zero(refund.get("NetApplied"))
        balance = _dec(refund.get("Balance"))
        rec = _net(idx.rows_by_refund.get(rid, []))
        expected = None if amount is None else amount - applied
        problems = []
        if not _eq(balance, expected):
            problems.append(f"Balance {_fmt(balance)} != Amount {_fmt(amount)} - NetApplied "
                            f"{_fmt(applied)} = {_fmt(expected)}")
        if not _eq(applied, rec):
            problems.append(f"NetApplied {_fmt(applied)} != refund rows {_fmt(rec)}")
        what = f"{refund.get('Type') or 'null'} refund"
        if problems:
            out.append(_result("refund_balance", rid, "fail", f"{what}; " + "; ".join(problems)))
        else:
            out.append(_result("refund_balance", rid, "pass",
                               f"{what}; {_fmt(balance)} = {_fmt(amount)} - {_fmt(applied)}"))
    return out


def _check_write_off(idx: _Index, causes: dict[str, str]) -> list[dict]:
    """One result per invoice with a WriteOffStatus or a write-off credit memo (todo 521).

    Measured on 264 (Line Level): the write-off action makes one Posted memo per
    invoice for its open balance, tax included, applies it to the open lines, and
    sets ``WriteOffTotalChargeAmount`` to that amount.
    """
    out = []
    for invoice in idx.invoices:
        iid = invoice["Id"]
        status = invoice.get("WriteOffStatus")
        memos = idx.write_off_memos.get(iid, [])
        if not status and not memos:
            continue
        if iid in causes:
            out.append(_result("invoice_write_off", iid, "skip", causes[iid]))
            continue
        if "header" in _evidence(idx, invoice):
            # The balance checks cover the memo as a credit; the write-off's own
            # shape was measured at Line Level only.
            out.append(_result("invoice_write_off", iid, "skip",
                               f"header level ({_facts(idx, invoice)}); a write-off is "
                               "measured at Line Level only"))
            continue
        charge = _zero(invoice.get("WriteOffTotalChargeAmount"))
        if not memos:
            out.append(_result("invoice_write_off", iid, "fail",
                               f"WriteOffStatus {status}, WriteOffTotalChargeAmount "
                               f"{_fmt(charge)}, but no write-off credit memo was read"))
            continue
        memo = memos[0]  # a measured invoice has at most one
        mid = memo["Id"]
        line_ids = {line["Id"] for line in idx.lines_by_invoice.get(iid, [])}
        applied = _net(r for r in idx.rows_by_memo.get(mid, [])
                       if r.get("InvoiceLineId") in line_ids)
        total = _dec(memo.get("TotalAmountWithTax"))
        problems = []
        if status != _WRITE_OFF_STATUS:
            problems.append(f"write-off credit memo {mid} but WriteOffStatus "
                            f"{status or 'null'}")
        if not _eq(charge, total):
            problems.append(f"WriteOffTotalChargeAmount {_fmt(charge)} != credit memo {mid} "
                            f"TotalAmountWithTax {_fmt(total)}")
        if not _eq(applied, total):
            problems.append(f"credit memo {mid} rows on this invoice {_fmt(applied)} != "
                            f"its TotalAmountWithTax {_fmt(total)}")
        if problems:
            out.append(_result("invoice_write_off", iid, "fail", "; ".join(problems)))
        else:
            out.append(_result("invoice_write_off", iid, "pass",
                               f"WriteOffStatus {status}; {_fmt(charge)} written off by credit "
                               f"memo {mid}, applied to this invoice"))
    return out


def _schedule_cause(schedule: dict, items: list[dict]) -> Optional[str]:
    """Why a payment schedule is unmeasured, or None (todo 523)."""
    status = schedule.get("Status") or "null"
    if status not in _CHECKED_SCHEDULE_STATUSES:
        return (f"Status {status}; only {', '.join(_CHECKED_SCHEDULE_STATUSES)} payment "
                "schedules are measured (a payment run needs a payment gateway)")
    for item in items:
        item_status = item.get("Status") or "null"
        if item_status not in _CHECKED_SCHEDULE_ITEM_STATUSES:
            return (f"item {item['Id']} Status {item_status}; only "
                    f"{' and '.join(_CHECKED_SCHEDULE_ITEM_STATUSES)} items are measured")
        if item.get("PaymentId"):
            return (f"item {item['Id']} names payment {item['PaymentId']}; its effect on "
                    "the schedule is not measured")
    return None


def _check_payment_schedules(records: dict[str, list[dict]]) -> list[dict]:
    """One result per payment schedule asked for: its rollups against its items."""
    items_by_schedule: dict[str, list[dict]] = {}
    for item in records.get("PaymentScheduleItem", []):
        items_by_schedule.setdefault(item.get("PaymentScheduleId"), []).append(item)
    out = []
    for schedule in records.get("PaymentSchedule", []):
        sid = schedule["Id"]
        items = items_by_schedule.get(sid, [])
        cause = _schedule_cause(schedule, items)
        if cause:
            out.append(_result("payment_schedule", sid, "skip", cause))
            continue
        live = sum((_zero(i.get("RequestedAmount")) for i in items
                    if i.get("Status") != _CANCELED_SCHEDULE_ITEM_STATUS), Decimal(0))
        canceled = sum((_zero(i.get("RequestedAmount")) for i in items
                        if i.get("Status") == _CANCELED_SCHEDULE_ITEM_STATUS), Decimal(0))
        total = _dec(schedule.get("TotalRequestedAmount"))
        item_amount = _zero(schedule.get("TotalPaymentScheduleItemAmount"))
        canceled_amount = _zero(schedule.get("TotalCanceledAmount"))
        available = _dec(schedule.get("AvailableRequestedAmount"))
        remaining = _zero(schedule.get("RemainingAmountToBeProcessed"))
        processed = _zero(schedule.get("TotalProcessedAmount"))
        expected_available = None if total is None else total - item_amount
        problems = []
        if not _eq(item_amount, live):
            problems.append(f"TotalPaymentScheduleItemAmount {_fmt(item_amount)} != items "
                            f"{_fmt(live)}")
        if not _eq(canceled_amount, canceled):
            problems.append(f"TotalCanceledAmount {_fmt(canceled_amount)} != Canceled items "
                            f"{_fmt(canceled)}")
        if not _eq(available, expected_available):
            problems.append(f"AvailableRequestedAmount {_fmt(available)} != "
                            f"TotalRequestedAmount {_fmt(total)} - {_fmt(item_amount)} = "
                            f"{_fmt(expected_available)}")
        if not _eq(remaining, item_amount - processed):
            problems.append(f"RemainingAmountToBeProcessed {_fmt(remaining)} != "
                            f"{_fmt(item_amount)} - TotalProcessedAmount {_fmt(processed)}")
        if total is not None and item_amount > total:
            problems.append(f"items {_fmt(item_amount)} exceed TotalRequestedAmount "
                            f"{_fmt(total)}")
        status = schedule.get("Status")
        if problems:
            out.append(_result("payment_schedule", sid, "fail",
                               f"Status {status}; " + "; ".join(problems)))
        else:
            out.append(_result("payment_schedule", sid, "pass",
                               f"Status {status}; {len(items)} item(s); requested "
                               f"{_fmt(total)}, in items {_fmt(item_amount)}, canceled "
                               f"{_fmt(canceled_amount)}, to process {_fmt(remaining)}"))
    return out


def run_checks(records: dict[str, list[dict]], expect_level: str = "auto") -> dict:
    """Run every check on fetched (or recorded) rows. Pure: no org access."""
    if expect_level not in ("auto",) + LEVELS:
        raise VerifyError(f"expect_level must be auto, line or header (got {expect_level!r})")
    idx = _index(records)
    if expect_level == "auto":
        level, source = _detect_level(idx)
    else:
        level, source = expect_level, "argument"
    causes = _unmeasured_causes(records, idx)
    results = (
        _check_level(idx, level, source)
        + _check_invoice_balance(idx, causes)
        + _check_line_balance(idx, causes)
        + _check_payment_balance(records, idx, causes)
        + _check_memo_balance(records, idx, causes)
        + _check_write_off(idx, causes)
        + _check_refund_balance(records, idx, causes)
        + _check_payment_schedules(records)
    )
    failed = sorted({r["check"] for r in results if r["status"] == "fail"},
                    key=CHECK_NAMES.index)
    balance = [r for r in results if r["check"] in BALANCE_CHECKS]
    return {
        "ok": not failed,
        "checked": sum(1 for r in balance if r["status"] != "skip"),
        "skipped": sum(1 for r in balance if r["status"] == "skip"),
        "level": level,
        "level_source": source,
        "invoice_ids": [r["Id"] for r in records.get("Invoice", [])],
        "payment_ids": [r["Id"] for r in records.get("Payment", [])],
        "credit_memo_ids": [r["Id"] for r in records.get("CreditMemo", [])],
        "refund_ids": [r["Id"] for r in records.get("Refund", [])],
        "payment_schedule_ids": [r["Id"] for r in records.get("PaymentSchedule", [])],
        "failed_checks": failed,
        "checks": results,
    }


def render_text(report: dict) -> str:
    level, source = report["level"], report["level_source"]
    lines = [f"Level: {level} ({source})" if level else f"Level: {source}"]
    for r in report["checks"]:
        lines.append(f"{r['status'].upper():4} {r['check']:20} {r['subject']}: {r['detail']}")
    counts = f"{report['checked']} checked, {report['skipped']} skipped"
    if not report["ok"]:
        lines.append(f"RESULT: fail ({', '.join(report['failed_checks'])}; {counts})")
    elif report["checked"]:
        lines.append(f"RESULT: pass ({counts})")
    else:
        lines.append(f"RESULT: pass (no balances checked; {report['skipped']} skipped)")
    return "\n".join(lines)
