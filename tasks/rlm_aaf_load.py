"""Load the mfg-aaf plan (Advanced Account Forecasting) and read back what it wrote; test a reload; extract it.

The plan's forecast facts hang off an account the plan creates and four parents it only reads: Period,
Product2, ProductCategory and AdvAccountForecastSet. SFDMU loads a child whose parent it cannot find with a
blank lookup, so a parent missing from the org would leave orphaned facts, and add them again on
the next load, because their key would not match. `AAF_LOOKUPS` resolves those four on the target
org before anything is loaded, through the shared step in `scripts/sfdmu_id_lookups.py`. A plan that
ships its own `parent_id_lookups.json` uses that instead. The load also stops first when the org has
two accounts, or two forecast partners, with a name the plan sends: SFDMU would pick one of them.

The plan deletes nothing. A reload updates its own records by key and leaves other forecasts alone.

**The quarters move at load.** The task writes the facts' quarters into a temp copy of the plan, so that the last one with
orders is the org's current quarter. An org that already holds the plan's facts keeps the quarters they have: the figures say
which row of the file a fact came from, and so how far the first load moved it. The option `last_orders_quarter` picks another.

After the load, the account, the partner and every fact are read back and compared with the files, in the
moved quarters: each is there once, and each field the plan sends holds the value it sent.

`TestAAFIdempotency` runs that load twice. The second one must recognise the facts of the first and leave every record where it is.

The extraction stops when it holds no facts, or when a fact comes back without its category code,
which is part of its key.
"""
import json
import os
import re
from collections import Counter
from datetime import date, timedelta

# Import before CumulusCI (see tasks/rlm_sfdmu.py).
from tasks.rlm_checked_load import CheckedLoadSFDMUData, _key_text, _same  # noqa: F401 (_same: tests/test_aaf_tasks.py)
from tasks.rlm_sfdmu import (EXPORT_JSON_FILENAME, ExtractSFDMUData, sf_query_records, sfdmu_cli_org,
                             sfdmu_id_lookups)
from tasks.soql_utils import soql_quote

from cumulusci.core.exceptions import CommandException

FACT = "AdvAccountForecastFact"
PARTNER = "AdvAcctForecastSetPartner"
PARTNER_NAME = f"{PARTNER}.Name"
CATEGORY_CODE = "RLM_MFG_Category__r.Code"
# The fact's natural key: the plan's externalId.
QUARTER = "Period.FullyQualifiedLabel"
FACT_KEY = (PARTNER_NAME, QUARTER, "Product.StockKeepingUnit", CATEGORY_CODE,
            "Account.Name")
SKU = "Product.StockKeepingUnit"
ORDERS = ("OrderRevenue", "OrderQuantity")
# What tells one quarter's fact from another's, whatever quarter it was loaded in.
FIGURES = (*ORDERS, "LastYearOrderRevenue", "LastYearOrderQuantity", "SalesAgreementRevenue", "SalesAgreementQuantity",
           "OpportunityRevenue", "OpportunityQuantity", "RLM_MFG_Acct_Mgr_Forecasted_Revenue__c",
           "RLM_MFG_Acct_Mgr_Forecasted_Quantity__c")
FACT_DATE = "PeriodStartDate"
# The org sets these itself on every save, whatever a load sends.
CALCULATED = ("ForecastedRevenue", "ForecastedQuantity")
# What the plan writes, parents first, and the key that finds each record again.
WRITTEN = (("Account", ("Name",)), (PARTNER, ("Name",)), (FACT, FACT_KEY))


def _lookup(parent, key_field, *children):
    return {"object": parent, "keyFields": [key_field],
            "children": [{"objects": [child], "idColumn": id_column, "keyColumns": [key_column]}
                         for child, id_column, key_column in children]}


AAF_LOOKUPS = {"lookups": [
    _lookup("AdvAccountForecastSet", "DeveloperName",
            (PARTNER, "AdvAccountForecastSetId", "AdvAccountForecastSet.DeveloperName")),
    _lookup("Period", "FullyQualifiedLabel", (FACT, "PeriodId", "Period.FullyQualifiedLabel")),
    _lookup("Product2", "StockKeepingUnit", (FACT, "ProductId", "Product.StockKeepingUnit")),
    _lookup("ProductCategory", "Code", (FACT, "RLM_MFG_Category__c", CATEGORY_CODE)),
]}


def _stop(message: str) -> CommandException:
    return CommandException(f"{message}\nNothing was loaded.")


def _count(label: str):
    """`FQ4 FY 2026` as a number that is one more for the next quarter, or None for any other text."""
    match = re.fullmatch(r"FQ([1-4]) FY (\d{4})", label)
    return int(match[2]) * 4 + int(match[1]) - 1 if match else None


def _in_quarters(rows: list, quarters: dict) -> list:
    """The rows with each quarter's label replaced where it stands: its column, the `$$` key, the end of the name."""
    moved = []
    for row in rows:
        old = row[QUARTER]
        new, row = quarters.get(old, old), dict(row)
        for column in row:
            if column.startswith("$$"):
                row[column] = ";".join(new if part == old else part for part in row[column].split(";"))
        if row.get("Name", "").endswith(old):
            row["Name"] = row["Name"][:-len(old)] + new
        moved.append({**row, QUARTER: new})
    return moved


class LoadAAFData(CheckedLoadSFDMUData):
    """`CheckedLoadSFDMUData` for mfg-aaf: the quarters moved and the parents resolved first, the result read back after."""

    task_options = {**CheckedLoadSFDMUData.task_options, "last_orders_quarter": {
        "description": "The quarter in which the plan's last quarter with orders is loaded; the others keep their distance "
                       "from it. 'current' (the default): the org's current fiscal quarter, or where the org already has the "
                       "plan's facts. A label the org has, such as 'FQ4 FY 2026': that quarter. 'file': the quarters in the "
                       "file. A label or 'file' stops when the task recognises the facts on the org in other quarters.",
        "required": False}}
    WRITTEN = WRITTEN
    CALCULATED = CALCULATED
    UNIQUE_NAMES = (("Account", "account"), (PARTNER, "forecast partner"))
    ATTACHED = "facts"

    def _apply_parent_id_lookups(self) -> None:
        if not os.path.isfile(os.path.join(self.pathtoexportjson, EXPORT_JSON_FILENAME)):
            return  # no plan to copy: the next step refuses it and names the path
        self._ensure_temp_plan_copy("sfdmu_aaf_")
        self._refuse_shared_names()  # before the facts of two forecasts are read as one
        self._move_quarters()
        if not sfdmu_id_lookups.load_lookups(self.pathtoexportjson):
            path = os.path.join(self.pathtoexportjson, sfdmu_id_lookups.LOOKUPS_FILENAME)
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(AAF_LOOKUPS, handle)
        try:
            super()._apply_parent_id_lookups()
        except sfdmu_id_lookups.IdLookupError as exc:
            raise _stop(str(exc)) from exc

    def _move_quarters(self) -> None:
        """Write the facts' quarters for this org into the temp copy, and keep the change for the read-back."""
        self._quarters = {}
        path = os.path.join(self.pathtoexportjson, f"{FACT}.csv")
        header, rows = sfdmu_id_lookups._read_csv(path) if os.path.isfile(path) else ([], [])
        if not rows or not {QUARTER, SKU, PARTNER_NAME} <= set(header):
            return  # the checks that follow refuse it and say why
        wanted = (self.options.get("last_orders_quarter") or "current").strip()
        counts = {row[QUARTER]: _count(row[QUARTER]) for row in rows}
        with_orders = [counts[row[QUARTER]] for row in rows if any(_key_text(row.get(column)) for column in ORDERS)]
        if None in counts.values() or not with_orders:
            if wanted == "file":
                return
            raise _stop(f"{FACT}.csv has a period that is not a quarter such as FQ4 FY 2026, or no orders, so its "
                        "quarters cannot be moved. To load it as it is: -o last_orders_quarter file")
        last = max(with_orders)
        last_label = next(label for label, count in counts.items() if count == last)

        org = sfdmu_cli_org(self.org_config, self.options.get("targetusername"))
        periods = sf_query_records(org, "SELECT FullyQualifiedLabel, StartDate, EndDate FROM Period "
                                        "WHERE Type = 'Quarter' ORDER BY StartDate")
        labels = [period["FullyQualifiedLabel"] for period in periods]
        # A distance is a place in the org's list of quarters less a count in the file.
        distance, held, why = self._distance_on_the_org(org, header, rows, counts, labels)
        if held and distance is None and why:  # the first quarter the org's facts have
            place = labels.index(why) + last - min(counts.values())
            why = f" The org's facts begin in {why}. If the load began there, it is {self._at(labels, place)}."
        if wanted == "current" and distance is None:
            if held:
                raise _stop(
                    f"The org has {held} fact(s) of this forecast, and their figures do not say which quarters the plan was "
                    "loaded in. If the forecast is not the plan's, or its facts have no RLM_MFG_Category__c, rename it on the "
                    "org. Otherwise it was loaded with an earlier version of the figures, or they were changed by hand. To write "
                    "the plan's figures over them, name the quarter in which that load put the last orders "
                    f"({last_label} in the file): -o last_orders_quarter '<label>'. Check it on the org first: with a wrong one "
                    f"the load is not stopped, and mixes the figures.{why}")
            today = [period["FullyQualifiedLabel"] for period in sf_query_records(
                org, "SELECT FullyQualifiedLabel FROM Period "
                     "WHERE Type = 'Quarter' AND StartDate <= TODAY AND EndDate >= TODAY")]
            if len(today) != 1:
                raise _stop("The org has no fiscal quarter for today, or more than one.")
            distance, why = labels.index(today[0]) - last, "the org's current quarter"
        elif wanted != "current":
            label = last_label if wanted == "file" else wanted
            if label not in labels:
                raise _stop(f"The org has no quarter {label} (last_orders_quarter). It has "
                            f"{self._range(labels)}.")
            if distance not in (None, labels.index(label) - last):
                raise _stop(
                    f"The org already has this forecast, with its last orders in {self._at(labels, last + distance)}, so "
                    f"loading it with {label} would add the facts again. Leave last_orders_quarter out, or rename the "
                    "forecast on the org first.")
            distance, why = labels.index(label) - last, "last_orders_quarter"

        first, end = min(counts.values()) + distance, max(counts.values()) + distance
        if first < 0 or end >= len(labels):
            raise _stop(
                f"The plan needs {last + distance - first} quarters before and {end - last - distance} after the one "
                f"with its last orders, {self._at(labels, last + distance)}. The org has {self._range(labels)}. To load "
                "it around another quarter: -o last_orders_quarter '<label>'")
        used = periods[first:end + 1]
        for before, after in zip(used, used[1:]):
            if date.fromisoformat(before["EndDate"]) + timedelta(days=1) != date.fromisoformat(after["StartDate"]):
                raise _stop(f"The org lacks a quarter between {before['FullyQualifiedLabel']} and "
                            f"{after['FullyQualifiedLabel']}.")
        self._quarters = {label: labels[count + distance] for label, count in counts.items()}
        if any(old != new for old, new in self._quarters.items()):
            if any(_key_text(row.get(FACT_DATE)) for row in rows):
                raise _stop(f"{FACT}.csv fills {FACT_DATE}, which would keep its date while the quarters move. Leave it "
                            "blank, or load the file's own quarters: -o last_orders_quarter file")
            sfdmu_id_lookups._write_csv(path, header, _in_quarters(rows, self._quarters))
        self.logger.info(f"Quarters: the last one with orders, {last_label} in the files, is loaded as "
                         f"{labels[last + distance]} ({why}). {len(rows)} facts: {labels[first]} to {labels[end]}.")

    @staticmethod
    def _distance_on_the_org(org: str, header: list, rows: list, counts: dict, labels: list) -> tuple:
        """`(distance or None, how many facts of the plan's products the org has, why)`, by the figures they hold.

        Without a distance, `why` is the first quarter of those facts, or "".
        """
        figures = [column for column in FIGURES if column in header]
        partners = ", ".join(soql_quote(name) for name in sorted({_key_text(row[PARTNER_NAME]) for row in rows}))
        by_product = {}
        for row in rows:
            by_product.setdefault(row[SKU], []).append(row)
        value = sfdmu_id_lookups._record_value
        facts = [fact for fact in sf_query_records(
            org, f"SELECT {', '.join((QUARTER, SKU, *figures))} FROM {FACT} WHERE {PARTNER_NAME} IN ({partners})")
            if value(fact, SKU) in by_product]
        votes = Counter(
            labels.index(value(fact, QUARTER)) - counts[row[QUARTER]]
            for fact in facts if value(fact, QUARTER) in labels for row in by_product[value(fact, SKU)]
            if all(_same(row[column], fact[column], 6) for column in figures))
        best = votes.most_common(2)
        if not best or (len(best) == 2 and best[0][1] == best[1][1]):
            quarters = {value(fact, QUARTER) for fact in facts}
            return None, len(facts), next((label for label in labels if label in quarters), "")
        return best[0][0], len(facts), f"where the org already has it: {best[0][1]} of {len(facts)} facts match"

    @staticmethod
    def _range(labels: list) -> str:
        return f"{labels[0]} to {labels[-1]}" if labels else "no quarters"

    @staticmethod
    def _at(labels: list, place: int) -> str:
        return labels[place] if 0 <= place < len(labels) else "a quarter the org does not have"

    def _rows_to_compare(self, name: str) -> tuple:
        header, rows = super()._rows_to_compare(name)
        return header, _in_quarters(rows, self._quarters) if name == FACT and self._quarters else rows


class TestAAFIdempotency(LoadAAFData):
    """Load mfg-aaf twice with `LoadAAFData`: the second load must know the first one's facts and change no record or key.

    The second load does not get `last_orders_quarter`, so it has to find the quarters from the facts on the org. The exception is
    a plan that cannot be moved (periods that are not quarters, or no orders): it loads only with `file`, both times. Records are
    compared by Id and key, not only counted. Each load also makes its own checks and compares every value it sent.
    """

    task_options = {
        "pathtoexportjson": LoadAAFData.task_options["pathtoexportjson"],
        "last_orders_quarter": {
            "description": "The quarter for the first load only, as on insert_mfg_aaf_data; the second load gets it only for a "
                           "plan that loads with nothing but 'file'. On an org without the forecast, a label other than the "
                           "current quarter tests that the second load follows the facts and not the date.",
            "required": False}}

    def _distance_on_the_org(self, *args) -> tuple:
        self._recognised = super()._distance_on_the_org(*args)
        return self._recognised

    def _run_task(self) -> None:
        self.logger.info("First load.")
        super()._run_task()
        first = self._records()
        moves = bool(self._quarters)  # empty only for a plan that cannot be moved, loaded with `file`
        if moves:
            self.options.pop("last_orders_quarter", None)
        self.logger.info(f"Second load, {'without' if moves else 'again with'} last_orders_quarter.")
        self._recognised = (None, 0, "")
        try:
            super()._run_task()
        except CommandException as exc:
            raise CommandException("mfg-aaf is not idempotent, or could not be loaded again: the first load was written, and the "
                                   f"second one failed. Its message, about the second load only:\n{exc}") from exc
        second = self._records()

        problems = []
        if moves and self._recognised[0] is None:
            problems.append("The second load did not recognise the facts of the first, so it placed them by the date.")
        for name, _ in self.WRITTEN:
            before, after = first[name], second[name]
            for what, keys in (
                    ("added", [after[i] for i in after.keys() - before.keys()]),
                    ("gone", [before[i] for i in before.keys() - after.keys()]),
                    ("under another key", [f"{before[i]} -> {after[i]}" for i in before.keys() & after.keys()
                                           if before[i] != after[i]])):
                if keys:
                    problems.append(f"{name}: {len(keys)} {what}, e.g. {min(keys)}")
        if problems:
            raise CommandException("\n".join(["mfg-aaf is not idempotent: the second load changed what the first left.", *problems]))
        self.logger.info(f"Idempotent: the second load kept {', '.join(f'{len(second[name])} {name}' for name, _ in self.WRITTEN)}, "
                         "each with its Id and key"
                         + (f"; it placed the facts {self._recognised[2]}." if moves else "."))

    def _records(self) -> dict:
        """`{object: {Id: key}}` for every record under the plan's names, in whatever quarter and for whatever product.

        Facts without a partner count too: the org accepts them, and a load that lost the partner would add them.
        """
        org = sfdmu_cli_org(self.org_config, self.options.get("targetusername"))
        held = {}
        for name, key in self.WRITTEN:
            _, rows = self._rows_to_compare(name)
            names = ", ".join(soql_quote(value) for value in sorted({_key_text(row[key[0]]) for row in rows}))
            held[name] = {record["Id"]: ";".join(_key_text(sfdmu_id_lookups._record_value(record, column)) for column in key)
                          for record in sf_query_records(
                              org, f"SELECT Id, {', '.join(key)} FROM {name} WHERE {key[0]} IN ({names}) OR {key[0]} = null")}
        return held


class ExtractAAFData(ExtractSFDMUData):
    """`ExtractSFDMUData` for mfg-aaf: stops without facts, or when one has no category code."""

    def _collect_output(self, work_dir: str) -> str:
        output_dir = super()._collect_output(work_dir)
        path = os.path.join(output_dir, f"{FACT}.csv")
        _, rows = sfdmu_id_lookups._read_csv(path) if os.path.isfile(path) else ([], [])
        if not rows:
            raise CommandException(f"The extraction holds no facts ({path} is missing or empty). Check that the org "
                                   f"has {FACT} records and that the user can read them.")
        blank = [row.get("Name") for row in rows if not _key_text(row.get(CATEGORY_CODE))]
        if blank:
            raise CommandException(
                f"{CATEGORY_CODE} is empty on {len(blank)} of {len(rows)} fact(s) in {path}, e.g. "
                f"{blank[0]!r}. Look at RLM_MFG_Category__c on those facts in the org. If it is set, SFDMU did not "
                "export the code: check its version. If it is empty and the fact is the plan's, set it. If it "
                "is another forecast's, leave it, and extract with a copy of the plan (pathtoexportjson) "
                "whose fact query leaves that forecast out. "
                "Do not load this extraction; it was not post-processed.")
        return output_dir
