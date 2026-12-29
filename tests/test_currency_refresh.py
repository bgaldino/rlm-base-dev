#!/usr/bin/env python3
"""`update_currency_rates_csv` refreshes the qb, q3 and mfg rate files and every converted amount together.

Run on copies of the plans, with the exchange rate service replaced. That an amount follows its rate is
tests/test_currency_prices.py (prices, costs, adjustments) and tests/test_qb_multicurrency_data.py (usage
rates); this suite runs both on the refreshed copies.

Run from the repo root: python tests/test_currency_refresh.py (no org, no network).
"""
import csv
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests"))
sys.path.insert(0, str(REPO))
from _harness import Harness  # noqa: E402

import tasks.rlm_currency as currency  # noqa: E402

harness = Harness("currency refresh")
check = harness.equal
DATA = REPO / "datasets" / "sfdmu"
QB, Q3, MFG = (f"{shape}/en-US/{shape}-pricing" for shape in ("qb", "q3", "mfg"))
RATE_TASKS = ("update_currency_rates_csv", "update_currency_rates")
Q3_OWN = {"AED", "BRL", "INR", "SEK"}
CONVERTED = {"AUD", "CAD", "CHF", "EUR", "GBP", "JPY"} | Q3_OWN
RATE_FILES = {f"{plan}/CurrencyType.csv" for plan in (QB, Q3, MFG)}
# Every file with an amount in a currency other than USD, outside the Japanese set.
AMOUNT_FILES = {f"{QB}/PricebookEntry.csv", f"{QB}/CostBookEntry.csv", f"{QB}/AttributeBasedAdjustment.csv",
                f"{Q3}/PricebookEntry.csv", f"{MFG}/PricebookEntry.csv", "qb/en-US/qb-rates/RateCardEntry.csv",
                "qb/en-US/qb-rates/objectset_source/object-set-2/RateCardEntry.csv",
                "qb/en-US/qb-rates/RateAdjustmentByTier.csv"}
# Money columns. A row whose adjustment is a percentage holds no amount, nor does text (Handling0Amount).
MONEY = re.compile(r"(Price|Cost|Rate|Amount|AdjustmentValue)$")

# Folders of datasets/sfdmu that a load, an extraction or a comparison writes to.
RUNTIME = {"extractions", "reconcile", "test", "logs", "reports", "source", "target"}
# Without a hook's GIT_DIR or GIT_INDEX_FILE, which would point git at another repository.
NO_GIT_ENV = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
FOLLOWS = "every converted amount is the USD amount x the rate, rounded"  # a check of test_currency_prices.py


def rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def rates(root, plan):
    return {r["IsoCode"]: r["ConversionRate"] for r in rows(root / plan / "CurrencyType.csv")}


def snapshot(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def changed(root, before):
    after = snapshot(root)
    return {name for name in before.keys() | after.keys() if before.get(name) != after.get(name)}


def run(root, live=None, **options):
    """(error text or None, number of fetches). `live` is what the service returns."""
    fetches = []
    task = currency.UpdateCurrencyRatesCsv.__new__(currency.UpdateCurrencyRatesCsv)
    task.options = options
    task.logger = types.SimpleNamespace(**{level: lambda *a: None for level in ("debug", "info", "warning")})
    with mock.patch.object(currency, "SFDMU_ROOT", root), \
            mock.patch.object(currency, "_fetch_rates", lambda logger: fetches.append(1) or dict(live)):
        try:
            task._run_task()
        except currency.TaskOptionsError as exc:
            return str(exc), len(fetches)
    return None, len(fetches)


def copy_repo(tmp):
    """What the refresh and the two price suites read of the repository; returns the copy's datasets/sfdmu."""
    root = Path(tmp) / "repo"
    shutil.copytree(DATA, root / "datasets" / "sfdmu",
                    ignore=shutil.ignore_patterns("__pycache__", "logs", "reports", "target"))
    # Copy the inputs those suites use, not unrelated scripts, test output or
    # local environments that can contain broken links or private runtime data.
    for name in ("scripts/expand_currency_pricing_data.py", "tests/_harness.py",
                 "tests/test_currency_prices.py", "tests/test_qb_multicurrency_data.py",
                 "skills/usage-consumption/SKILL.md",
                 "skills/usage-consumption/references/verification.md"):
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / name, target)
    return root / "datasets" / "sfdmu"


def suite(data, name):
    """The labels of the checks that fail when the suite runs on the copy; its status, if it fails with none."""
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run([sys.executable, f"tests/{name}.py"], cwd=data.parents[1], env=env, capture_output=True, text=True)
    failed = re.findall(r"^  \[FAIL\] (.*?) — ", done.stdout, re.M)
    return failed or ([done.returncode] if done.returncode else [])


def plan_csvs(root):
    """The CSVs under `root` that git tracks, so not what a load or an extraction left there.

    Without git, or in a tree git does not track (an export), every CSV outside the folders those write to.
    """
    try:
        done = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--", "*.csv"], env=NO_GIT_ENV, capture_output=True)
        names = done.stdout.decode().split("\0")[:-1] if done.returncode == 0 else []
    except OSError:
        names = []
    if not names:
        names = [p.relative_to(root).as_posix() for p in root.rglob("*.csv")]
        names = [name for name in names if not RUNTIME & set(name.split("/"))]
    return [name for name in names if (root / name).is_file()]


def amount_files(root):
    """The files under `root` with an amount in a currency other than USD, outside the Japanese set."""
    found = set()
    for name in plan_csvs(root):
        for row in () if name.startswith("qb/ja/") else rows(root / name):
            iso = row.get("CurrencyIsoCode") or row.get("RateUnitOfMeasure.UnitCode") or row.get("RateUnitOfMeasure.Name")
            if iso in CONVERTED and row.get("AdjustmentType") != "Percentage" and any(
                    re.match(r"-?[\d.]+$", value or "") and MONEY.search(field) for field, value in row.items() if field):
                found.add(name)
                break
    return found


with tempfile.TemporaryDirectory() as tmp:
    data = copy_repo(tmp)
    original = snapshot(data)

    def restore():
        for name in changed(data, original):
            (data / name).write_bytes(original[name])

    committed = {**rates(data, Q3), **rates(data, QB)}
    same = {iso: float(rate) for iso, rate in committed.items()}
    new = {iso: rate if iso == "USD" else round(rate * 1.0371, 6) for iso, rate in same.items()}

    print("Unchanged rates change no file")
    check("with the committed rates, nothing fetched", run(data, fetch="false"), (None, 0))
    check("no file changes", changed(data, original), set())
    check("with the service returning the same rates, fetched once", run(data, same), (None, 1))
    check("no file changes either", changed(data, original), set())

    print("New rates reach every set")
    check("a dry run succeeds", run(data, new, dry_run="true"), (None, 1))
    check("and writes nothing", changed(data, original), set())
    check("the refresh succeeds with one fetch", run(data, new), (None, 1))
    check("the rate files and the amount files change, and no other (the Japanese set is not touched)",
          changed(data, original), RATE_FILES | AMOUNT_FILES)
    for plan in (QB, Q3, MFG):
        got = rates(data, plan)
        check(f"{plan} has the new rates", got, {iso: "1" if iso == "USD" else str(new[iso]) for iso in got})
    check("q3 keeps its own four currencies", Q3_OWN <= rates(data, Q3).keys(), True)
    for name in sorted(AMOUNT_FILES):
        old, now = rows(DATA / name), rows(data / name)
        key = next(h for h in old[0] if h.startswith("$$"))
        check(f"{name}: the same rows in the same order", [r[key] for r in now], [r[key] for r in old])
        touched = {h for a, b in zip(old, now) for h in a if a[h] != b[h]}
        check(f"{name}: only amounts change", {h for h in touched if not MONEY.search(h)}, set())
    old, now = rows(DATA / MFG / "PricebookEntry.csv"), rows(data / MFG / "PricebookEntry.csv")
    check("mfg: its 24 converted prices change", sum(a != b for a, b in zip(old, now)), 24)
    check("prices, costs and adjustments follow the new rates", suite(data, "test_currency_prices"), [])
    check("usage rates follow the new rates", suite(data, "test_qb_multicurrency_data"), [])
    restore()

    print("iso_codes and a rate edited by hand")
    check("iso_codes fetches those currencies only", run(data, new, iso_codes="EUR,SEK"), (None, 1))
    for plan in (QB, Q3, MFG):
        got = rates(data, plan)
        check(f"{plan}: EUR and SEK are new, the rest committed", got,
              {iso: str(new[iso]) if iso in ("EUR", "SEK") else committed[iso] for iso in got})
    restore()
    rate_file = data / QB / "CurrencyType.csv"
    rate_file.write_text(rate_file.read_text(encoding="utf-8").replace(committed["EUR"], "0.9"), encoding="utf-8")
    check("a rate changed alone fails the price suite", f"qb: {FOLLOWS}" in suite(data, "test_currency_prices"), True)
    check("fetch false carries it to the other sets", run(data, fetch="false"), (None, 0))
    check("q3 and mfg have it", (rates(data, Q3)["EUR"], rates(data, MFG)["EUR"]), ("0.9", "0.9"))
    check("and every price follows", suite(data, "test_currency_prices"), [])
    restore()

    print("One wrong price fails")
    prices = data / MFG / "PricebookEntry.csv"
    text = prices.read_text(encoding="utf-8")
    line = next(x for x in text.splitlines() if x.startswith("SUB;Term Monthly;EUR"))
    amount = next(r["UnitPrice"] for r in rows(prices) if line.startswith(r[next(iter(r))] + ","))
    prices.write_text(text.replace(line, line.replace(f",{amount}", f",{amount}1")), encoding="utf-8")
    check("the edit changed one price", sum(a != b for a, b in zip(rows(DATA / MFG / "PricebookEntry.csv"), rows(prices))), 1)
    check("the price suite fails on it", f"mfg: {FOLLOWS}" in suite(data, "test_currency_prices"), True)
    restore()

    print("The row count per file")
    with mock.patch.object(currency, "SFDMU_ROOT", data):
        log = types.SimpleNamespace(info=lambda *a: None)
        counts = currency._refresh_data_sets(lambda currencies: {iso: str(new[iso]) for iso in currencies}, True, log)
    check("mfg: 6 rates and 24 prices",
          [counts[f"{MFG}/{name}.csv"] for name in ("CurrencyType", "PricebookEntry")], [6, 24])

    print("A changed USD price")
    prices = data / Q3 / "PricebookEntry.csv"
    text = prices.read_text(encoding="utf-8")
    line = next(x for x in text.splitlines() if "ACERT001" in x and ",USD," in x and x.endswith(",2000"))
    prices.write_text(text.replace(line, line[:-4] + "3000"), encoding="utf-8")
    check("the price suite fails on the rows that did not follow", f"q3: {FOLLOWS}" in suite(data, "test_currency_prices"), True)
    check("fetch false recalculates them", (run(data, fetch="false"), suite(data, "test_currency_prices")), ((None, 0), []))
    check("in all ten currencies", sum(a != b for a, b in zip(rows(DATA / Q3 / "PricebookEntry.csv"), rows(prices))), 11)
    restore()

    print("All or nothing")
    for gone in ("SEK", "EUR"):
        error, _ = run(data, {iso: rate for iso, rate in new.items() if iso != gone})
        check(f"no {gone} from the service: stops and names it", f"no rate for {gone};" in str(error), True)
        check("and writes nothing", changed(data, original), set())
    for bad in (0, -1, float("nan"), 1e-9, None, "x"):
        error, _ = run(data, {**new, "EUR": bad})
        check(f"a rate of {bad} is refused by name", "unusable rate for EUR" in str(error), True)
        check("and writes nothing", changed(data, original), set())

    def fail(_args):
        sys.exit("error: boom")

    with mock.patch.object(currency.expand_currency_rates_data, "main", fail):
        error, _ = run(data, new)
    check("an error in the last step stops the task", "error: boom" in str(error), True)
    check("and no file was written", changed(data, original), set())

    print("Refused options")
    japanese = data / "qb/ja/qb-pricing/CurrencyType.csv"
    error, fetches = run(data, new, csv_path=str(japanese))
    check("the Japanese set's file is refused before any fetch", ("not USD" in str(error), fetches), (True, 0))
    for option in ({"csv_path": str(rate_file)}, {"iso_codes": "EUR"}):
        error, fetches = run(data, new, fetch="false", **option)
        check(f"fetch false with {next(iter(option))} is refused", ("fetch false" in str(error), fetches), (True, 0))
    error, fetches = run(data, new, iso_codes="EUR,XXX")
    check("a currency no rate file has is refused by name", ("XXX" in str(error), fetches), (True, 0))
    error, fetches = run(data, new, csv_path=str(data / QB / "PricebookEntry.csv"))
    check("a file that holds no rates is refused by name", ("no column IsoCode" in str(error), fetches), (True, 0))
    check("none of these wrote anything", changed(data, original), set())
    text = rate_file.read_text(encoding="utf-8")
    line = next(row for row in text.splitlines() if row.endswith(",EUR"))
    for bad in ("0", "-1", "abc", "", "nan", "0,9"):
        edited = text.replace(line, f"{bad},{line.split(',', 1)[1]}")
        rate_file.write_text(edited, encoding="utf-8")
        error, _ = run(data, fetch="false")
        check(f"an EUR rate edited to {bad!r} is refused, naming the file", f"{QB}/CurrencyType.csv" in str(error), True)
        check("and nothing else is written", changed(data, original), {f"{QB}/CurrencyType.csv"})
        restore()
    check("csv_path with dry_run writes nothing",
          (run(data, new, csv_path=str(rate_file), dry_run="true"), changed(data, original)), ((None, 1), set()))
    check("csv_path updates that rate file alone", (run(data, new, csv_path=str(rate_file)), changed(data, original)),
          ((None, 1), {f"{QB}/CurrencyType.csv"}))

print("No file with a converted amount is left out")
check("the files with amounts in other currencies are the ones the refresh writes", amount_files(DATA), AMOUNT_FILES)
with tempfile.TemporaryDirectory() as tmp:
    data = copy_repo(tmp)
    before = amount_files(data)  # with any untracked file that a plan folder of this checkout holds
    # What an extraction leaves behind; git ignores that folder.
    for folder in ("extractions/q3-pricing/2026-01-01T000000", "extractions/q3-pricing/2026-01-01T000000/processed"):
        (data / folder).mkdir(parents=True)
        shutil.copyfile(data / Q3 / "PricebookEntry.csv", data / folder / "PricebookEntry.csv")
    check("without git, extraction output is not a plan file", amount_files(data), before)
    if shutil.which("git"):
        def git(*command):
            subprocess.run(["git", "-C", str(data), *command], env=NO_GIT_ENV, check=True, capture_output=True)

        extra = f"{Q3}/Extra.csv"
        shutil.copyfile(data / Q3 / "PricebookEntry.csv", data / extra)
        git("init", "-q")
        git("add", "-f", "--", *plan_csvs(DATA))
        check("with git, no untracked file is one", amount_files(data), AMOUNT_FILES)
        git("add", "-f", "--", extra)
        check("a tracked file that the refresh does not write is found", amount_files(data) - AMOUNT_FILES, {extra})

print("No flow runs a rate task")
config = (REPO / "cumulusci.yml").read_text(encoding="utf-8")
check("cumulusci.yml defines both tasks", [f"\n  {task}:\n" in config for task in RATE_TASKS], [True, True])
check("and no flow step or other task names one", re.findall(rf"task:\s*[\"']?({'|'.join(RATE_TASKS)})\b", config), [])

sys.exit(harness.finish())
