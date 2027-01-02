#!/usr/bin/env python3
r"""Price lines through one pricing procedure with no quote record (read-only).

Wraps ``runSalesforceHeadlessPricing``: builds the ``pricingData`` the action
needs from a small request file, adds the inputs the procedure fails or prices
to zero without, runs it in one request and prints each line's result. Nothing
is saved (``persistContext`` false) and no quote changes. Use it to check a
clone's golden numbers before you make it the default, or to compare two
procedures. Each procedure needs an active version.

Inputs the helper fills in when the request does not carry them:

* ``Pricebook`` and ``CurrencyIsoCode`` on the header AND on every line. A header value that is
  absent or not a non-empty string takes ``--pricebook`` / ``--currency`` (default USD); a header that
  still has no price book or currency exits 2 before any query, as does an option given as an empty
  string. A line keeps its own value, else takes the header's. Without them ListPrice is empty and
  NetUnitPrice is 0.
* ``ProductSellingModel`` on a line without one, read from the org: the line's
  ``PricebookEntry`` model, else the one model of the ``Product``'s active entries
  in the line's price book and currency (the book alone in a single-currency org). Without it the line
  prices to 0 with an empty ListPrice and no failure. These checks run only on such a line, each exit
  2: no model, several, no entry or product, a ``PricebookEntry``, ``Product`` or
  ``Pricebook`` that is present but not 15 or 18 letters and digits, a ``CurrencyIsoCode`` that is
  present but not a non-empty string, or an entry that is inactive or names another product, price
  book or currency (no currency in a single-currency org) than the line. A line that carries a model
  is sent as given, a nested ``SalesTransactionItem`` is not filled, and whether the model itself is
  active is not checked.
* ``EndDate`` = ``StartDate`` + term - 1 day for a line with ``SubscriptionTerm``
  and ``SubscriptionTermUnit``. An end date a full year out counts one term too
  many.
* ``SalesTransactionItemSource`` (a per-line string) and ``PeriodBoundary``
  ``Anniversary``; dates as date-times.

Request file (JSON): ``{"header": {...}, "lines": [{...}, ...]}``. Keys are
context attribute names (``Product``, ``PricebookEntry``, ``ProductSellingModel``, ``Quantity``,
``UnitPrice``, ``Discount``, ``SubscriptionTerm``, ``SubscriptionTermUnit``,
``SellingModelType``, ``PricingTermUnit``, ...).

Auth is the ``sf`` CLI (``--target-org`` is the SF alias, never the CCI alias).

    python3 "<skill_dir>/scripts/run_headless_pricing.py" --target-org <sf_alias> \
        --procedure <PricingProcedureApiName> --request lines.json \
        --pricebook <Pricebook2 Id> --currency USD --start-date 2026-11-26

Org access: reads.

Exit codes: 0 no failure found (read any ``WARNING:`` lines); 1 a call failed, the org has no such context
definition or mapping, the action reported a failure, or the price waterfall reports a failed line (the
``FAILED:`` lines on stderr say which); 2 a request file that is unreadable or not the documented shape (a
``header`` object and a ``lines`` list of objects, a numeric ``SubscriptionTerm``), a header with no price book
or currency once the options are applied, ``--pricebook`` or ``--currency`` given as an empty string, a line
without a selling model whose model cannot be found (none, several, or neither a ``PricebookEntry`` nor a
``Product`` on the line), whose ``PricebookEntry``, ``Product``, ``Pricebook`` or ``CurrencyIsoCode`` is present
but no id or currency, or whose entry is inactive or names another product, book or currency than the line, bad
arguments, no ``sf`` CLI, or no connection or sign-in to the org. ``WARNING:`` lines on stderr (printed whether
or not a line failed; exit unchanged) mean the waterfall was missing or named fewer lines than were priced, so a
failure inside it could not be checked for those lines.
"""

import argparse
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    from expression_sets._client import (  # noqa: E402
        DEFAULT_API_VERSION,
        ExpressionSetClientError,
        Transport,
        eprint,
        exit_code,
        soql_literal,
    )
    from expression_sets._options import OneOrg  # noqa: E402
finally:
    sys.dont_write_bytecode = _no_bytecode

CONTEXT_DEFINITION = "RLM_SalesTransactionContext"
MAPPING_TITLE = "quoteentitiesmapping"
RESULT_TAGS = ("ListPrice", "NetUnitPrice", "NetTotalPrice", "PricingTermCount")


def _datetime(value: Any) -> str:
    """A bare date fails proration ('StartDate and EndDate are required')."""
    text = str(value)
    return text if "T" in text else f"{text}T00:00:00.000Z"


def _whole(term: Any) -> int:
    """A term as a whole number; 1.5 is refused, not cut to 1."""
    number = float(term)
    if number != number or number in (float("inf"), float("-inf")) or number != int(number):
        raise ValueError(f"{term!r} is not a whole number")
    if number < 1:
        raise ValueError(f"{term!r} is not a positive term")
    return int(number)


def end_date_for_term(start: str, term: int, unit: str) -> Optional[str]:
    """``start`` + term - 1 day, for a term in Annual/Years or Months (else None)."""
    d0 = datetime.fromisoformat(str(start).replace("Z", "")[:10]).date()
    u = str(unit or "").lower()
    if u in ("annual", "years", "year"):
        months = 12 * _whole(term)
    elif u in ("months", "month"):
        months = _whole(term)
    else:
        return None
    y, m = divmod(d0.month - 1 + months, 12)
    year, month = d0.year + y, m + 1
    if not 1 <= year <= 9999:
        raise ValueError(f"the end date falls in year {year}")
    day = d0.day
    while True:  # clamp the day to the month length
        try:
            d1 = date(year, month, day)
            break
        except ValueError:
            day -= 1
    return (d1 - timedelta(days=1)).isoformat()


def build_pricing_data(request: Dict[str, Any], *, pricebook: Optional[str],
                       currency: str, start_date: str) -> Dict[str, Any]:
    """The ``pricingData`` object: a root SalesTransaction with a line array."""
    if not isinstance(request, dict):
        raise ExpressionSetClientError(
            'The request file must be a JSON object: {"header": {...}, "lines": [{...}]}.')
    header = request.get("header")
    header = {} if header is None else header
    lines_in = request.get("lines")
    lines_in = [] if lines_in is None else lines_in
    if not isinstance(header, dict):
        raise ExpressionSetClientError('"header" must be a JSON object.')
    if not isinstance(lines_in, list) or not all(isinstance(x, dict) for x in lines_in):
        raise ExpressionSetClientError('"lines" must be a list of JSON objects.')
    for flag, option in (("--currency", currency), ("--pricebook", pricebook)):
        if option == "":
            raise ExpressionSetClientError(f"{flag} is empty; pass a value or leave {flag} out.")
    header = dict(header)
    for key, option in (("CurrencyIsoCode", currency), ("Pricebook", pricebook)):
        value = header.get(key)  # a null or empty header value prices the lines at 0: the option instead
        if option and not (isinstance(value, str) and value):
            header[key] = option
    # Before any query: without both the lines price at 0.
    for key, flag in (("Pricebook", "--pricebook"), ("CurrencyIsoCode", "--currency")):
        value = header.get(key)
        if not (isinstance(value, str) and value):
            raise ExpressionSetClientError(
                f"The header has no {key}: set {key} on the header or pass {flag}.")
    header["businessObjectType"] = "Quote"
    lines: List[Dict[str, Any]] = []
    for n, raw in enumerate(lines_in, start=1):
        line = dict(raw)
        for key in ("CurrencyIsoCode", "Pricebook"):  # a key the line omits: the header's
            line.setdefault(key, header[key])
        line.setdefault("StartDate", start_date)
        if (not line.get("EndDate") and line.get("SubscriptionTerm")
                and line.get("SubscriptionTermUnit")):
            try:
                end = end_date_for_term(line["StartDate"], line["SubscriptionTerm"],
                                        line["SubscriptionTermUnit"])
            except (TypeError, ValueError, ArithmeticError) as exc:
                raise ExpressionSetClientError(
                    f"Line {n}: cannot derive EndDate from StartDate {line['StartDate']!r} and "
                    f"SubscriptionTerm {line['SubscriptionTerm']!r} ({exc}); use a numeric term "
                    "and a YYYY-MM-DD start date, or set EndDate on the line explicitly.") from exc
            if not end:
                raise ExpressionSetClientError(
                    f"Line {n}: cannot derive EndDate for SubscriptionTermUnit "
                    f"{line['SubscriptionTermUnit']!r} (supported: Annual, Years, Months); "
                    "set EndDate on the line explicitly.")
            line["EndDate"] = end
        line["StartDate"] = _datetime(line["StartDate"])
        if line.get("EndDate"):
            line["EndDate"] = _datetime(line["EndDate"])
        line.setdefault("SalesTransactionItemSource", f"HEADLESS_LINE_{n}")
        line.setdefault("PeriodBoundary", "Anniversary")
        line["businessObjectType"] = "QuoteLineItem"
        lines.append(line)
    header["SalesTransactionItem"] = lines
    return {"SalesTransaction": header}


def _in_list(ids: List[str]) -> str:
    return ", ".join(f"'{soql_literal(i)}'" for i in sorted(set(ids)))


def _is_id(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9]{15}(?:[A-Za-z0-9]{3})?", value) is not None


# Every character str.splitlines breaks at, written as its escape: a diagnostic stays one line.
_LINE_BREAKS = {ord(c): c.encode("unicode_escape").decode("ascii")
                for c in "\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029"}


def _one_line(text: str) -> str:
    return text.translate(_LINE_BREAKS)


def _missing_columns(exc: ExpressionSetClientError) -> List[str]:
    """The columns an ``INVALID_FIELD`` reply names as missing ("No such column 'X' on entity ...").

    Only the reply's messages are read: the error text and the messages echo the query, so a field
    it selects is in them whichever column the org refused.
    """
    try:
        rows = json.loads(exc.body or "")
    except (TypeError, ValueError):
        return []
    rows = rows if isinstance(rows, list) else [rows]
    return [m.group(1) for r in rows
            if isinstance(r, dict) and r.get("errorCode") == "INVALID_FIELD"
            for m in [re.search(r"No such column '([^']+)'", str(r.get("message") or ""))] if m]


def _select_entries(transport: Transport, columns: List[str], where: str,
                    with_currency: bool = True) -> "tuple[List[Dict[str, Any]], bool]":
    """``PricebookEntry`` rows with ``columns``, plus ``CurrencyIsoCode`` where the org has it;
    returns the rows and whether it has it. A single-currency org has no such field: every
    entry is in its one currency."""
    def query(cols: List[str]) -> str:
        return "SELECT " + ", ".join(cols) + " FROM PricebookEntry WHERE " + where
    if with_currency:
        try:
            return transport.soql(query(columns + ["CurrencyIsoCode"])), True
        except ExpressionSetClientError as exc:
            if "CurrencyIsoCode" not in _missing_columns(exc):
                raise
    return transport.soql(query(columns)), False


def _entry_conflicts(row: Dict[str, Any], line: Dict[str, Any], with_currency: bool) -> List[str]:
    """How a line's own ``PricebookEntry`` disagrees with the line: inactive, or another product,
    price book or currency than the line names."""
    found = [] if row.get("IsActive") else ["it is inactive"]
    for field, key in (("Product2Id", "Product"), ("Pricebook2Id", "Pricebook")):
        if key in line and str(row.get(field))[:15] != line[key][:15]:
            found.append(f"its {field} is {row.get(field)}, the line's {key} {line[key]}")
    if with_currency and "CurrencyIsoCode" in line and row.get("CurrencyIsoCode") != line["CurrencyIsoCode"]:
        found.append(f"its CurrencyIsoCode is {row.get('CurrencyIsoCode')}, the line's "
                     f"{line['CurrencyIsoCode']}")
    return found


def fill_selling_models(transport: Transport, pricing_data: Dict[str, Any]) -> List[str]:
    """Set ``ProductSellingModel`` on each line that lacks it, from the org; returns the
    lines it could not fill (empty list = every line has one). ``pricing_data`` is what
    ``build_pricing_data`` returns: every line carries a ``Pricebook`` and ``CurrencyIsoCode``.

    A line without it prices to 0 with an empty ListPrice and no failure. The model
    comes from the line's ``PricebookEntry`` (a line that omits ``Product`` also takes the
    entry's, for the same reason); a line without one takes the single
    selling model of the ``Product``'s active entries in the line's price book and
    currency (its own, else the header's, as ``build_pricing_data`` sets them). No model,
    several, or neither field on the line is reported, not guessed, and so is a
    key that is present but invalid, and an entry that is inactive or names another product,
    price book or currency than the line. Whether the selling model itself is active is not checked.
    """
    header = pricing_data["SalesTransaction"]
    lines = header["SalesTransactionItem"]
    todo = [(n, line) for n, line in enumerate(lines, start=1)
            if not line.get("ProductSellingModel")]
    if not todo:
        return []
    # A key that is present is checked, whatever its value; only an omitted key is left out.
    # Before any query: a value goes into SOQL or is compared by its first 15 characters.
    bad = [f"{where}: {key} {json.dumps(item[key])} is not a record id (15 or 18 letters and "
           f"digits); set {key} to the record's id." if key != "CurrencyIsoCode" else
           f"{where}: CurrencyIsoCode {json.dumps(item[key])} is not a currency code; set it to "
           "one, such as USD."
           for where, item in [(f"Line {n}", line) for n, line in todo]
           for key in ("PricebookEntry", "Product", "Pricebook", "CurrencyIsoCode")
           if key in item and not (_is_id(item[key]) if key != "CurrencyIsoCode"
                                   else isinstance(item[key], str) and item[key])]
    if bad:
        return bad
    pbe_ids = [line["PricebookEntry"] for _, line in todo if "PricebookEntry" in line]
    product_ids = [line["Product"] for _, line in todo
                   if "PricebookEntry" not in line and "Product" in line]
    by_pbe: Dict[str, Dict[str, Any]] = {}
    multi_currency = True
    if pbe_ids:
        rows, multi_currency = _select_entries(
            transport, ["Id", "ProductSellingModelId", "Product2Id", "Pricebook2Id", "IsActive"],
            f"Id IN ({_in_list(pbe_ids)})")
        for r in rows:
            by_pbe[str(r.get("Id"))[:15]] = r
    entries: List[Dict[str, Any]] = []
    if product_ids:
        entries, multi_currency = _select_entries(
            transport, ["Product2Id", "Pricebook2Id", "ProductSellingModelId", "ProductSellingModel.Name"],
            f"IsActive = true AND ProductSellingModelId != null AND Product2Id IN ({_in_list(product_ids)})",
            with_currency=multi_currency)  # False once the entry query found a single-currency org
    problems: List[str] = []
    fix = "set ProductSellingModel (or PricebookEntry) on the line"
    for n, line in todo:
        pbe = line.get("PricebookEntry")
        if "PricebookEntry" in line:
            row = by_pbe.get(str(pbe)[:15])
            conflicts = _entry_conflicts(row, line, multi_currency) if row else []
            if not row:
                problems.append(f"Line {n}: no PricebookEntry {pbe} in the org; {fix}.")
            elif conflicts:
                problems.append(f"Line {n}: PricebookEntry {pbe} does not fit the line: "
                                f"{'; '.join(conflicts)}; use an active entry for the line's "
                                "product, price book and currency, or set ProductSellingModel.")
            elif not row.get("ProductSellingModelId"):
                problems.append(f"Line {n}: PricebookEntry {pbe} has no ProductSellingModel; {fix}.")
            else:
                line["ProductSellingModel"] = row["ProductSellingModelId"]
                line.setdefault("Product", row["Product2Id"])  # without it the line also prices to 0
            continue
        product = line.get("Product")
        if "Product" not in line:
            problems.append(f"Line {n}: no ProductSellingModel, PricebookEntry or Product to find one.")
            continue
        book = line["Pricebook"]
        models: Dict[str, str] = {}
        for r in entries:
            if (str(r.get("Product2Id"))[:15] == product[:15]
                    and str(r.get("Pricebook2Id"))[:15] == book[:15]
                    and (not multi_currency or r.get("CurrencyIsoCode") == line.get("CurrencyIsoCode"))):
                psm = r.get("ProductSellingModel")
                models[r["ProductSellingModelId"]] = (
                    psm.get("Name") if isinstance(psm, dict) else None) or "?"
        if len(models) == 1:
            line["ProductSellingModel"] = next(iter(models))
        elif not models:
            where = f"price book {book}"
            if multi_currency:
                where += f", {line.get('CurrencyIsoCode')}"
            problems.append(f"Line {n}: Product {product} has no active PricebookEntry with a "
                            f"selling model in {where}; {fix}.")
        else:
            names = ", ".join(f"{k} ({v})" for k, v in sorted(models.items()))
            problems.append(f"Line {n}: Product {product} has {len(models)} selling models in "
                            f"price book {book}: {names}; {fix}.")
    return problems


def resolve_context_ids(transport: Transport, definition_id: Optional[str] = None,
                        mapping_id: Optional[str] = None) -> "tuple[str, str]":
    """The sales transaction context definition id and its QuoteEntitiesMapping id.
    An id passed in is kept; only the missing one is looked up."""
    cd = definition_id
    if not cd:
        rows = transport.soql(
            "SELECT Id FROM ContextDefinition WHERE DeveloperName = "
            f"'{soql_literal(CONTEXT_DEFINITION)}'")
        cd = rows[0].get("Id") if rows else None
        if not cd:
            raise ExpressionSetClientError(f"No ContextDefinition {CONTEXT_DEFINITION}.")
    if mapping_id:
        return cd, mapping_id
    maps = transport.soql(
        "SELECT Id, Title FROM ContextMapping WHERE ContextDefinitionVersion."
        f"ContextDefinitionId = '{soql_literal(cd)}'")
    for m in maps:
        if (m.get("Title") or "").replace(" ", "").replace("_", "").lower() == MAPPING_TITLE:
            return cd, m["Id"]
    raise ExpressionSetClientError(
        "No QuoteEntitiesMapping on the context definition; pass --context-mapping-id.")


def build_action_body(procedure: str, definition_id: str, mapping_id: str,
                      pricing_data: Dict[str, Any]) -> Dict[str, Any]:
    return {"inputs": [{
        "contextDefinitionId": definition_id, "contextMappingId": mapping_id,
        "pricingProcedureId": procedure, "pricingData": json.dumps(pricing_data),
        "skipDiscovery": True, "isSkipWaterfall": True, "persistContext": False,
        "useSessionScopedContext": False, "displayContext": False, "taggedData": False,
    }]}


def _parse(value: Any) -> Any:
    """The response carries these as JSON strings; accept either form."""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _pricing_result(response: Any) -> Dict[str, Any]:
    """``outputValues.pricingResult`` of the first result, parsed; {} for any other shape."""
    item = response[0] if isinstance(response, list) and response else {}
    out = item.get("outputValues") if isinstance(item, dict) else None
    result = _parse(out.get("pricingResult")) if isinstance(out, dict) else None
    return result if isinstance(result, dict) else {}


def _entries(value: Any) -> List[Any]:
    """A result tag holds a list of entries, one entry, or a JSON string of either."""
    value = _parse(value)
    return value if isinstance(value, list) else [value] if value else []


def line_results(response: Any) -> List[Dict[str, Any]]:
    """One dict per priced line (payload order): the result tags and dataPath."""
    result = _pricing_result(response)
    rows: Dict[str, Dict[str, Any]] = {}
    for tag in RESULT_TAGS:
        for e in _entries(result.get(tag)):
            path = e.get("dataPath") if isinstance(e, dict) else None
            if isinstance(path, list):  # live shape: ["CTX_Quote_1", "CTX_QuoteLineItem_2"]
                path = "/".join(str(p) for p in path)
            if path and "QuoteLineItem" in str(path):
                rows.setdefault(path, {})[tag] = e.get("value")
    ordered = sorted(rows.items(), key=lambda kv: int(str(kv[0]).rsplit("_", 1)[-1])
                     if str(kv[0]).rsplit("_", 1)[-1].isdigit() else 0)
    return [dict(v, dataPath=k) for k, v in ordered]


def _waterfall_values(response: Any) -> List[Any]:
    """Each ``PriceWaterFall`` entry with its JSON ``value`` parsed: (entry, value) pairs."""
    pairs = []
    for e in _entries(_pricing_result(response).get("PriceWaterFall")):
        value = _parse(e.get("value")) if isinstance(e, dict) else None
        pairs.append((e, value))
    return pairs


def _error_text(err: Any) -> str:
    """``errorCode[: message]`` from an error object, or a list of them (first one)."""
    if isinstance(err, list):
        err = err[0] if err else None
    if isinstance(err, dict):
        code = err.get("errorCode") or err.get("statusCode") or "failed"
        return f"{code}" + (f": {err['message']}" if err.get("message") else "")
    return str(err) if err else "failed"


def _has_error(err: Any) -> bool:
    """True for an error with content; an empty object or list, as a null sample
    may carry (``{"errorCode": null, "message": null}``), is not one."""
    if isinstance(err, list):
        return any(_has_error(x) for x in err)
    if isinstance(err, dict):
        return bool(err.get("errorCode") or err.get("statusCode") or err.get("message"))
    return bool(err)


def _waterfall_line(entry: Any, value: Dict[str, Any]) -> Optional[str]:
    """The line a waterfall entry belongs to: the value's ``lineItemId`` (or ``id``),
    else the last element of the entry's ``dataPath``; None when it names neither."""
    line = value.get("lineItemId") or value.get("id")
    if not line and isinstance(entry, dict):
        path = entry.get("dataPath")
        line = path[-1] if isinstance(path, list) and path else path
    return str(line) if line else None


def waterfall_failures(response: Any) -> List[str]:
    """One message per line the price waterfall reports as failed.

    A line can fail inside the procedure while the action still reports
    ``isSuccess`` true, no ``errors`` and an empty ``pricingProcessErrors``: the only
    trace is a ``PriceWaterFall`` entry whose JSON ``value`` has ``success`` false and
    an ``error`` with a code and message (``END_DATE_MISSING`` on a Term Defined line
    with no end date and no term). The line's result tags are still there, so a
    price built from them looks priced. A value that carries an ``error`` fails
    whatever its ``success`` says (an empty error object is not an error), and so does
    an entry with ``isSuccess`` false or ``errors``. The line is named by the value's
    ``lineItemId``, which echoes the request's ``SalesTransactionItemSource``
    (``HEADLESS_LINE_<n>`` unless set).
    """
    messages: List[str] = []
    for e, value in _waterfall_values(response):
        v = value if isinstance(value, dict) else {}
        line = _waterfall_line(e, v) or "?"
        success = v.get("success")
        if success is False or str(success).lower() == "false" or _has_error(v.get("error")):
            message = f"line {line}: {_error_text(v.get('error'))}"
        elif isinstance(e, dict) and (e.get("isSuccess") is False or _has_error(e.get("errors"))):
            message = f"line {line}: {_error_text(e.get('errors'))}"
        else:
            continue
        if message not in messages:
            messages.append(message)
    return messages


def waterfall_warnings(response: Any) -> List[str]:
    """Why the waterfall check could not see every line (warnings, not failures).

    The action can return no waterfall, or one that names fewer lines than were
    priced; a line that failed only inside the missing part cannot be detected.
    """
    pairs = [(e, v) for e, v in _waterfall_values(response) if isinstance(v, dict)]
    if not pairs:
        return ["no readable price waterfall in the response, so a line that failed only "
                "inside it cannot be seen; check PricingTermCount on Term Defined lines"]
    ids = {_waterfall_line(e, v) for e, v in pairs} - {None}
    covered = len(ids)
    priced = len(line_results(response))
    if covered < priced:
        return [f"the price waterfall names {covered} of {priced} priced lines; a line "
                "that failed only inside the waterfall cannot be seen for the others"]
    return []


def response_problems(response: Any) -> List[str]:
    """Why a response is not a clean pricing run (empty list = clean).

    An action can fail inside an HTTP 200: ``isSuccess`` false, ``errors`` set,
    ``pricingProcessErrors`` alongside partial line results, or a line the
    ``PriceWaterFall`` reports as failed. All of these must fail the run, whatever
    the output format, so a scripted golden-number check cannot pass on a failed or
    partial price.
    """
    item = response[0] if isinstance(response, list) and response else None
    if not isinstance(item, dict):
        return ["the action returned no result"]
    problems: List[str] = []
    if item.get("isSuccess") is False:
        problems.append("the action reported isSuccess=false")
    if item.get("errors"):
        problems.append(f"action errors: {item['errors']}")
    out = item.get("outputValues")
    perrors = _parse(out.get("pricingProcessErrors")) if isinstance(out, dict) else None
    if perrors:
        problems.append(f"pricingProcessErrors: {perrors}")
    if not line_results(response):
        problems.append("no line results")
    for message in waterfall_failures(response):
        problems.append(f"price waterfall: {message}")
    return problems


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--target-org", action=OneOrg, required=True, help="SF CLI alias/username.")
    p.add_argument("--procedure", required=True, help="Pricing procedure API name.")
    p.add_argument("--request", required=True, help="JSON file: {header, lines}.")
    p.add_argument("--pricebook",
                   help="Pricebook2 Id for a header whose Pricebook is absent or empty "
                        "(a line that omits Pricebook takes the header's).")
    p.add_argument("--currency", default="USD",
                   help="CurrencyIsoCode for a header whose CurrencyIsoCode is absent or empty (default USD).")
    p.add_argument("--start-date", default=date.today().isoformat(),
                   help="Default line StartDate (default: today, local date; use the org's date if it differs).")
    p.add_argument("--context-definition-id", help="Use this context definition (default: looked up).")
    p.add_argument("--context-mapping-id", help="Use this context mapping (default: the definition's "
                   "QuoteEntitiesMapping).")
    p.add_argument("--api-version", default=DEFAULT_API_VERSION)
    p.add_argument("--print-request", action="store_true",
                   help="Print the action body and stop (reads the org; no pricing call).")
    p.add_argument("--json", action="store_true", help="Print the raw response.")
    args = p.parse_args(argv)

    try:
        request = json.loads(Path(args.request).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        eprint("Error: could not read the request file: " + _one_line(str(exc)))
        return 2
    try:
        data = build_pricing_data(request, pricebook=args.pricebook,
                                  currency=args.currency, start_date=args.start_date)
    except ExpressionSetClientError as exc:
        eprint(f"Error: {exc}")
        return 2
    t = Transport(args.target_org, args.api_version)
    try:
        missing = fill_selling_models(t, data)
        if missing:
            for msg in missing:  # one physical line each: a value from the request or org may hold a line break
                eprint("Error: " + _one_line(msg))
            return 2
        cd, cm = resolve_context_ids(t, args.context_definition_id, args.context_mapping_id)
        body = build_action_body(args.procedure, cd, cm, data)
        if args.print_request:
            print(json.dumps(body, indent=2))
            return 0
        response = t.connect("POST", "actions/standard/runSalesforceHeadlessPricing", body)
    except ExpressionSetClientError as exc:
        eprint(f"FAILED: {_one_line(str(exc))}")  # the formatted error spans lines
        return exit_code(exc)
    problems = response_problems(response)
    if args.json:
        print(json.dumps(response, indent=2))
    for msg in problems:
        eprint("FAILED: " + _one_line(msg))  # the org's message may hold a line break
    for msg in waterfall_warnings(response):
        eprint(f"WARNING: {msg}")
    if not args.json:
        for n, r in enumerate(line_results(response), start=1):
            cells = "  ".join(f"{k}={r.get(k)}" for k in RESULT_TAGS)
            print(f"line {n}: {cells}")
        if problems:
            eprint("Rerun with --json to read the raw response.")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
