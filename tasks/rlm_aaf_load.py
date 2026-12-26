"""Load the mfg-aaf plan (Advanced Account Forecasting) and read back what it wrote; extract it.

The plan's forecast facts hang off an account the plan creates and four parents it only reads: Period,
Product2, ProductCategory and AdvAccountForecastSet. SFDMU loads a child whose parent it cannot find with a
blank lookup, so a parent missing from the org would leave orphaned facts, and add them again on
the next load, because their key would not match. `AAF_LOOKUPS` resolves those four on the target
org before anything is loaded, through the shared step in `scripts/sfdmu_id_lookups.py`. A plan that
ships its own `parent_id_lookups.json` uses that instead. The load also stops first when the org has
two accounts, or two forecast partners, with a name the plan sends: SFDMU would pick one of them.

The plan deletes nothing. A reload updates its own records by key and leaves other forecasts alone.

After the load, the account, the partner and every fact are read back and compared with the files: each
is there once, and each field the plan sends holds the value it sent.

The extraction stops when it holds no facts, or when a fact comes back without its category code,
which is part of its key.
"""
import json
import os
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

# Import before CumulusCI (see tasks/rlm_sfdmu.py).
from tasks.rlm_sfdmu import (EXPORT_JSON_FILENAME, ExtractSFDMUData, LoadSFDMUData, sf_query_records,
                             sfdmu_cli_org, sfdmu_export, sfdmu_id_lookups)
from tasks.soql_utils import option_flag, soql_quote

from cumulusci.core.exceptions import CommandException, TaskOptionsError

FACT = "AdvAccountForecastFact"
PARTNER = "AdvAcctForecastSetPartner"
PARTNER_NAME = f"{PARTNER}.Name"
CATEGORY_CODE = "RLM_MFG_Category__r.Code"
# The fact's natural key: the plan's externalId.
FACT_KEY = (PARTNER_NAME, "Period.FullyQualifiedLabel", "Product.StockKeepingUnit", CATEGORY_CODE,
            "Account.Name")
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


def _key_text(value) -> str:
    return "" if value in (None, "#N/A") else str(value)


def _same(sent, held, scale) -> bool:
    """Whether the org holds what the file sends. The org rounds a number to the field's scale."""
    sent = _key_text(sent)
    if not isinstance(held, (int, float)) or isinstance(held, bool):
        return sent == sfdmu_id_lookups._as_text(held)
    try:
        return Decimal(sent).quantize(Decimal(1).scaleb(-(scale or 0)), ROUND_HALF_UP) == Decimal(str(held))
    except InvalidOperation:  # blank or not a number
        return False


class LoadAAFData(LoadSFDMUData):
    """`LoadSFDMUData` for mfg-aaf: parents resolved first, what was written read back after."""

    def _apply_parent_id_lookups(self) -> None:
        if not os.path.isfile(os.path.join(self.pathtoexportjson, EXPORT_JSON_FILENAME)):
            return  # no plan to copy: the next step refuses it and names the path
        if not sfdmu_id_lookups.load_lookups(self.pathtoexportjson):
            self._ensure_temp_plan_copy("sfdmu_aaf_")
            path = os.path.join(self.pathtoexportjson, sfdmu_id_lookups.LOOKUPS_FILENAME)
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(AAF_LOOKUPS, handle)
        try:
            super()._apply_parent_id_lookups()
        except sfdmu_id_lookups.IdLookupError as exc:
            raise CommandException(f"{exc}\nNothing was loaded.") from exc
        self._refuse_shared_names()

    def _refuse_shared_names(self) -> None:
        """Stop when the org has two records with a name the plan matches on."""
        org = sfdmu_cli_org(self.org_config, self.options.get("targetusername"))
        for name, label in (("Account", "account"), (PARTNER, "forecast partner")):
            _, rows = sfdmu_id_lookups._read_csv(os.path.join(self.pathtoexportjson, f"{name}.csv"))
            names = sorted({row["Name"] for row in rows if row.get("Name")})
            if not names:
                raise CommandException(f"{name}.csv names no {label}, so the plan has nothing to attach its "
                                       "facts to.\nNothing was loaded.")
            records = sf_query_records(
                org, f"SELECT Name FROM {name} WHERE Name IN ({', '.join(map(soql_quote, names))})")
            shared = sorted(key for key, n in Counter(record["Name"] for record in records).items() if n > 1)
            if shared:
                raise CommandException(f"More than one {label} on the org is named {', '.join(shared)}, and the plan "
                                       f"matches each {label} by name. Rename the extra ones.\nNothing was loaded.")

    def _run_task(self) -> None:
        super()._run_task()
        if not option_flag(self.options.get("simulation"), "simulation", TaskOptionsError):
            self._read_back()

    def _read_back(self) -> None:
        """Compare each record the plan writes with the org. Reads only.

        A record under another key is not reported: it is not the plan's.
        """
        results = {name: self._compare(name, key) for name, key in WRITTEN}
        self.return_values = {name: counts for name, (counts, _) in results.items()}
        problems = [line for _, lines in results.values() for line in lines]
        calculated = f"{' and '.join(CALCULATED)} are not compared: the org calculates them."
        if not problems:
            totals = ", ".join(f"{counts['expected']} {name}" for name, (counts, _) in results.items())
            self.logger.info(f"Read back {totals}: each is on the org once and holds every value the plan sends. "
                             + calculated)
            return
        message = "\n".join(["The org does not hold what the plan sends.", *problems, calculated])
        if option_flag(self.options.get("fail_on_row_errors"), "fail_on_row_errors", TaskOptionsError, True):
            raise CommandException(message)
        self.logger.warning(message)

    def _compare(self, name: str, key: tuple) -> tuple:
        """`({counts}, [problem lines])` for the records of one object."""
        plan = self.options["pathtoexportjson"]
        header, rows = sfdmu_id_lookups._read_csv(os.path.join(plan, f"{name}.csv"))
        if not rows:
            raise CommandException(f"{name}.csv has no rows, so there is nothing to read back.")
        columns = self._sent_columns(plan, name, header)
        org = sfdmu_cli_org(self.org_config, self.options.get("targetusername"))
        first = ", ".join(soql_quote(value) for value in sorted({_key_text(row.get(key[0])) for row in rows}))
        records = sf_query_records(
            org, f"SELECT {', '.join(dict.fromkeys((*key, *columns)))} FROM {name} WHERE {key[0]} IN ({first})")
        scales = {field["QualifiedApiName"]: field["Scale"] for field in sf_query_records(
            org, "SELECT QualifiedApiName, Scale FROM FieldDefinition "
                 f"WHERE EntityDefinition.QualifiedApiName = {soql_quote(name)}")}

        def held(record, column):
            return sfdmu_id_lookups._record_value(record, column)

        sent = {tuple(_key_text(row.get(column)) for column in key): row for row in rows}
        if len(sent) < len(rows):
            raise CommandException(f"{name}.csv names the same record more than once, so the load cannot be "
                                   f"checked. Its key is {';'.join(key)}.")
        found = Counter()
        different = []
        for record in records:
            record_key = tuple(_key_text(held(record, column)) for column in key)
            found[record_key] += 1
            if record_key in sent:
                wrong = [f"{column} sent {_key_text(sent[record_key][column]) or 'blank'}, "
                         f"org holds {_key_text(held(record, column)) or 'blank'}"
                         for column in columns
                         if not _same(sent[record_key][column], held(record, column), scales.get(column))]
                if wrong:
                    different.append(f"  differs: {';'.join(record_key)}: {'; '.join(wrong)}")
        missing = [k for k in sent if not found[k]]
        repeated = [k for k in sent if found[k] > 1]
        counts = {"expected": len(rows), "missing": len(missing), "repeated": sum(found[k] - 1 for k in repeated),
                  "different": len(different)}
        if not (missing or repeated or different):
            return counts, []
        return counts, [
            f"{name}: of {len(rows)}, {counts['missing']} missing (absent, or a lookup in the key points elsewhere), "
            f"{counts['repeated']} extra copies, {len(different)} with other values.",
            *(f"  missing: {';'.join(k)}" for k in sorted(missing)[:5]),
            *(f"  repeated: {';'.join(k)}" for k in sorted(repeated)[:5]),
            *sorted(different)[:5]]

    @staticmethod
    def _sent_columns(plan: str, name: str, header: list) -> list:
        """The columns of the file that SFDMU writes: those a query of the plan names, in any pass that writes."""
        with open(os.path.join(plan, EXPORT_JSON_FILENAME), encoding="utf-8") as handle:
            passes = sfdmu_export.normalize_object_sets(json.load(handle))
        fields = {field for one in passes for item in one.get("objects", [])
                  if sfdmu_export.extract_object_name(item.get("query", "")) == name
                  and not sfdmu_export.is_js_truthy(item.get("excluded"))
                  and sfdmu_export.resolve_operation(item.get("operation")) != "readonly"
                  for field in sfdmu_export.parse_select_fields(item["query"])}
        return [column for column in header if column in fields and column not in ("Id", *CALCULATED)]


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
