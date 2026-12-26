"""Load the mfg-aaf plan (Advanced Account Forecasting) and read the facts back; extract it.

The plan's forecast facts hang off an account the plan creates and four parents it only reads: Period,
Product2, ProductCategory and AdvAccountForecastSet. SFDMU loads a child whose parent it cannot find with a
blank lookup, so a parent missing from the org would leave orphaned facts, and add them again on
the next load, because their key would not match. `AAF_LOOKUPS` resolves those four on the target
org before anything is loaded, through the shared step in `scripts/sfdmu_id_lookups.py`. A plan that
ships its own `parent_id_lookups.json` uses that instead. The load also stops first when the org has
two accounts, or two forecast partners, with a name the plan sends: SFDMU would pick one of them.

The plan deletes nothing. A reload updates its own records by key and leaves other forecasts alone.

The extraction stops when it holds no facts, or when a fact comes back without its category code,
which is part of its key.
"""
import json
import os
from collections import Counter

# Import before CumulusCI (see tasks/rlm_sfdmu.py).
from tasks.rlm_sfdmu import (EXPORT_JSON_FILENAME, ExtractSFDMUData, LoadSFDMUData, sf_query_records,
                             sfdmu_cli_org, sfdmu_id_lookups)
from tasks.soql_utils import option_flag, soql_quote

from cumulusci.core.exceptions import CommandException, TaskOptionsError

FACT = "AdvAccountForecastFact"
PARTNER = "AdvAcctForecastSetPartner"
PARTNER_NAME = f"{PARTNER}.Name"
CATEGORY_CODE = "RLM_MFG_Category__r.Code"
# The fact's natural key: the plan's externalId.
FACT_KEY = (PARTNER_NAME, "Period.FullyQualifiedLabel", "Product.StockKeepingUnit", CATEGORY_CODE,
            "Account.Name")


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


class LoadAAFData(LoadSFDMUData):
    """`LoadSFDMUData` for mfg-aaf: parents resolved first, forecast facts read back after."""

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
            self._read_back_facts()

    def _read_back_facts(self) -> None:
        """Check that the org holds each fact of the plan once, by its natural key.

        Compares keys only, not amounts. Facts under other keys are not reported.
        """
        _, rows = sfdmu_id_lookups._read_csv(os.path.join(self.options["pathtoexportjson"], f"{FACT}.csv"))
        expected = Counter(tuple(_key_text(row.get(column)) for column in FACT_KEY) for row in rows)
        if not expected:
            raise CommandException(f"{FACT}.csv has no rows, so there is nothing to read back.")
        partners = ", ".join(soql_quote(name) for name in sorted({key[0] for key in expected}))
        records = sf_query_records(
            sfdmu_cli_org(self.org_config, self.options.get("targetusername")),
            f"SELECT {', '.join(FACT_KEY)} FROM {FACT} WHERE {PARTNER_NAME} IN ({partners})")
        found = Counter(tuple(_key_text(sfdmu_id_lookups._record_value(record, column)) for column in FACT_KEY)
                        for record in records)
        missing = expected - found
        repeated = Counter({key: found[key] - n for key, n in expected.items() if found[key] > n})
        self.return_values = {"facts_expected": sum(expected.values()),
                              "facts_missing": sum(missing.values()),
                              "facts_repeated": sum(repeated.values())}
        if not missing and not repeated:
            self.logger.info(f"Read back {sum(expected.values())} {FACT} record(s): each is on the org once.")
            return
        lines = [f"{FACT} read-back: {sum(missing.values())} of {sum(expected.values())} missing, "
                 f"{sum(repeated.values())} extra copies."]
        lines += [f"  missing: {';'.join(key)}" for key in sorted(missing)[:5]]
        lines += [f"  repeated: {';'.join(key)}" for key in sorted(repeated)[:5]]
        message = "\n".join(lines)
        if option_flag(self.options.get("fail_on_row_errors"), "fail_on_row_errors", TaskOptionsError, True):
            raise CommandException(message)
        self.logger.warning(message)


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
