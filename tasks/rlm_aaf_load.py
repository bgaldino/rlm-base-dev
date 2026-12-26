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

# Import before CumulusCI (see tasks/rlm_sfdmu.py).
from tasks.rlm_checked_load import CheckedLoadSFDMUData, _key_text, _same  # noqa: F401 (_same: tests/test_aaf_tasks.py)
from tasks.rlm_sfdmu import EXPORT_JSON_FILENAME, ExtractSFDMUData, sfdmu_id_lookups

from cumulusci.core.exceptions import CommandException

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


class LoadAAFData(CheckedLoadSFDMUData):
    """`CheckedLoadSFDMUData` for mfg-aaf: parents resolved first, what was written read back after."""

    WRITTEN = WRITTEN
    CALCULATED = CALCULATED
    UNIQUE_NAMES = (("Account", "account"), (PARTNER, "forecast partner"))
    ATTACHED = "facts"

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
