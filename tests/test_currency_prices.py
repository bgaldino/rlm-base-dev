#!/usr/bin/env python3
"""A converted price follows its currency's rate in the qb, q3 and mfg pricing plans, and
`expand_currency_pricing_data.py --existing-only` recalculates such prices without adding a row.

A shape's rates and its converted amounts are separate files, and nothing in a load recalculates one from
the other, so a rate changed on its own leaves every price in that currency wrong. Each amount is checked
against the USD row with the same key: USD amount x rate, rounded to the nearest 0.50 (whole yen).

Run from the repo root: python tests/test_currency_prices.py (no org, no dependencies).
"""
import contextlib
import csv
import importlib.util
import io
import shutil
import sys
import tempfile
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _harness import Harness  # noqa: E402

harness = Harness("currency prices")
check = harness.equal
REPO = Path(__file__).resolve().parents[1]
SFDMU = REPO / "datasets/sfdmu"
MFG = SFDMU / "mfg/en-US/mfg-pricing"
PLANS = {"qb": SFDMU / "qb/en-US/qb-pricing", "q3": SFDMU / "q3/en-US/q3-pricing", "mfg": MFG}
AMOUNTS = {"PricebookEntry.csv": "UnitPrice", "CostBookEntry.csv": "Cost",
           "AttributeBasedAdjustment.csv": "AdjustmentValue", "BundleBasedAdjustment.csv": "AdjustmentValue"}
# q3's own four currencies carry the exact product, not a rounded one.
UNROUNDED = {("q3", c) for c in ("AED", "BRL", "INR", "SEK")}
# Costs set by hand, 0.1 to 0.2 off the rate. Recalculating qb's rows brings them back to it: then remove them here.
KNOWN_OFF = {("qb", "CostBookEntry.csv", "Standard Cost Book;QB-SUPP-2000;" + c): Decimal(cost)
             for c, cost in (("AUD", "1544.6"), ("CAD", "1521.7"), ("CHF", "878.9"))}


def rows(path):
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def key_column(header):
    return next(h for h in header if h.startswith("$$") and "CurrencyIsoCode" in h.split("$"))


def usd_key(row, column):
    """The row's key with USD in the place of its own currency. Empty parts are dropped from a key, so the
    currency is found from the right, where every plan has it last."""
    head, _, currency = row[column].rpartition(";")
    assert currency == row["CurrencyIsoCode"], (column, row[column])
    return head + ";USD"


def compare(shape, plan):
    """(converted amounts compared, those with no USD row, {key: amount} of those that don't follow the rate)."""
    rates = {r["IsoCode"]: (Decimal(r["ConversionRate"]), int(r["DecimalPlaces"]))
             for r in rows(plan / "CurrencyType.csv")}
    compared, orphans, off = 0, [], {}
    for name, field in AMOUNTS.items():
        # A percentage is the same in every currency.
        found = [r for r in rows(plan / name) if r.get("AdjustmentType", "Amount") in ("Amount", "Override")]
        if not found:
            continue
        column = key_column(found[0])
        usd = {r[column]: Decimal(r[field]) for r in found if r["CurrencyIsoCode"] == "USD"}
        for r in found:
            currency = r["CurrencyIsoCode"]
            if currency == "USD":
                continue
            compared += 1
            if usd_key(r, column) not in usd:
                orphans.append((shape, name, r[column]))
                continue
            rate, places = rates[currency]
            want = usd[usd_key(r, column)] * rate
            if (shape, currency) not in UNROUNDED:
                step = Decimal("0.5") if places else Decimal(1)
                want = (want / step).quantize(Decimal(1), ROUND_HALF_UP) * step
            if Decimal(r[field]) != want:
                off[(shape, name, r[column])] = Decimal(r[field])
    return compared, orphans, off


print("Prices follow rates")
qb_rates = {r["IsoCode"]: r["ConversionRate"] for r in rows(PLANS["qb"] / "CurrencyType.csv")}
for shape, plan in PLANS.items():
    compared, orphans, off = compare(shape, plan)
    check(f"{shape} has converted amounts", compared > 0, True)
    check(f"{shape}: every converted amount has a USD row", orphans, [])
    check(f"{shape}: every converted amount is the USD amount x the rate, rounded",
          {k: v for k, v in off.items() if KNOWN_OFF.get(k) != v}, {})
    check(f"{shape}: every row in KNOWN_OFF is still off (remove one that a refresh recalculated)",
          [k for k in KNOWN_OFF if k[0] == shape and k not in off], [])
    own = {r["IsoCode"]: r["ConversionRate"] for r in rows(plan / "CurrencyType.csv")}
    check(f"{shape}: qb's rate for every currency qb has", {c: own.get(c) for c in qb_rates}, qb_rates)

print("--existing-only")
spec = importlib.util.spec_from_file_location("expand", REPO / "scripts/expand_currency_pricing_data.py")
expand = importlib.util.module_from_spec(spec)
spec.loader.exec_module(expand)


def run(plan, *args):
    """The script's exit status: 0, or the message it stopped with."""
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            expand.main(["--plan", str(plan), "--existing-only", *args])
    except SystemExit as stop:
        return stop.code
    return 0


def edit(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert old in text, (path.name, old)
    path.write_text(text.replace(old, new), encoding="utf-8", newline="")


with tempfile.TemporaryDirectory() as tmp:
    plan = Path(tmp) / "plan"
    shutil.copytree(MFG, plan)
    prices = plan / "PricebookEntry.csv"
    before = {p.name: p.read_bytes() for p in plan.glob("*.csv")}
    check("it runs on prices that already follow the rates", run(plan, "--apply"), 0)
    check("and changes no file", [p.name for p in plan.glob("*.csv") if p.read_bytes() != before.get(p.name)], [])

    edit(plan / "CurrencyType.csv", f"{qb_rates['EUR']},2", "0.5,2")
    changed_rate = (plan / "CurrencyType.csv").read_bytes()
    check("without --apply it writes nothing", (run(plan), prices.read_bytes() == before[prices.name]), (0, True))
    old = rows(prices)
    check("with --apply it runs", run(plan, "--apply"), 0)
    new = rows(prices)
    differ = [(a, b) for a, b in zip(old, new) if a != b]
    check("a changed rate changes that currency's four prices only",
          (len(new) - len(old), sorted({b["CurrencyIsoCode"] for _, b in differ}), len(differ)), (0, ["EUR"], 4))
    check("only the price differs in them",
          [b for a, b in differ if {**a, "UnitPrice": ""} != {**b, "UnitPrice": ""}], [])
    check("and each follows the new rate", compare("mfg", plan)[2], {})
    check("no other file changes", [p.name for p in plan.glob("*.csv") if p != prices and p.read_bytes()
                                    != (changed_rate if p.name == "CurrencyType.csv" else before[p.name])], [])

    usd = next(line for line in prices.read_text(encoding="utf-8").splitlines(keepends=True)
               if line.startswith("SUB;Term Monthly;USD"))
    edit(prices, usd, "")
    kept = prices.read_bytes()
    check("a converted price with no USD row stops it", "no USD row to convert" in str(run(plan, "--apply")), True)
    check("and nothing is written", prices.read_bytes() == kept, True)

    # qb converts prices and costs, so an error in the second file must not leave the first rewritten.
    plan = Path(tmp) / "two"
    shutil.copytree(PLANS["qb"], plan)
    prices, costs = plan / "PricebookEntry.csv", plan / "CostBookEntry.csv"
    edit(plan / "CurrencyType.csv", f"{qb_rates['EUR']},2", "0.5,2")
    usd = next(line for line in costs.read_text(encoding="utf-8").splitlines(keepends=True)
               if line.startswith("Standard Cost Book;QB-SUPP-2000;USD"))
    edit(costs, usd, "")
    kept = prices.read_bytes()
    check("an error in a later file stops it", "CostBookEntry.csv: no USD row" in str(run(plan, "--apply")), True)
    check("before any file is written", prices.read_bytes() == kept, True)

sys.exit(harness.finish())
