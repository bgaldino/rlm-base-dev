import contextlib
import csv
import io
import json
import math
import os
import shutil
import sys
import tempfile
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

# Import repo `tasks.*` before cumulusci: its project_config empties tasks.__path__, so a later `tasks.soql_utils` import fails.
from tasks.soql_utils import option_flag, option_text, requested_names

try:
    from cumulusci.tasks.salesforce import BaseSalesforceApiTask
    from cumulusci.core.tasks import BaseTask
    from cumulusci.core.exceptions import TaskOptionsError
except ImportError:
    BaseSalesforceApiTask = object
    BaseTask = object
    TaskOptionsError = Exception

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import expand_currency_pricing_data  # noqa: E402
import expand_currency_rates_data  # noqa: E402

RATES_API_URL = "https://open.er-api.com/v6/latest/USD"
SFDMU_ROOT = REPO_ROOT / "datasets" / "sfdmu"
# qb's rate file is the source for every USD-corporate set. The Japanese set (qb/ja) is yen-based, never
# shares an org with these, and is not refreshed.
QB_PRICING = "qb/en-US/qb-pricing"
FOLLOWERS = ("q3/en-US/q3-pricing", "mfg/en-US/mfg-pricing")
QB_RATES = "qb/en-US/qb-rates"
QB_RATING = "qb/en-US/qb-rating"
RATE_FILE = "CurrencyType.csv"


def _fetch_rates(logger) -> Dict[str, float]:
    """Fetch live USD-based exchange rates from ExchangeRate-API (open.er-api.com, no auth required)."""
    logger.info(f"Fetching exchange rates from {RATES_API_URL}")
    try:
        with urllib.request.urlopen(RATES_API_URL, timeout=10) as resp:
            data = json.loads(resp.read().decode())
    except Exception as e:
        raise TaskOptionsError(f"Failed to fetch exchange rates: {e}")
    if data.get("result") != "success":
        raise TaskOptionsError(f"Exchange rate API returned non-success: {data}")
    logger.info(f"Received rates for {len(data['rates'])} currencies.")
    return data["rates"]  # {ISO_CODE: units_per_usd}


def _read_options(options) -> Tuple[bool, Optional[Set[str]]]:
    """(dry_run, iso_filter), read before any request.

    None, blank or whitespace is unset (dry_run False, no filter); a padded " true " is a dry run.
    A list for dry_run, an unparseable dry_run, or an iso_codes item that is not a string is
    refused with a TaskOptionsError naming the option.
    """
    dry_run = option_flag(options.get("dry_run"), "dry_run", TaskOptionsError)
    codes = requested_names(options.get("iso_codes"), "iso_codes", TaskOptionsError)
    return dry_run, ({c.upper() for c in codes} if codes else None)


def _read_rate_file(path: Path, label: str) -> Tuple[List[str], List[Dict[str, str]]]:
    """(field names, rows). A file that isn't USD-based is refused: the fetched rates are per 1 USD.

    `label` names the file in an error; `path` may be a temporary copy.
    """
    if not path.is_file():
        raise TaskOptionsError(f"CurrencyType CSV not found: {label}")
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    lacking = [c for c in ("IsoCode", "IsCorporate", "ConversionRate") if c not in (reader.fieldnames or [])]
    if lacking:
        raise TaskOptionsError(f"{label} is not a CurrencyType file: it has no column {', '.join(lacking)}")
    for number, row in enumerate(rows, start=2):
        if None in row or None in row.values():
            raise TaskOptionsError(f"{label}, line {number}: the row does not have as many values as the header")
    corporate = [r["IsoCode"] for r in rows if r["IsCorporate"].lower() == "true"]
    if corporate != ["USD"]:
        raise TaskOptionsError(f"{label}: corporate currency is {', '.join(corporate) or 'not set'}, not USD; "
                               "these rates are per 1 USD and would be wrong in it")
    return list(reader.fieldnames), rows


def _write_rate_file(path: Path, fieldnames: List[str], rows: List[Dict[str, str]]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        # lineterminator="\n": csv.DictWriter defaults to "\r\n", which would flip the LF-tracked file.
        writer = csv.DictWriter(f, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _codes(rows: List[Dict[str, str]]) -> List[str]:
    """The non-corporate currencies of a rate file."""
    return [r["IsoCode"] for r in rows if r["IsCorporate"].lower() != "true"]


def _fetched_rates(wanted: Set[str], iso_filter: Optional[Set[str]], logger) -> Dict[str, str]:
    """Live rates for `wanted`, or for those of them in `iso_filter`. All or none: a rate that is missing stops the run."""
    if iso_filter:
        unknown = sorted(iso_filter - wanted)
        if unknown:
            raise TaskOptionsError(f"iso_codes: no rate file has {', '.join(unknown)} as a non-corporate currency")
        wanted = iso_filter
    live = _fetch_rates(logger)
    missing = sorted(wanted - set(live))
    if missing:
        raise TaskOptionsError(f"The exchange rate service returned no rate for {', '.join(missing)}; nothing was written")
    bad = sorted(iso for iso in wanted if not _usable(live[iso]) or round(float(live[iso]), 6) == 0)
    if bad:
        raise TaskOptionsError(f"The exchange rate service returned an unusable rate for {', '.join(bad)}; nothing was written")
    return {iso: str(round(float(live[iso]), 6)) for iso in wanted}


def _usable(rate: Any) -> bool:
    try:
        return math.isfinite(float(rate)) and float(rate) > 0
    except (TypeError, ValueError):
        return False


def _set_rates(rows: List[Dict[str, str]], rates: Dict[str, str], logger, label: str) -> None:
    """Set the new rates, then refuse a file that still holds an unusable one, such as a hand-edited 0."""
    for row in rows:
        new = rates.get(row["IsoCode"])
        if new is not None and row["ConversionRate"] != new:
            logger.info(f"{label} {row['IsoCode']}: {row['ConversionRate']} -> {new}")
            row["ConversionRate"] = new
    bad = [f"{row['IsoCode']} {row['ConversionRate']!r}" for row in rows if not _usable(row["ConversionRate"])]
    if bad:
        raise TaskOptionsError(f"{label}: a rate must be a number above 0, not {', '.join(bad)}; nothing was written")


def _run_script(main: Callable, args: List[str]) -> None:
    """Run a generator script's main() on the copies; its error stops the task.

    Its output is dropped: it reports what it writes to a copy, which in a dry run reads like a change.
    """
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            main(args)
    except SystemExit as stop:
        if stop.code:
            raise TaskOptionsError(f"{main.__module__}: {stop.code}; nothing was written") from stop


def _refresh_copies(root: Path, rates: Callable[[Set[str]], Dict[str, str]], logger) -> None:
    """Refresh the rate files and every converted amount of the plans under `root`.

    `rates(currencies)` returns the new rates, or {} to keep those in the files.
    """
    files = {plan: _read_rate_file(root / plan / RATE_FILE, f"{plan}/{RATE_FILE}") for plan in (QB_PRICING, *FOLLOWERS)}
    new = rates({iso for _, rows in files.values() for iso in _codes(rows)})
    qb_fields, qb_rows = files[QB_PRICING]
    _set_rates(qb_rows, new, logger, f"{QB_PRICING}/{RATE_FILE}")
    _write_rate_file(root / QB_PRICING / RATE_FILE, qb_fields, qb_rows)
    qb_rates = {r["IsoCode"]: r["ConversionRate"] for r in qb_rows}

    pricing = expand_currency_pricing_data.main
    _run_script(pricing, ["--plan", str(root / QB_PRICING), "--apply"])
    for plan in FOLLOWERS:
        fields, rows = files[plan]
        _set_rates(rows, {**new, **qb_rates}, logger, f"{plan}/{RATE_FILE}")
        _write_rate_file(root / plan / RATE_FILE, fields, rows)
        # --existing-only: these sets price only some products in other currencies, so no row is added.
        shared = [c for c in _codes(rows) if c in qb_rates]
        own = [c for c in _codes(rows) if c not in qb_rates]
        for codes, rounding in ((shared, "0.5"), (own, "exact")):
            if codes:
                _run_script(pricing, ["--plan", str(root / plan), "--currencies", ",".join(codes),
                                      "--round", rounding, "--existing-only", "--apply"])
    _run_script(expand_currency_rates_data.main,
                ["--plan", str(root / QB_RATES), "--rating-plan", str(SFDMU_ROOT / QB_RATING),
                 "--pricing-plan", str(root / QB_PRICING), "--apply"])


def _refresh_data_sets(rates: Callable[[Set[str]], Dict[str, str]], dry_run: bool, logger) -> Dict[str, int]:
    """Refresh on copies, then copy back the files that changed: {path under datasets/sfdmu: changed rows}.

    Nothing is copied back until every step has succeeded.
    """
    changed: Dict[str, int] = {}
    with tempfile.TemporaryDirectory() as tmp:
        copies = Path(tmp)
        for plan in (QB_PRICING, *FOLLOWERS, QB_RATES):
            shutil.copytree(SFDMU_ROOT / plan, copies / plan,
                            ignore=shutil.ignore_patterns("logs", "reports", "source", "target"))
        _refresh_copies(copies, rates, logger)
        for copy in sorted(copies.rglob("*.csv")):
            name = copy.relative_to(copies).as_posix()
            before, after = (SFDMU_ROOT / name).read_bytes(), copy.read_bytes()
            if before != after:
                old, new = set(before.splitlines()), set(after.splitlines())
                changed[name] = max(len(new - old), len(old - new))  # the second counts rows removed
        for name, count in changed.items():
            logger.info(f"{'Would change' if dry_run else 'Changed'} {count} row(s): {name}")
            if not dry_run:
                shutil.copyfile(copies / name, SFDMU_ROOT / name)
    return changed


class UpdateCurrencyRatesCsv(BaseTask):
    """Fetch live exchange rates into the qb, q3 and mfg plans, and recalculate every converted amount.

    The three sets carry the same rate for a currency they share, qb's. The amounts are the prices, costs
    and adjustments of the three pricing plans and qb's usage rates. Rates are units per 1 USD
    (Salesforce convention). No org is touched; bringing one in line is in the pricing-wiring skill,
    references/multicurrency-build.md.
    """

    task_options: Dict[str, Dict[str, Any]] = {
        "csv_path": {
            "description": (
                "Optional path of one USD-based CurrencyType.csv: only its rates are updated, no price. "
                "Default: the qb, q3 and mfg plans, rates and amounts."
            ),
            "required": False,
        },
        "iso_codes": {
            "description": (
                "Optional ISO codes to fetch, a list or comma-separated (e.g. 'EUR,GBP'). "
                "If omitted, all non-corporate currencies are fetched. Blank counts as omitted."
            ),
            "required": False,
        },
        "fetch": {
            "description": (
                "If False, no rate is fetched: q3 and mfg take the rates already in qb's file, and the amounts "
                "are recalculated. Not with csv_path or iso_codes. Default True, also when blank."
            ),
            "required": False,
        },
        "dry_run": {
            "description": "If True, log the rates and the rows that would change per file, and write nothing. Default False, also when blank; a list or an unparseable value is refused.",
            "required": False,
        },
    }

    def _run_task(self) -> None:
        dry_run, iso_filter = _read_options(self.options)
        fetch = option_flag(self.options.get("fetch"), "fetch", TaskOptionsError, default=True)
        csv_path = option_text(self.options.get("csv_path"), "csv_path", TaskOptionsError)
        if not fetch and (csv_path or iso_filter):
            raise TaskOptionsError("fetch false takes the rates already in the files, so csv_path and iso_codes have no effect with it")

        def rates(currencies: Set[str]) -> Dict[str, str]:
            return _fetched_rates(currencies, iso_filter, self.logger) if fetch else {}

        if csv_path:
            fields, rows = _read_rate_file(Path(csv_path), csv_path)
            _set_rates(rows, rates(set(_codes(rows))), self.logger, csv_path)
            if not dry_run:
                _write_rate_file(Path(csv_path), fields, rows)
            self.logger.info(f"{'Dry run: would update' if dry_run else 'Updated'} the rates in {csv_path}; "
                             "no price is recalculated with csv_path")
            return

        changed = _refresh_data_sets(rates, dry_run, self.logger)
        self.logger.info(f"{'Dry run: would change' if dry_run else 'Changed'} {sum(changed.values())} row(s) "
                         f"in {len(changed)} file(s)")


class UpdateCurrencyRates(BaseSalesforceApiTask):
    """Fetch live exchange rates and update CurrencyType.ConversionRate in the org.

    Patches each active non-corporate CurrencyType record via the Salesforce REST API.
    Use this to refresh a running org without a full rebuild.
    """

    task_options: Dict[str, Dict[str, Any]] = {
        "iso_codes": {
            "description": (
                "Optional ISO codes to update, a list or comma-separated (e.g. 'EUR,GBP'). "
                "If omitted, all active non-corporate currencies in the org are updated. Blank counts as omitted."
            ),
            "required": False,
        },
        "dry_run": {
            "description": "If True, log the rates that would be applied without updating the org. Default False, also when blank; a list or an unparseable value is refused.",
            "required": False,
        },
    }

    def _run_task(self) -> None:
        dry_run, iso_filter = _read_options(self.options)

        rates = _fetch_rates(self.logger)

        soql = "SELECT Id, IsoCode, ConversionRate FROM CurrencyType WHERE IsActive = true AND IsCorporate = false"
        records = self.sf.query(soql).get("records", [])
        if not records:
            self.logger.warning("No active non-corporate CurrencyType records found in org.")
            return

        updated = 0
        for record in records:
            iso = record["IsoCode"]
            if iso_filter and iso not in iso_filter:
                continue
            if iso not in rates:
                self.logger.warning(f"No rate available for {iso} — skipping.")
                continue
            new_rate = round(rates[iso], 6)
            old_rate = record["ConversionRate"]
            self.logger.info(f"{iso}: {old_rate} -> {new_rate}")
            if not dry_run:
                self.sf.CurrencyType.update(record["Id"], {"ConversionRate": new_rate})
            updated += 1

        action = "Would update" if dry_run else "Updated"
        self.logger.info(f"{action} {updated} currency rate(s) in org.")
