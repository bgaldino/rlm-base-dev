#!/usr/bin/env python3
"""Verify a backdated asset change all the way to the invoice.

One scenario per run, on one account:

1. Build a backdated asset (``<skill_dir>/scripts/build_quote_to_asset.py``), or take one
   with ``--asset``.
2. Invoice it through today and post the invoice, so periods are already billed.
3. Run the backdated action through the same invocable action (or Connect
   resource, for swap/upgrade/downgrade) that ``RLM_ARC_Assets`` calls.
   ``--order`` instead continues from an order you created in the UI.
4. Fill the order's billing/shipping fields, activate it, and wait for its
   billing schedules.
5. Invoice the new schedules through today and post. A negative invoice must
   post as a credit memo.
6. Check: every new schedule starts on the effective date, the invoice lines
   start there, and the net amount equals quantity change x period amount x
   elapsed periods (within the currency's rounding, per line).

Scenarios
---------
amend-up       +1 from the effective date
amend-down     -1 from the effective date (asset built with quantity 2)
cancel         cancel from the effective date
renew-expired  renew an asset whose term ended before the effective date
renew-early    renew an active asset early (Override) from the effective date; the unused
               rest of the current term is refunded. --renewal-ramp-years N makes the
               renewal a Yearly ramp (rampOptionsDetails), as the flow's ramp option does
billing-frequency  zero-quantity field amendment that changes the billing frequency
               (--to-frequency, default Quarterly): Help's only route on an active
               subscription; Billing credits the old cadence and starts the new one
transfer       move the asset's full quantity to --target-account
swap           replace with --to-sku (swap)
upgrade        replace with --to-sku (upgrade)
downgrade      replace with --to-sku (downgrade)
rollback       backdated +1, bill it, then try to roll it back. Help (Transaction
               Rollbacks Considerations): only future-dated transactions that haven't
               started can be rolled back, so the PASS condition is the platform's refusal

Help (264, "Backdate Asset Transactions"): amend, renew and cancel can be
backdated for standard and ramped assets; transfer and swap for standard
assets only. Use a plain term product (default QB-API-PROD), billed monthly,
with an effective date on the 1st so periods align.

Usage
-----
    python3 "<skill_dir>/scripts/verify_backdated_billing.py" --target-org <sf-alias> \\
        --scenario cancel --account "Apex Dynamics"

Add ``--dry-run`` to print the steps of that run and send nothing.

Org access: writes.

Exit codes:
    0  the scenario passed; or --prepare-only built and invoiced the asset and printed the next command. A dry run's
       0 means only that the plan printed
    1  a step, a read or a check failed, in a dry run too, as with no sign-in
    2  a refused argument, such as a date that is not on the calendar, or an sf CLI that cannot be started (one
       line on stderr)
"""
import argparse
import datetime as dt
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True
try:
    from build_quote_to_asset import (  # noqa: E402
        API, OneOrg, OrgArgumentParser, StepError, create_order, sf_apex, sf_query, sf_rest, soql_str, wait_for_calculation,
        parse_args as parse_builder_args,
    )
    from soql_literal import is_record_id  # noqa: E402
finally:  # a process that imports this file keeps its own setting
    sys.dont_write_bytecode = _no_bytecode

TODAY = dt.date.today()
BUILDER = str(HERE / "build_quote_to_asset.py")
SCENARIOS = ("amend-up", "amend-down", "cancel", "renew-expired", "renew-early", "billing-frequency", "transfer",
             "swap", "upgrade", "downgrade", "rollback")
SWAPS = ("swap", "upgrade", "downgrade")
POLL = 10
INVOICE_DRAFT = {"Draft", "Split Draft"}
INVOICE_POSTED = {"Posted", "Split Posted"}
INVOICE_FAILED = {"Error", "Split Error"}


def log(msg):
    print(f"  {msg}", flush=True)


def positive_int(v):
    n = int(v)
    if n < 1:
        raise argparse.ArgumentTypeError(f"{v} isn't a positive whole number")
    return n


def quantities(v):
    qs = [float(x) for x in v.split(",")]
    if any(q < 1 for q in qs):
        raise argparse.ArgumentTypeError(f"{v}: every segment quantity must be 1 or more")
    return qs


def wait(what, fn, timeout):
    deadline = time.time() + timeout
    while time.time() < deadline:
        got = fn()
        if got:
            return got
        time.sleep(POLL)
    raise StepError(f"timed out after {timeout}s waiting for {what}")


def iso_dt(day):
    return f"{day.isoformat()}T00:00:00.000Z"


def months_between(start, end):
    """Monthly periods from ``start`` through the period containing ``end``."""
    return (end.year - start.year) * 12 + end.month - start.month + 1


TERM_MONTHS = {"Month": 1, "Quarter": 3, "Semi-Annual": 6, "Year": 12}


def periods_started(effective, today, unit, term):
    """Billing periods (billed in advance) that have started from ``effective`` through ``today``.

    A UI swap/upgrade gives the incoming line its product's own billing frequency
    (measured: Annual), so periods aren't always months. Assumes every period starts
    on the effective date and bills the full period amount: a calendar-aligned
    boundary or a prorated short period fails the check (never a false PASS).
    """
    months = TERM_MONTHS.get(unit)
    if not months:
        return None
    length = months * (term or 1)
    return max(0, -(-months_between(effective, today) // length))


def default_effective(today):
    """The 1st of the month two months before ``today``'s month."""
    m = today.month - 3
    return dt.date(today.year + m // 12, m % 12 + 1, 1)


def soql_ids(ids):
    return ",".join(soql_str(i) for i in ids)


# ----------------------------------------------------------------------
# Records
# ----------------------------------------------------------------------
def account_id(org, name):
    rows = sf_query(org, f"SELECT Id FROM Account WHERE Name = {soql_str(name)}")
    if len(rows) != 1:
        raise StepError(f"expected one account named {name!r}, found {len(rows)}")
    return rows[0]["Id"]


def assets(org, acct, sku):
    return sf_query(org, "SELECT Id, Quantity, LifecycleStartDate, LifecycleEndDate FROM Asset "
                         f"WHERE AccountId = {soql_str(acct)} AND Product2.StockKeepingUnit = {soql_str(sku)} "
                         "ORDER BY CreatedDate")


def builder_command(org, account, sku, start, end, quantity, ramp_years=0, ramp_quantities=None, ramp_kind="line"):
    cmd = [sys.executable, BUILDER, "--target-org", org, "--accounts", account, "--sku", sku,
           "--start", start.isoformat(), "--end", end.isoformat(), "--quantity", str(quantity),
           "--billing-frequency", "Monthly", "--skip-usage-verify"]
    if ramp_years:
        cmd += ["--ramp-years", str(ramp_years), "--ramp-quantities", ",".join(str(q) for q in ramp_quantities),
                "--ramp-kind", ramp_kind]
    return cmd


def build_asset(org, account, acct, sku, start, end, quantity, ramp_years=0, ramp_quantities=None, ramp_kind="line"):
    if assets(org, acct, sku):
        raise StepError(f"{account} already has a {sku} asset; pass --asset or use another account")
    cmd = builder_command(org, account, sku, start, end, quantity, ramp_years, ramp_quantities, ramp_kind)
    log(f"build        {sku} x{quantity} {start} -> {end}")
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if p.returncode:
        raise StepError(f"asset build failed:\n{p.stdout[-1500:]}{p.stderr[-500:]}")
    rows = assets(org, acct, sku)
    if not rows:
        raise StepError("asset build reported success but no asset exists")
    return rows[-1]["Id"]


def account_orders(org, acct):
    return [r["Id"] for r in sf_query(org, f"SELECT Id FROM Order WHERE AccountId = {soql_str(acct)}")]


def schedules(org, order_ids):
    if not order_ids:
        return []
    return sf_query(org, "SELECT Id, Status, Quantity, BillingScheduleStartDate, BillingScheduleEndDate, "
                         "NextBillingDate, BillingPeriodAmount, TotalAmount, BilledAmount, CancellationDate, "
                         f"ReferenceEntityId, ReferenceEntityItemId, BillingTermUnit, BillingTerm, BillingScheduleGroupId, UsageResourceId FROM BillingSchedule WHERE ReferenceEntityId IN ({soql_ids(order_ids)}) "
                         "ORDER BY CreatedDate")


def line_skus(org, order_ids, scheds):
    """Schedule id -> the SKU of the order line it bills (via OrderItemDetail if so)."""
    ids = soql_ids(order_ids)
    sku = {r["Id"]: (r.get("Product2") or {}).get("StockKeepingUnit") for r in sf_query(
        org, f"SELECT Id, Product2.StockKeepingUnit FROM OrderItem WHERE OrderId IN ({ids})")}
    for r in sf_query(org, f"SELECT Id, OrderItemId FROM OrderItemDetail WHERE OrderItem.OrderId IN ({ids})"):
        sku[r["Id"]] = sku.get(r["OrderItemId"])
    return {s["Id"]: sku.get(s["ReferenceEntityItemId"]) for s in scheds}


def line_starts(org, order_ids, scheds):
    """Schedule id -> the start date of the order line it bills (via OrderItemDetail if so)."""
    ids = soql_ids(order_ids)
    start = {r["Id"]: r["ServiceDate"] for r in sf_query(
        org, f"SELECT Id, ServiceDate FROM OrderItem WHERE OrderId IN ({ids})")}
    for r in sf_query(org, f"SELECT Id, OrderItemId FROM OrderItemDetail WHERE OrderItem.OrderId IN ({ids})"):
        start[r["Id"]] = start.get(r["OrderItemId"])
    return {s["Id"]: dt.date.fromisoformat(start[s["ReferenceEntityItemId"]])
            for s in scheds if start.get(s["ReferenceEntityItemId"])}


def complete_schedules(org, order_ids, zero_lines=False):
    """The orders' schedules once EVERY billable order line has one, else None.

    Schedules appear asynchronously after activation and one at a time, so "any
    schedule exists" would let a transfer's target or a swap's incoming line go
    unchecked. Matched per line, not by count per order. A schedule's
    ReferenceEntityItemId is either the OrderItem or one of its OrderItemDetail
    records (measured: a swap order had one of each), so details are mapped back to
    their line. Zero-quantity lines bill nothing and aren't waited for.
    """
    ids = soql_ids(order_ids)
    # zero_lines: a field amendment's only line is quantity 0, and it does bill.
    nonzero = "" if zero_lines else " AND Quantity != 0"
    lines = {r["Id"] for r in sf_query(org, f"SELECT Id FROM OrderItem WHERE OrderId IN ({ids}){nonzero}")}
    if not lines:
        return None
    detail = {r["Id"]: r["OrderItemId"] for r in sf_query(
        org, f"SELECT Id, OrderItemId FROM OrderItemDetail WHERE OrderItem.OrderId IN ({ids})")}
    rows = schedules(org, order_ids)
    covered = {detail.get(s["ReferenceEntityItemId"], s["ReferenceEntityItemId"]) for s in rows}
    if not lines <= covered:
        return None
    # A line can carry more than one schedule; take the set only once a further poll
    # finds no new ones.
    time.sleep(POLL)
    again = schedules(org, order_ids)
    return again if {s["Id"] for s in again} == {s["Id"] for s in rows} else None


# ----------------------------------------------------------------------
# Billing
# ----------------------------------------------------------------------
def invoice_lines(org, invoice_id):
    return sf_query(org, "SELECT BillingScheduleId, BillingScheduleGroupId, ChargeAmount, InvoiceLineStartDate, "
                         "InvoiceLineEndDate "
                         f"FROM InvoiceLine WHERE InvoiceId = {soql_str(invoice_id)} AND Type = 'Charge' "
                         "ORDER BY InvoiceLineStartDate")


def bill_through_today(org, sched_rows, tag):
    """Generate and post the invoice(s) for every schedule due by today; return them.

    Generate rejects the WHOLE request when any schedule is already billed past the
    target date ("don't meet the filter criteria for invoice creation"), so only
    schedules whose NextBillingDate is on or before today are sent. Only invoices
    created after the request are taken, so an older Draft on the same schedules
    isn't posted in their place.
    """
    # Usage-resource schedules (UsageResourceId set) bill through usage rating, not
    # through this run: measured, a QB-DB order's three resource schedules got no lines.
    due = [s["Id"] for s in sched_rows
           if s["Status"] == "ReadyForInvoicing" and s["NextBillingDate"] and not s.get("UsageResourceId")
           and dt.date.fromisoformat(s["NextBillingDate"]) <= TODAY]
    if not due:
        raise StepError(f"{tag}: no billing schedule is due by {TODAY}")
    # Margin for clock skew between this machine and the org; an older Draft would also
    # need lines on these just-due schedules, which a previous run would have posted.
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=60)).strftime("%Y-%m-%dT%H:%M:%SZ")
    resp = sf_rest(org, f"/services/data/{API}/commerce/invoicing/invoices/collection/actions/generate",
                   "POST", {"billingScheduleIds": due, "action": "Draft", "invoiceDate": TODAY.isoformat(),
                            "targetDate": TODAY.isoformat(), "correlationId": tag})
    if not isinstance(resp, dict) or not resp.get("success"):
        raise StepError(f"{tag}: generate failed: {json.dumps(resp)[:400]}")

    # Billing can net schedules of one group into lines with no BillingScheduleId
    # (measured: a ramped renewal's Year-1 charge and its refund of the current term),
    # so a due schedule counts as drafted by its own line or by its group's.
    group = {s["Id"]: s.get("BillingScheduleGroupId") for s in sched_rows}
    groups = sorted({group[d] for d in due if group.get(d)})

    def drafted():
        """Draft invoice ids once every due schedule has a Draft line (generate can split)."""
        where = f"BillingScheduleId IN ({soql_ids(due)})"
        if groups:
            where = f"({where} OR BillingScheduleGroupId IN ({soql_ids(groups)}))"
        rows = sf_query(org, f"SELECT InvoiceId, BillingScheduleId, BillingScheduleGroupId, Invoice.Status FROM "
                             f"InvoiceLine WHERE {where} AND Invoice.CreatedDate >= {since}")
        bad = [r["InvoiceId"] for r in rows if r["Invoice"]["Status"] in INVOICE_FAILED]
        if bad:
            raise StepError(f"{tag}: generated invoice {bad[0]} is in error")
        drafts = [r for r in rows if r["Invoice"]["Status"] in INVOICE_DRAFT]
        own = {r["BillingScheduleId"] for r in drafts}
        netted = {r["BillingScheduleGroupId"] for r in drafts if not r["BillingScheduleId"]}
        if all(d in own or group.get(d) in netted for d in due):
            return sorted({r["InvoiceId"] for r in drafts})
        return None
    invs = wait(f"{tag} draft invoice(s) for every due schedule", drafted, 300)
    resp = sf_rest(org, f"/services/data/{API}/commerce/invoicing/invoices/collection/actions/post",
                   "POST", {"invoiceIds": invs, "correlationId": f"{tag}-post"})
    if not isinstance(resp, dict) or not resp.get("success"):
        raise StepError(f"{tag}: post failed: {json.dumps(resp)[:400]}")

    def posted():
        rows = sf_query(org, "SELECT Id, InvoiceNumber, Status, TotalAmount, Balance FROM Invoice "
                             f"WHERE Id IN ({soql_ids(invs)})")
        bad = [r for r in rows if r["Status"] in INVOICE_FAILED]
        if bad:
            raise StepError(f"{tag}: invoice {bad[0]['Id']} is {bad[0]['Status']} after post")
        return rows if len(rows) == len(invs) and all(r["Status"] in INVOICE_POSTED for r in rows) else None
    out = []
    for row in wait(f"{tag} posted invoice(s)", posted, 300):
        memo = None
        if row["TotalAmount"] < 0:
            def credited():
                r = sf_query(org, "SELECT CreditMemoNumber, Status, TotalAmount FROM CreditMemo "
                                  f"WHERE ReferenceEntityId = {soql_str(row['Id'])}")
                return r[0] if r else None
            memo = wait(f"{tag} credit memo", credited, 300)

            # The memo is applied to the invoice a moment after it posts; until then the
            # invoice still shows its full negative balance.
            def settled():
                r = sf_query(org, f"SELECT Balance FROM Invoice WHERE Id = {soql_str(row['Id'])}")
                return r if r and r[0]["Balance"] == 0 else None
            try:
                row["Balance"] = wait(f"{tag} credit memo applied", settled, 120)[0]["Balance"]
            except StepError:
                row["Balance"] = sf_query(org, f"SELECT Balance FROM Invoice WHERE Id = {soql_str(row['Id'])}")[0]["Balance"]
        lines = invoice_lines(org, row["Id"])
        log(f"invoice      {row['InvoiceNumber']} {row['TotalAmount']:.2f} ({len(lines)} line(s), balance "
            f"{row['Balance']})" + (f" -> credit memo {memo['CreditMemoNumber']} {memo['TotalAmount']:.2f} "
                                    f"{memo['Status']}" if memo else ""))
        out.append({"id": row["Id"], "number": row["InvoiceNumber"], "total": row["TotalAmount"],
                    "balance": row["Balance"], "lines": lines, "memo": memo})
    return out


# ----------------------------------------------------------------------
# Orders
# ----------------------------------------------------------------------
def prepare_and_activate(org, order_id):
    """Fill the fields backdated-change orders need, then activate.

    The asset-action APIs copy neither the account's addresses nor a bill-to
    contact, and activation refuses an order without billing address + bill-to
    contact (runbook: backdated-asset-lifecycle.md).
    """
    status = sf_query(org, f"SELECT Status FROM Order WHERE Id = {soql_str(order_id)}")
    if not status:
        raise StepError(f"order {order_id} not found")
    if status[0]["Status"] == "Activated":
        log(f"activated    {order_id} (already)")
        return
    out = sf_apex(org, f"""
Order o = [SELECT Id, AccountId, Status FROM Order WHERE Id = {soql_str(order_id)}];
Account a = [SELECT BillingStreet, BillingCity, BillingState, BillingPostalCode, BillingCountry,
             ShippingStreet, ShippingCity, ShippingState, ShippingPostalCode, ShippingCountry,
             (SELECT Id FROM Contacts ORDER BY CreatedDate LIMIT 1) FROM Account WHERE Id = :o.AccountId];
if (a.Contacts.isEmpty()) {{ System.debug('ERR=account has no contact for BillToContactId'); return; }}
Boolean ship = a.ShippingStreet != null;
o.BillToContactId = a.Contacts[0].Id;
o.BillingStreet = a.BillingStreet; o.BillingCity = a.BillingCity; o.BillingState = a.BillingState;
o.BillingPostalCode = a.BillingPostalCode; o.BillingCountry = a.BillingCountry;
o.ShippingStreet = ship ? a.ShippingStreet : a.BillingStreet; o.ShippingCity = ship ? a.ShippingCity : a.BillingCity;
o.ShippingState = ship ? a.ShippingState : a.BillingState;
o.ShippingPostalCode = ship ? a.ShippingPostalCode : a.BillingPostalCode;
o.ShippingCountry = ship ? a.ShippingCountry : a.BillingCountry;
update o;
o.Status = 'Activated';
update o;
System.debug('STATUS=' + [SELECT Status FROM Order WHERE Id = :o.Id].Status);
""")
    vals = dict(l.split("=", 1) for l in out if "=" in l)
    if vals.get("ERR"):
        raise StepError(f"order {order_id}: {vals['ERR']}")
    if vals.get("STATUS") != "Activated":
        raise StepError(f"order {order_id} did not activate (Status={vals.get('STATUS')})")
    log(f"activated    {order_id}")


def wait_for_order(org, record_id):
    """An action can return a Quote; turn it into an order the way the UI does."""
    if record_id.startswith("801"):
        # Re-read the id: a 15-character --order would never match the 18-character ids
        # every query returns.
        rows = sf_query(org, f"SELECT Id, Status FROM Order WHERE Id = {soql_str(record_id)}")
        if not rows:
            raise StepError(f"order {record_id} not found")
        if rows[0]["Status"] != "Activated":
            wait_for_calculation(org, rows[0]["Id"], 300, POLL)
        return rows[0]["Id"]
    wait(f"quote {record_id} pricing", lambda: sf_query(
        org, f"SELECT Id FROM Quote WHERE Id = {soql_str(record_id)} AND CalculationStatus LIKE 'Completed%'"), 300)
    order = create_order(org, record_id, 300, POLL)
    wait_for_calculation(org, order, 300, POLL)
    log(f"order        {order} (from quote {record_id})")
    return order


def invocable(org, name, inputs):
    resp = sf_rest(org, f"/services/data/{API}/actions/standard/{name}", "POST", {"inputs": [inputs]})
    first = resp[0] if isinstance(resp, list) and resp else resp
    if not isinstance(first, dict) or not first.get("isSuccess"):
        raise StepError(f"{name}: {json.dumps(first)[:500]}")
    return first.get("outputValues") or {}


def pricebook_entry(org, sku, currency, model_name):
    rows = sf_query(org, "SELECT Id, Product2Id, UnitPrice FROM PricebookEntry WHERE IsActive = true "
                         f"AND Product2.StockKeepingUnit = {soql_str(sku)} AND CurrencyIsoCode = {soql_str(currency)} "
                         f"AND ProductSellingModel.Name = {soql_str(model_name)} AND Pricebook2.IsStandard = true")
    if not rows:
        raise StepError(f"no active standard-pricebook entry for {sku} / {currency} / {model_name}")
    return rows[0]


def run_action(org, scenario, asset, effective, args):
    """Run the backdated action; return the order ids to activate, in order."""
    if scenario in ("amend-up", "amend-down", "rollback"):
        out = invocable(org, "initiateAmendment", {
            "amendAssetIds": [asset], "amendStartDate": iso_dt(effective),
            "quantityChange": -1 if scenario == "amend-down" else 1, "amendOutputType": "Order"})
        return [wait_for_order(org, out["amendRecordId"])]
    if scenario == "cancel":
        out = invocable(org, "initiateCancellation", {
            "cancelAssetIds": [asset], "cancelStartDate": iso_dt(effective), "cancelOutputType": "Order"})
        return [wait_for_order(org, out["cancelRecordId"])]
    if scenario == "renew-expired":
        out = invocable(org, "initiateRenewal", {
            "renewAssetIds": [asset], "renewOutputType": "Order",
            # Required for an expired asset: without it the platform answers "Select
            # Override Renewal Term to renew expired or future-dated assets".
            "renewStartDate": iso_dt(effective),
            "renewEndDate": iso_dt(effective.replace(year=effective.year + 1) - dt.timedelta(days=1))})
        return [wait_for_order(org, out["renewRecordId"])]
    if scenario == "billing-frequency":
        out = invocable(org, "initiateAmendment", {
            "amendAssetIds": [asset], "amendStartDate": iso_dt(effective), "quantityChange": 0,
            "amendOutputType": "Quote"})
        quote = out["amendRecordId"]
        wait(f"quote {quote} pricing", lambda: sf_query(
            org, f"SELECT Id FROM Quote WHERE Id = {soql_str(quote)} AND CalculationStatus LIKE 'Completed%'"), 300)
        line = sf_query(org, f"SELECT Id, QuoteActionId FROM QuoteLineItem WHERE QuoteId = {soql_str(quote)}")
        if len(line) != 1:
            raise StepError(f"billing-frequency needs a one-line amendment quote, got {len(line)} lines")
        # Measured: Place refuses BillingFrequency on the line ("only when the Quote Action is
        # amend and the Quote Action subtype is FieldAmendment") until the line's QuoteAction
        # says so; initiateAmendment's actionSubtype doesn't offer FieldAmendment. In the UI,
        # editing the field flips it (Help: Manage Assets with Field and Price Amendments).
        # Apex, not a REST PATCH: the PATCH answers 204 with no body, which sf_rest can't parse.
        sf_apex(org, f"update new QuoteAction(Id = {soql_str(line[0]['QuoteActionId'])}, Type = 'Amend', "
                     "Subtype = 'FieldAmendment');")
        resp = sf_rest(org, f"/services/data/{API}/connect/rev/sales-transaction/actions/place", "POST", {
            "pricingPref": "System", "configurationPref": {"configurationMethod": "Skip"},
            "graph": {"graphId": "billingFrequency", "records": [
                {"referenceId": "q", "record": {"attributes": {"type": "Quote", "method": "PATCH", "id": quote}}},
                {"referenceId": "l", "record": {"attributes": {"type": "QuoteLineItem", "method": "PATCH",
                                                               "id": line[0]["Id"]},
                                                "BillingFrequency": args.to_frequency}}]}})
        if not isinstance(resp, dict) or resp.get("errorResponse") or resp.get("isSuccess") is False:
            raise StepError(f"changing the billing frequency failed: {json.dumps(resp)[:400]}")
        return [wait_for_order(org, quote)]
    if scenario == "renew-early":
        years = args.renewal_ramp_years or 1
        inputs = {"renewAssetIds": [asset], "renewOutputType": "Quote", "renewStartDate": iso_dt(effective),
                  "renewEndDate": iso_dt(effective.replace(year=effective.year + years) - dt.timedelta(days=1))}
        if args.renewal_ramp_years:
            inputs["rampOptionsDetails"] = {"segmentType": "Yearly", "durationInMonths": 12 * years}
        out = invocable(org, "initiateRenewal", inputs)
        return [wait_for_order(org, out["renewRecordId"])]
    if scenario == "transfer":
        # Asset.Quantity stays null on these assets; CurrentQuantity carries the count.
        qty = sf_query(org, f"SELECT CurrentQuantity FROM Asset WHERE Id = {soql_str(asset)}")[0]["CurrentQuantity"]
        out = invocable(org, "initiateTransfer", {
            "transferRecords": [{"assetId": asset, "transferQuantity": qty}],
            "transferDate": iso_dt(effective), "outputRecordType": "Order",
            "targetAccountId": account_id(org, args.target_account)})
        # Help: activate the source order first, then the destination order.
        return [wait_for_order(org, out["assetTransferSourceId"]),
                wait_for_order(org, out["assetTransferTargetId"])]
    if scenario in SWAPS:
        a = sf_query(org, "SELECT CurrentQuantity, CurrencyIsoCode, LifecycleEndDate, AccountId FROM Asset "
                          f"WHERE Id = {soql_str(asset)}")[0]
        pbe = pricebook_entry(org, args.to_sku, a["CurrencyIsoCode"], args.selling_model)
        # BillingFrequency is only settable with an explicit BillingTreatment ("Add a Billing
        # Treatment to make sure that you can change the Billing Frequency"). Reuse the
        # outgoing asset's, which the builder picked for this currency.
        treatment = sf_query(org, "SELECT BillingTreatmentId FROM OrderItem WHERE BillingTreatmentId != null "
                                  f"AND Order.AccountId = {soql_str(a['AccountId'])} ORDER BY CreatedDate LIMIT 1")
        if not treatment:
            raise StepError("no billing treatment on the account's original order line")
        body = {"swapStartDate": iso_dt(effective), "outputRecordType": "Quote", "swapGroups": {"groups": [{
            "referenceId": "BD246", "outGroup": {"swapAssets": [{"assetId": asset, "quantity": a["CurrentQuantity"]}]},
            "inGroup": {"graphId": "bd246Swap", "records": [{"referenceId": "refQuoteLine0", "record": {
                "attributes": {"type": "QuoteLineItem", "method": "POST"},
                "Product2Id": pbe["Product2Id"], "PricebookEntryId": pbe["Id"], "UnitPrice": pbe["UnitPrice"],
                "Quantity": str(int(a["CurrentQuantity"])), "StartDate": effective.isoformat(),
                # Without an end date pricing fails: "Specify either the end date or add the
                # Subscription Term and subscription term unit parameters". The incoming
                # product co-terms with the outgoing asset.
                "EndDate": a["LifecycleEndDate"][:10], "BillingFrequency": "Monthly",
                "BillingTreatmentId": treatment[0]["BillingTreatmentId"],
                "PeriodBoundary": "Anniversary"}}]}}]}}
        resp = sf_rest(org, f"/services/data/{API}/revenue/transaction-management/assets/actions/{scenario}",
                       "POST", body)
        rid = resp.get("salesTransactionId") if isinstance(resp, dict) else None
        if not rid:
            raise StepError(f"{scenario}: {json.dumps(resp)[:500]}")
        return [wait_for_order(org, rid)]
    raise StepError(f"unknown scenario {scenario}")


# ----------------------------------------------------------------------
# Checks
# ----------------------------------------------------------------------
def on_segment_boundary(start, anchors):
    """``start`` is a whole number of years after one of ``anchors`` (a ramp segment start)."""
    return any(start > a and start.day == a.day and (months_between(a, start) - 1) % 12 == 0 for a in anchors)


def check(new_scheds, invoices, effective, scale, line_starts=None, ramp_anchors=()):
    """Return a list of failures for the post-change billing.

    Per schedule: it starts on the effective date (or, for a ramp's later segment, on
    its own order line's start), its first invoice line starts there, and its lines
    sum to sign x |BillingPeriodAmount| x the billing periods (of the schedule's own
    term) started since then. When billing nets a group's schedules into lines with
    no BillingScheduleId, the same sum and first-line checks run on the group. The
    expectation comes from the platform's own period amount, so this proves the
    invoice matches the schedule, not the price. Each line is rounded to the
    currency's precision (JPY has none), so half a unit of it is allowed per line.
    """
    fails = []
    lines = [l for inv in invoices for l in inv["lines"]]
    by_sched, netted = {}, {}
    for l in lines:
        if l["BillingScheduleId"]:
            by_sched.setdefault(l["BillingScheduleId"], []).append(l)
        elif l.get("BillingScheduleGroupId"):
            netted.setdefault(l["BillingScheduleGroupId"], []).append(l)
        else:
            fails.append(f"an invoice line from {l['InvoiceLineStartDate']} has neither a schedule nor a group")
    tol = 0.5 * 10 ** -scale
    expected_total = 0.0
    group_expect = {}  # group id -> [expected sum, earliest billable start]
    for s in new_scheds:
        mine = by_sched.get(s["Id"], [])
        if s.get("UsageResourceId"):
            # Billed by usage rating (_shared/validateRatedUsage.apex checks that), never by
            # this run; any line here is unexpected.
            if mine:
                fails.append(f"usage-resource schedule {s['Id']} got invoice lines in this run")
            continue
        if not s["Quantity"]:
            # A zero-quantity line must bill nothing; it isn't waited for, and isn't required.
            billed = sum(l["ChargeAmount"] for l in mine)
            if abs(billed) > tol * max(len(mine), 1):
                fails.append(f"zero-quantity schedule {s['Id']} billed {billed:.2f}")
            continue
        if s["BillingPeriodAmount"] is None:
            fails.append(f"schedule {s['Id']} has no period amount")
            continue
        # The schedule's own dates stay out of the output (CodeQL treats Billing* fields as
        # private); the effective date and the schedule id are enough to look it up.
        start = dt.date.fromisoformat(s["BillingScheduleStartDate"])
        # A ramp's later segment starts on its own boundary, after the effective date:
        # measured, a backdated cancel of a 2-year ramp credits Year-2 from its start, and
        # a ramped renewal's Year-2 starts a year on. Such a schedule must start exactly on
        # its own order line's start (``line_starts``: schedule id -> line ServiceDate);
        # its credit schedules carry no RampIdentifier to go by.
        # Only in ramp mode, and only on a segment boundary: otherwise a change the platform
        # didn't backdate (schedule and line both starting later) would pass as a "segment".
        later_segment = (bool(ramp_anchors) and start > effective and (line_starts or {}).get(s["Id"]) == start
                         and on_segment_boundary(start, ramp_anchors))
        if start != effective and not later_segment:
            fails.append(f"schedule {s['Id']} doesn't start on the effective date {effective}")
        begins = start if later_segment else effective
        # In ramp mode, count to today or the schedule's end, whichever is first: a segment
        # that ended before today bills only up to its end (Codex on #640). Elsewhere every
        # term runs past today, so a schedule ending early must still fail on its amount.
        end = s.get("BillingScheduleEndDate")
        until = min(TODAY, dt.date.fromisoformat(end[:10])) if end and ramp_anchors else TODAY
        periods = periods_started(begins, until, s["BillingTermUnit"], s["BillingTerm"])
        if periods is None:
            fails.append(f"schedule {s['Id']} bills per {s.get('BillingTermUnit')}, which this check doesn't model")
            continue
        expected = (1 if s["Quantity"] > 0 else -1) * abs(s["BillingPeriodAmount"]) * periods
        expected_total += expected
        grp = s.get("BillingScheduleGroupId")
        if periods == 0:
            if mine:
                fails.append(f"schedule {s['Id']} isn't billable by today but was invoiced")
            continue
        if grp and not mine and grp in netted:
            g = group_expect.setdefault(grp, [0.0, begins])
            g[0] += expected
            g[1] = min(g[1], begins)
            continue
        if not mine:
            fails.append(f"schedule {s['Id']} was not invoiced")
            continue
        first = min(l["InvoiceLineStartDate"] for l in mine)
        if dt.date.fromisoformat(first) != begins:
            fails.append(f"schedule {s['Id']}: first invoice line starts {first}, expected {begins}")
        actual = sum(l["ChargeAmount"] for l in mine)
        if abs(actual - expected) > tol * len(mine):
            fails.append(f"schedule {s['Id']} billed {actual:.2f}, expected {expected:.2f} "
                         f"({periods} period(s) since {begins})")
    for grp, (expected, begins) in group_expect.items():
        mine = netted[grp]
        actual = sum(l["ChargeAmount"] for l in mine)
        if abs(actual - expected) > tol * max(len(mine), 1):
            fails.append(f"netted lines of group {grp} billed {actual:.2f}, expected {expected:.2f}")
        first = min(l["InvoiceLineStartDate"] for l in mine)
        if dt.date.fromisoformat(first) != begins:
            fails.append(f"netted lines of group {grp}: first line starts {first}, expected {begins}")
    stray = len(set(by_sched) - {s["Id"] for s in new_scheds}) + len(set(netted) - set(group_expect))
    if stray:
        fails.append(f"invoice lines for {stray} schedule(s) or group(s) outside the change")
    for inv in invoices:
        if inv["total"] < 0 and not inv["memo"]:
            fails.append(f"negative invoice {inv['number']} has no credit memo")
        if inv["total"] < 0 and inv.get("balance") not in (0, 0.0):
            fails.append(f"negative invoice {inv['number']} has balance {inv.get('balance')}, expected 0")
    log(f"check        {len(new_scheds)} new schedule(s), billed {sum(l['ChargeAmount'] for l in lines):.2f}, "
        f"expected {expected_total:.2f}")
    return fails


def state_periods(rows):
    """AssetStatePeriod rows -> [(start, end, quantity)] as dates, in date order."""
    if any(not (r.get("StartDate") and r.get("EndDate")) for r in rows):
        raise StepError("a state period of the ramp asset has no start or end date")
    return sorted((dt.date.fromisoformat(r["StartDate"][:10]), dt.date.fromisoformat(r["EndDate"][:10]),
                   float(r["Quantity"] or 0)) for r in rows)


def check_ramp_cancel(new_scheds, effective, periods):
    """A ramp cancel credits every remaining segment in full, not just the current one.

    Measured: one credit schedule from the effective date and one from each later
    segment's own start, each for minus that segment's quantity and ending where that
    segment ends. ``periods`` are the asset's state periods read before the change.
    Credits are summed per start date, so a missing, partial or duplicated credit fails,
    and a credit ending early fails (the billing check counts ramp periods to a
    schedule's end, so it can't catch that itself).
    """
    def qty_on(d):
        return next((q for s, e, q in periods if s <= d <= e), None)

    def end_of(d):
        return next((e for s, e, q in periods if s <= d <= e), None)

    want = {d: -qty_on(d) for d in {effective} | {s for s, _, _ in periods if s > effective}
            if qty_on(d)}
    got, late = {}, []
    for s in new_scheds:
        if s["Quantity"] and s["Quantity"] < 0 and not s.get("UsageResourceId"):
            d = dt.date.fromisoformat(s["BillingScheduleStartDate"])
            got[d] = got.get(d, 0) + float(s["Quantity"])
            end = s.get("BillingScheduleEndDate")
            if d in want and (not end or dt.date.fromisoformat(end[:10]) != end_of(d)):
                late.append(f"credit {s['Id']} from {d} ends {end}, expected the segment's end {end_of(d)}")
    fails = []
    for d in sorted(set(want) | set(got)):
        if d not in got:
            fails.append(f"the cancel left the ramp segment from {d} uncredited")
        elif d not in want:
            fails.append(f"a credit starts {d}, off the ramp's segment boundaries")
        elif abs(got[d] - want[d]) > 1e-9:
            fails.append(f"the ramp segment from {d} was credited {got[d]:g}, expected {want[d]:g}")
    return fails + late


def check_renewal_ramp(new_scheds, effective, years, qty=None, refund_end=None):
    """A renewal of N years has exactly one renewal schedule per yearly segment, each a full year.

    Measured: Year-1 from the effective date and each later year a year on, each ending
    the day before the next; an early renewal also refunds the current term from the
    effective date to its end (``refund_end``); an expired ramp renews as one unramped
    year (N = 1). Each segment carries ``qty`` (the asset's), and the refund minus it. So
    a renewal missing, duplicating, shortening or re-sizing a segment, or refunding the
    wrong quantity or span, fails. Checked here because ramp billing counts to each
    schedule's own end.
    """
    want = {effective.replace(year=effective.year + k) for k in range(years)}
    got, fails = {}, []
    for s in new_scheds:
        if not s["Quantity"] or s.get("UsageResourceId"):
            continue
        start = dt.date.fromisoformat(s["BillingScheduleStartDate"])
        end = s.get("BillingScheduleEndDate")
        end = dt.date.fromisoformat(end[:10]) if end else None
        if s["Quantity"] > 0:
            got[start] = got.get(start, 0) + 1
            # Segment starts are 1sts (the effective date), so the year arithmetic is safe there.
            year_end = start.replace(year=start.year + 1) - dt.timedelta(days=1) if start in want else None
            if start in want and end != year_end:
                fails.append(f"renewal segment {s['Id']} from {start} ends {end}, expected {year_end}")
            if qty is not None and abs(float(s["Quantity"]) - float(qty)) > 1e-9:
                fails.append(f"renewal segment {s['Id']} has quantity {s['Quantity']:g}, expected {float(qty):g}")
        elif refund_end is not None:
            if start != effective or end != refund_end:
                fails.append(f"refund {s['Id']} runs {start}..{end}, expected {effective}..{refund_end}")
            if qty is not None and abs(float(s["Quantity"]) + float(qty)) > 1e-9:
                fails.append(f"refund {s['Id']} has quantity {s['Quantity']:g}, expected {-float(qty):g}")
    fails += [f"the renewal has no segment from {d}" for d in sorted(want - set(got))]
    fails += [f"a renewal schedule starts {d}, off the {years}-year segment starts" for d in sorted(set(got) - want)]
    fails += [f"the renewal has {n} schedules from {d}, expected one" for d, n in sorted(got.items()) if n > 1]
    return fails


FREQUENCY_MONTHS = {"Monthly": 1, "Quarterly": 3, "Semi-Annual": 6, "Annual": 12}


def check_frequency(new_scheds, to_frequency, from_frequency="Monthly"):
    """A billing-frequency change credits the old cadence and bills the new one.

    Measured Monthly -> Quarterly: the outgoing schedule is Month/1, the incoming
    Quarter/1. Compared in months, so Month/3 and Quarter/1 are the same cadence.
    """
    def months(s):
        unit = TERM_MONTHS.get(s.get("BillingTermUnit"))
        return unit * int(s.get("BillingTerm") or 1) if unit else None
    fails = []
    for s in new_scheds:
        if not s["Quantity"] or s.get("UsageResourceId"):
            continue
        want, side = ((FREQUENCY_MONTHS[to_frequency], "incoming") if s["Quantity"] > 0
                      else (FREQUENCY_MONTHS[from_frequency], "outgoing"))
        if months(s) != want:
            fails.append(f"{side} schedule {s['Id']} bills every {s.get('BillingTerm')} {s.get('BillingTermUnit')}, "
                         f"expected {to_frequency if s['Quantity'] > 0 else from_frequency}")
    return fails


def check_quantities(scenario, new_scheds, before_qty):
    """The change moves the quantity the scenario asked for, not just in the right direction.

    The amount check derives everything from each schedule's own quantity, so an amend of
    +2 or a cancel of half the quantity would otherwise pass. ``before_qty`` is the asset's
    CurrentQuantity before the change; None (UI mode, read after the change) checks only
    the amend's +/-1. Ramp cancels and renewals have their own segment checks. With
    --asset it's today's quantity, so an asset whose quantity changed since the effective
    date fails here (built assets don't).
    """
    plus = sum(float(s["Quantity"]) for s in new_scheds
               if s["Quantity"] and s["Quantity"] > 0 and not s.get("UsageResourceId"))
    minus = sum(float(s["Quantity"]) for s in new_scheds
                if s["Quantity"] and s["Quantity"] < 0 and not s.get("UsageResourceId"))
    want = {"amend-up": (1, 0), "amend-down": (0, -1)}.get(scenario)
    if want is None and before_qty is not None:
        q = float(before_qty)
        want = {"cancel": (0, -q), "renew-expired": (q, 0), "renew-early": (q, -q),
                "billing-frequency": (q, -q), "transfer": (q, -q), "swap": (q, -q),
                "upgrade": (q, -q), "downgrade": (q, -q)}.get(scenario)
    if want is None or (abs(plus - want[0]) < 1e-9 and abs(minus - want[1]) < 1e-9):
        return []
    return [f"{scenario} moved quantity +{plus:g}/{minus:g}, expected +{want[0]:g}/{want[1]:g}"]


def check_term_ends(scenario, new_scheds, effective, term_end):
    """Each schedule of a plain change runs to the end of the term it changes.

    Measured on every plain scenario: credits, amendments, transfers, swaps and frequency
    changes end on the asset's pre-change LifecycleEndDate (``term_end``); a renewal's
    schedule runs exactly a year from the effective date. The amount check counts only to
    today, so without this a shortened schedule would pass (Codex on #640).
    """
    year_end = effective.replace(year=effective.year + 1) - dt.timedelta(days=1)
    fails = []
    for s in new_scheds:
        if not s["Quantity"] or s.get("UsageResourceId"):
            continue
        want = year_end if scenario.startswith("renew") and s["Quantity"] > 0 else term_end
        end = s.get("BillingScheduleEndDate")
        if not end or dt.date.fromisoformat(end[:10]) != want:
            fails.append(f"schedule {s['Id']} ends {end}, expected {want}")
    return fails


def check_swap_products(new_scheds, skus, from_sku, to_sku):
    """A swap's outgoing schedule bills the asset's product, the incoming one ``to_sku``."""
    fails = []
    for s in new_scheds:
        if not s["Quantity"] or s.get("UsageResourceId"):
            continue
        want = to_sku if s["Quantity"] > 0 else from_sku
        if skus.get(s["Id"]) != want:
            fails.append(f"{'incoming' if s['Quantity'] > 0 else 'outgoing'} schedule {s['Id']} bills "
                         f"{skus.get(s['Id'])}, expected {want}")
    return fails


def check_ramp_amend(new_scheds, effective, periods=()):
    """A ramp amendment changes only the segment it falls in, to that segment's end (measured).

    Later segments get zero-quantity schedules, so a nonzero schedule starting after the
    effective date fails, and so does one ending before its segment ends (``periods``: the
    state periods read before the change), which ramp billing would otherwise accept.
    """
    seg_end = next((e for s, e, _ in periods if s <= effective <= e), None)
    fails = []
    for s in new_scheds:
        if not s["Quantity"] or s.get("UsageResourceId"):
            continue
        if dt.date.fromisoformat(s["BillingScheduleStartDate"]) > effective:
            fails.append(f"schedule {s['Id']} changes a later ramp segment")
            continue
        end = s.get("BillingScheduleEndDate")
        if seg_end and (not end or dt.date.fromisoformat(end[:10]) != seg_end):
            fails.append(f"schedule {s['Id']} ends {end}, expected the segment's end {seg_end}")
    return fails


def check_shape(scenario, new_scheds, order_account, acct):
    """The change must look like the scenario: right accounts, right signs.

    Without this, UI mode would PASS an order of another sign class (an amend +1 run as
    --scenario cancel) or one on another account. Signs can't tell cancel from
    amend-down, amend-up from renew, or swap from upgrade/downgrade.
    """
    fails = []
    orders = list(order_account)
    if order_account[orders[0]] != acct:
        fails.append(f"order {orders[0]} is not on the asset's account")
    if scenario == "transfer" and (len(orders) != 2 or order_account[orders[1]] == acct):
        fails.append("a transfer needs a target order on another account")
    signs = sorted(1 if s["Quantity"] > 0 else -1 for s in new_scheds
                   if s["Quantity"] and not s.get("UsageResourceId"))
    want = {"amend-up": "positive", "renew-expired": "positive", "amend-down": "negative", "cancel": "negative"}
    if scenario == "renew-early":
        # Measured: the renewal's segment(s), plus one refund of the current term's unused rest.
        if signs.count(-1) != 1 or signs.count(1) < 1:
            fails.append(f"renew-early needs one refund (-) and at least one renewal (+) schedule, got signs {signs}")
    elif scenario in want:
        ok = signs and all(x == (1 if want[scenario] == "positive" else -1) for x in signs)
        if not ok:
            fails.append(f"{scenario} needs only {want[scenario]} schedules, got signs {signs}")
    elif scenario in SWAPS + ("transfer", "billing-frequency") and signs != [-1, 1]:
        fails.append(f"{scenario} needs one outgoing (-) and one incoming (+) schedule, got signs {signs}")
    if scenario == "transfer" and not fails:
        out = [s for s in new_scheds if s["Quantity"] < 0][0]
        if order_account[out["ReferenceEntityId"]] != acct:
            fails.append("the transfer's negative schedule is not on the source account")
    return fails


def scenario_defaults(scenario, effective, years=1):
    """Asset term and quantity each scenario needs; ``years`` > 1 for a ramp."""
    if scenario == "renew-expired":
        # effective is a 1st, so shifting it whole years is always a valid date.
        return effective.replace(year=effective.year - years), effective - dt.timedelta(days=1), 1
    m = effective.month - 4  # the 1st three months before the effective month
    start = dt.date(effective.year + m // 12, m % 12 + 1, 1)
    end = start.replace(year=start.year + years) - dt.timedelta(days=1)
    return start, end, 2 if scenario == "amend-down" else 1


def planned_steps(args, effective, start, end, quantity):
    """What a run of these arguments does after its first reads, in order, for --dry-run."""
    invoice = "generate and post the invoice(s) for the new {} schedules due by " + str(TODAY)
    activate = "if the {} is not Activated: fill its billing and shipping fields, then activate it"
    if args.asset:
        steps = [f"uses --asset {args.asset}: no build and no first invoice"]
    else:
        command = builder_command(args.target_org, args.account, args.sku, start, end, quantity,
                                  args.ramp_years, args.ramp_quantities, args.ramp_kind)
        parse_builder_args(command[2:], os.path.basename(BUILDER))  # exit 2 for arguments that the builder refuses
        steps = [f"build the asset: {shlex.join(command)}", invoice.format("asset's billing")]
    if args.prepare_only:
        return steps
    on = f"effective {effective}"
    ramp = f", as a Yearly ramp of {args.renewal_ramp_years} segments" if args.renewal_ramp_years else ""
    swap = [f"{args.scenario}: to {args.to_sku} ({args.selling_model}), {on}"]
    actions = {
        "amend-up": [f"initiateAmendment: quantity +1, {on}"],
        "amend-down": [f"initiateAmendment: quantity -1, {on}"],
        "rollback": [f"initiateAmendment: quantity +1, {on}"],
        "cancel": [f"initiateCancellation: {on}"],
        "renew-expired": [f"initiateRenewal: {on}"],
        "renew-early": [f"initiateRenewal: {on}{ramp}"],
        "billing-frequency": [f"initiateAmendment: quantity 0, {on}",
                              "set the quote line's QuoteAction to FieldAmendment (Apex)",
                              f"place the quote line with billing frequency {args.to_frequency}"],
        "transfer": [f"initiateTransfer: to account {args.target_account!r}, {on}"],
        "swap": swap, "upgrade": swap, "downgrade": swap,
    }
    if args.order:
        steps += [f"uses --order {o}" if o.startswith("801") else f"create an order from quote {o}" for o in args.order]
    else:
        steps += [*actions[args.scenario], "if the action returns a quote: create an order from it"]
    if args.scenario == "transfer":
        return steps + [activate.format("source order"), activate.format("target order"),
                        invoice.format("billing") + ", one run per account"]
    steps += [activate.format("order"), invoice.format("billing")]
    if args.scenario == "rollback":
        steps.append('initiateRollBackLastAction: the run passes only if the refusal says "period has started"')
    return steps


def main():
    ap = OrgArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                         allow_abbrev=False)
    ap.add_argument("--target-org", action=OneOrg, required=True, help="sf CLI alias or username")
    ap.add_argument("--scenario", required=True, choices=SCENARIOS)
    ap.add_argument("--account", required=True, help="account to build the asset on (one scenario per account)")
    ap.add_argument("--sku", default="QB-API-PROD", help="plain term product (default: QB-API-PROD)")
    ap.add_argument("--effective", help="backdated effective date, a 1st of month (default: the 1st two months "
                                        "before this month)")
    ap.add_argument("--asset", help="use this existing, already-invoiced asset instead of building one")
    ap.add_argument("--prepare-only", action="store_true",
                    help="UI mode, step 1: build and invoice the asset, then stop so the change can be made "
                         "in the Managed Asset viewer")
    ap.add_argument("--order", action="append",
                    help="UI mode, step 2 (with --asset): continue from the Draft order(s) the viewer created. "
                         "Repeat for a transfer, source order first")
    ap.add_argument("--ramp-years", type=positive_int, default=0,
                    help="build a YEARLY ramp of N segments: a line ramp (the product needs Product2.CanRamp, "
                         "e.g. QB-GEN-AI-LIC) or, with --ramp-kind group, a group ramp (any term product). With "
                         "--asset: the asset is a ramp of N segments. Help allows backdating amend/renew/cancel "
                         "for ramped assets")
    ap.add_argument("--ramp-quantities", type=quantities, default=None,
                    help="with --ramp-years: quantity per segment, e.g. 1,2")
    ap.add_argument("--ramp-kind", choices=["line", "group"], default="line",
                    help="with --ramp-years when building: a line ramp (default) or a group ramp")
    ap.add_argument("--to-frequency", default="Quarterly", choices=["Quarterly", "Semi-Annual", "Annual"],
                    help="billing-frequency: the new billing frequency for the Monthly asset (default Quarterly, "
                         "the only one measured). In UI mode, the one picked in the viewer")
    ap.add_argument("--renewal-ramp-years", type=positive_int, default=0,
                    help="renew-early: make the renewal a Yearly ramp of N segments")
    ap.add_argument("--target-account", help="transfer: destination account name")
    ap.add_argument("--to-sku", help="swap/upgrade/downgrade: incoming product SKU")
    ap.add_argument("--selling-model", default="Term Annual",
                    help="swap/upgrade/downgrade: incoming product's selling model name (default: Term Annual)")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the steps a real run would take, in order, and send nothing. It reads the account and, "
                         "with --asset, the asset, and checks the arguments of the build it would run; it does not "
                         "check anything else, such as whether the account already has a --sku asset, which stops a "
                         "real run")
    args = ap.parse_args()
    for option, v in [("--asset", args.asset), *(("--order", o) for o in args.order or [])]:
        if v is not None and not v.strip():
            ap.exit(2, f"{ap.prog}: error: {option} is blank, as an unset shell variable gives; give a record id\n")
        if v and not is_record_id(v):
            ap.error(f"{v!r} is not a Salesforce record id")
    if args.renewal_ramp_years and args.scenario != "renew-early":
        ap.error("--renewal-ramp-years applies to renew-early only")
    if args.ramp_years and args.scenario not in ("amend-up", "amend-down", "cancel", "renew-expired"):
        # renew-early: the platform renews a ramp early only into a ramp, and that renewal
        # prices its new segments at zero (measured, future-dated too; a known platform
        # defect), so there's nothing to verify.
        ap.error("ramped assets: Help allows backdating amend, renew and cancel; an early renewal of a ramp "
                 "prices the new segments at zero (backdated-asset-lifecycle.md), so it isn't offered")
    if args.ramp_years and not args.ramp_quantities and not args.asset:
        # Building needs the quantities; continuing from an existing ramp asset (--asset) only
        # needs --ramp-years, to know the asset's segments.
        ap.error("--ramp-years needs --ramp-quantities (one quantity per segment) to build the asset")
    if args.ramp_quantities and len(args.ramp_quantities) != args.ramp_years:
        ap.error("--ramp-quantities needs one value per --ramp-years segment")
    if args.scenario == "amend-down" and args.ramp_quantities and args.ramp_quantities[0] < 2:
        ap.error("amend-down takes Year-1 down by one, so its --ramp-quantities must start at 2 or more")
    if args.ramp_years and (args.order or args.prepare_only):
        # UI mode reads the asset's periods after the change, and a cancel collapses them, so a
        # ramp's later-segment credits can't be placed. Only API mode was run on ramps.
        ap.error("--ramp-years has no UI mode; run the change through the API (no --prepare-only/--order)")
    if args.ramp_kind != "line" and (not args.ramp_years or args.asset):
        ap.error("--ramp-kind applies when building a ramp: with --ramp-years and without --asset")
    if args.order and not args.asset:
        ap.error("--order needs --asset (the asset prepared with --prepare-only)")
    if args.order and args.scenario == "rollback":
        ap.error("rollback has no UI-order mode: Help says a started (backdated) change can't be rolled back")
    if args.order and args.scenario == "transfer" and len(args.order) != 2:
        ap.error("a transfer needs both orders: --order <source> --order <target>")
    if args.order and args.scenario != "transfer" and len(args.order) != 1:
        ap.error(f"{args.scenario} takes one --order")
    if args.prepare_only and (args.asset or args.order):
        ap.error("--prepare-only builds a new asset; don't combine it with --asset or --order")
    if args.prepare_only and args.scenario == "rollback":
        ap.error("rollback has no UI mode: Help says a started (backdated) change can't be rolled back")
    if args.scenario == "transfer" and not (args.target_account or args.order or args.prepare_only):
        ap.error("--target-account is required for transfer")
    if args.scenario in SWAPS and not (args.to_sku or args.order or args.prepare_only):
        ap.error(f"--to-sku is required for {args.scenario}")

    try:
        effective = dt.date.fromisoformat(args.effective) if args.effective else default_effective(TODAY)
    except ValueError:
        ap.error(f"--effective must be a calendar date as YYYY-MM-DD, got {args.effective!r}")
    if effective.day != 1:
        ap.error("--effective must be a 1st of the month, so billing periods align")
    if effective >= TODAY:
        ap.error("--effective must be in the past")
    if args.scenario == "renew-expired" and months_between(effective, TODAY) > 12:
        ap.error("--effective is too far back: the one-year renewal term from it would end before today")
    if not args.asset and args.scenario != "renew-expired" and months_between(effective, TODAY) > 9:
        ap.error("--effective is too far back: the built asset (starting the 1st three months before it) "
                 "would end before today")
    org, tag = args.target_org, f"bd246-{args.scenario}-{int(time.time())}"
    print(f"org={org} scenario={args.scenario} account={args.account} effective={effective} today={TODAY}")
    try:
        acct = account_id(org, args.account)
        start, end, qty = scenario_defaults(args.scenario, effective, max(args.ramp_years, 1))
        if args.asset:
            rows = sf_query(org, f"SELECT Id FROM Asset WHERE Id = {soql_str(args.asset)} AND AccountId = {soql_str(acct)}")
            if not rows:
                raise StepError(f"asset {args.asset} isn't on {args.account}")
            asset = rows[0]["Id"]
        if args.dry_run:
            steps = planned_steps(args, effective, start, end, qty)
            print('dry run: nothing is sent. A real run would attempt this, in order; steps marked "if ..." depend on what the org holds:')
            for number, step in enumerate(steps, 1):
                print(f"  {number}. {step}")
            return 0
        if not args.asset:
            before = set(account_orders(org, acct))
            asset = build_asset(org, args.account, acct, args.sku, start, end, qty,
                                args.ramp_years, args.ramp_quantities, args.ramp_kind)
            # Invoice only the order the build created, not other products on the account.
            built = [o for o in account_orders(org, acct) if o not in before]
            if not built:
                raise StepError("the asset build created no new order on the account")
            bill_through_today(org, wait("the new order's billing schedules",
                                         lambda: complete_schedules(org, built), 300), f"{tag}-base")
        log(f"asset        {asset}")
        # A ramp's later segments start on the asset's own period boundaries: a built line ramp
        # every year from its start, a ramped renewal's group ramp every year from the renewal.
        # Read them before the change (a cancel collapses them).
        # The asset's quantity before the change (API mode only: in UI mode it has already changed).
        before = None if args.order else sf_query(
            org, f"SELECT CurrentQuantity, LifecycleEndDate FROM Asset WHERE Id = {soql_str(asset)}")[0]
        before_qty = before["CurrentQuantity"] if before else None
        before_end = dt.date.fromisoformat(before["LifecycleEndDate"][:10]) \
            if before and before.get("LifecycleEndDate") else None
        if before_qty is not None and args.scenario == "renew-expired":
            # An expired asset's CurrentQuantity is 0 (measured); it renews at its last period's quantity.
            last = sf_query(org, f"SELECT Quantity FROM AssetStatePeriod WHERE AssetId = {soql_str(asset)} "
                                 "ORDER BY StartDate DESC LIMIT 1")
            before_qty = last[0]["Quantity"] if last else None
            if before_qty is None:
                log("quantity     not checked: the expired asset has no state period")
        asset_periods = state_periods(sf_query(
            org, f"SELECT StartDate, EndDate, Quantity FROM AssetStatePeriod WHERE AssetId = {soql_str(asset)}")) \
            if args.ramp_years else []
        if args.ramp_years and not asset_periods:
            raise StepError(f"ramp asset {asset} has no state periods to check its segments against")
        if args.prepare_only:
            orders = "--order <source order> --order <target order>" if args.scenario == "transfer" \
                else "--order <order id>"
            sku = f" --sku {shlex.quote(args.sku)}" if args.sku != "QB-API-PROD" else ""
            if args.renewal_ramp_years:
                sku += f" --renewal-ramp-years {args.renewal_ramp_years}"
            if args.scenario == "billing-frequency":
                # The check compares the new schedule with it: pick the same one in the viewer.
                sku += f" --to-frequency {shlex.quote(args.to_frequency)}"
            if args.to_sku:
                sku += f" --to-sku {shlex.quote(args.to_sku)}"
            print(f"READY {args.scenario}: asset {asset} on {args.account} is invoiced through {TODAY}. Make the "
                  f"change effective {effective} in the Managed Asset viewer, then run:\n  python "
                  f"{shlex.quote(sys.argv[0])} --target-org {shlex.quote(org)} --scenario {args.scenario} "
                  f"--account {shlex.quote(args.account)}{sku} "
                  f"--asset {asset} --effective {effective} {orders}")
            return 0
        if args.scenario == "rollback":
            amend = run_action(org, "amend-up", asset, effective, args)
            for o in amend:
                prepare_and_activate(org, o)
            bill_through_today(org, wait("amendment schedules", lambda: complete_schedules(org, amend), 300),
                               f"{tag}-amend")
            try:
                invocable(org, "initiateRollBackLastAction", {"assetIds": [asset], "outputType": "Order"})
            except StepError as exc:
                if "period has started" not in str(exc):
                    raise
                log("rollback     refused as Help documents: the amendment period has started")
                print("PASS rollback")
                return 0
            raise StepError("rollback of a started (backdated) amendment was accepted; Help says it is refused")
        elif args.order:
            orders = [wait_for_order(org, o) for o in args.order]
        else:
            orders = run_action(org, args.scenario, asset, effective, args)
        order_account = {}
        for i, o in enumerate(orders):
            if i:
                # A transfer's target activates only once the source's activation has
                # finished ("Activate the source order before the target order"), which
                # is asynchronous; its billing schedules appearing marks the end.
                wait(f"order {orders[i - 1]} to finish activating",
                     lambda: complete_schedules(org, [orders[i - 1]]), 300)
            prepare_and_activate(org, o)
            order_account[o] = sf_query(org, f"SELECT AccountId FROM Order WHERE Id = {soql_str(o)}")[0]["AccountId"]
        zero = args.scenario == "billing-frequency"
        new = wait(f"a billing schedule for every billable line of order(s) {', '.join(orders)}",
                   lambda: complete_schedules(org, orders, zero_lines=zero), 300)
        # Ids, quantity and total only; check() reports a wrong start date against the effective date.
        for s in new:
            log(f"schedule     {s['Id']} qty {s['Quantity']} total {s['TotalAmount']}")
        invoices = []
        # One invoice run per account (a transfer has two); each order's account is billed.
        for a in sorted(set(order_account.values())):
            mine = [s for s in new if order_account[s["ReferenceEntityId"]] == a]
            invoices += bill_through_today(org, mine, f"{tag}-{a[-4:]}")
        try:
            cur = sf_query(org, f"SELECT CurrencyIsoCode FROM Asset WHERE Id = {soql_str(asset)}")[0]["CurrencyIsoCode"]
            scale = sf_query(org, "SELECT DecimalPlaces FROM CurrencyType WHERE IsoCode = "
                                  f"{soql_str(cur)}")[0]["DecimalPlaces"]
        except (StepError, IndexError):
            scale = 2  # single-currency org: no CurrencyIsoCode / CurrencyType
        anchors = ()
        if args.ramp_years:
            # A ramp asset's segments start a whole number of years after its start or one of
            # its periods' starts (a ramped renewal's group ramp starts at the renewal).
            first = sf_query(org, f"SELECT LifecycleStartDate FROM Asset WHERE Id = {soql_str(asset)}")[0]["LifecycleStartDate"]
            if not first:
                raise StepError(f"asset {asset} has no LifecycleStartDate to place its ramp segments")
            anchors = tuple(sorted({dt.date.fromisoformat(first[:10])} | {s for s, _, _ in asset_periods}))
        elif args.renewal_ramp_years:
            # A ramped renewal's segments start a whole number of years after the effective date.
            anchors = (effective,)
        fails = (check_shape(args.scenario, new, order_account, acct)
                 + check(new, invoices, effective, scale,
                         line_starts(org, list(order_account), new) if anchors else None, anchors))
        if args.ramp_years and args.scenario == "cancel":
            fails += check_ramp_cancel(new, effective, asset_periods)
        if args.ramp_years and args.scenario in ("amend-up", "amend-down"):
            fails += check_ramp_amend(new, effective, asset_periods)
        if args.scenario == "billing-frequency":
            fails += check_frequency(new, args.to_frequency)
        if not (args.ramp_years and args.scenario in ("cancel", "renew-expired")) and not args.renewal_ramp_years:
            fails += check_quantities(args.scenario, new, before_qty)
        if not args.ramp_years and not args.renewal_ramp_years and before_end is not None:
            # Ramps have their own per-segment end checks; UI mode has no pre-change term.
            fails += check_term_ends(args.scenario, new, effective, before_end)
        if args.scenario in SWAPS and args.to_sku:
            fails += check_swap_products(new, line_skus(org, list(order_account), new), args.sku, args.to_sku)
        elif args.scenario in SWAPS:
            log("products     not checked: pass --to-sku with the product picked in the viewer to check them")
        if args.renewal_ramp_years:
            # In UI mode the asset has already changed, so only the segment shape is checked.
            if before_qty is not None and before_end is None:
                log("refund span  not checked: the asset had no LifecycleEndDate before the change")
            fails += check_renewal_ramp(new, effective, args.renewal_ramp_years, before_qty,
                                        before_end if before_qty is not None else None)
        elif args.ramp_years and args.scenario == "renew-expired":
            # Measured: an expired ramp renews as one unramped year at the last segment's quantity.
            fails += check_renewal_ramp(new, effective, 1, asset_periods[-1][2])
    except StepError as exc:
        print(f"FAIL {args.scenario}: {exc}")
        return 1
    for f in fails:
        print(f"FAIL {args.scenario}: {f}")
    if not fails:
        print(f"PASS {args.scenario}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
