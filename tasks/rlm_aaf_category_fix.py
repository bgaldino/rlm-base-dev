"""Restore `Category__r.Code` in an mfg-aaf extraction.

The extraction leaves `#N/A` (blank once post-processed) in this custom relationship column of
AdvAccountForecastFact.csv, although the org has the value. The shared code backfill in
`ExtractSFDMUData` cannot help: it joins on `Category__r.Name`, which the plan does not extract.
This task reads the codes from the org by fact Name and fills the raw and processed CSVs.
"""
import os
import re

# Import before CumulusCI (see tasks/rlm_sfdmu.py).
from tasks.rlm_sfdmu import sf_query_records, sfdmu_cli_org, sfdmu_id_lookups
from tasks.soql_utils import option_text

from cumulusci.core.exceptions import CommandException, TaskOptionsError
from cumulusci.tasks.salesforce import BaseSalesforceTask

FACT = "AdvAccountForecastFact"
CODE_COLUMN = "Category__r.Code"
BLANK = ("", "#N/A", None)
_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{6}")  # the directory name ExtractSFDMUData gives a run


class FixAAFCategoryExtraction(BaseSalesforceTask):
    """Fill blank Category__r.Code values in an mfg-aaf extraction. Reads the org, writes local CSVs."""

    task_options = {
        "extraction_dir": {
            "description": (
                "Extraction output directory to fix. If omitted, the most recent one in "
                "datasets/sfdmu/extractions/mfg-aaf/."
            ),
            "required": False,
        },
        "sourceusername": {
            "description": (
                "Username or alias of the org the extraction came from. Defaults to the current CCI "
                "org; ignored for a scratch org, as in the extract task."
            ),
            "required": False,
        },
    }

    def _run_task(self) -> None:
        extraction_dir = (option_text(self.options.get("extraction_dir"), "extraction_dir", TaskOptionsError)
                          or self._find_latest_extraction())
        source = option_text(self.options.get("sourceusername"), "sourceusername", TaskOptionsError)
        raw = os.path.join(extraction_dir, f"{FACT}.csv")
        if not os.path.isfile(raw):
            raise CommandException(f"Not an mfg-aaf extraction, {FACT}.csv not found: {raw}")
        processed = os.path.join(extraction_dir, "processed", f"{FACT}.csv")
        paths = [raw] + ([processed] if os.path.isfile(processed) else [])

        codes = self._query_category_codes(sfdmu_cli_org(self.org_config, source))
        # Work out every file before writing any, so a refused one leaves both as they were.
        results = [(path, *self._fill(path, codes)) for path in paths]
        for path, header, rows, filled, uncategorized in results:
            sfdmu_id_lookups._write_csv(path, header, rows)
            self.logger.info(f"{path}: filled {CODE_COLUMN} on {filled} of {len(rows)} row(s); "
                             f"{uncategorized} have no category on the org.")
        self.return_values = {"extraction_dir": extraction_dir,
                              "rows_filled": {path: filled for path, _, _, filled, _ in results}}

    def _find_latest_extraction(self) -> str:
        base = os.path.join(self.project_config.repo_root, "datasets", "sfdmu", "extractions", "mfg-aaf")
        runs = [name for name in (os.listdir(base) if os.path.isdir(base) else [])
                if _TIMESTAMP.fullmatch(name) and os.path.isdir(os.path.join(base, name))]
        if not runs:
            raise CommandException(f"No extraction found in {base}. Run the extract first, or set extraction_dir.")
        return os.path.join(base, max(runs))

    def _query_category_codes(self, org: str) -> dict:
        """{fact Name: the set of its category codes, "" for none}; more than one means the Name is shared."""
        codes = {}
        for record in sf_query_records(org, f"SELECT Name, {CODE_COLUMN} FROM {FACT}"):
            code = sfdmu_id_lookups._record_value(record, CODE_COLUMN)
            codes.setdefault(record["Name"], set()).add(code or "")
        return codes

    def _fill(self, path: str, codes: dict) -> tuple:
        """(header, rows, filled, uncategorized) for one CSV; raises when a blank row cannot be settled."""
        header, rows = sfdmu_id_lookups._read_csv(path)
        absent = [column for column in ("Name", CODE_COLUMN) if column not in header]
        if absent:
            raise CommandException(f"{path}: missing column(s) {absent}")
        stale = [column for column in header if "$$" in column and CODE_COLUMN in column]
        if stale:
            raise CommandException(f"{path}: {stale} is built from {CODE_COLUMN} and would keep the blank value.")
        filled = uncategorized = 0
        unknown, shared = set(), set()
        for row in rows:
            if row[CODE_COLUMN] not in BLANK:
                continue
            found = codes.get(row["Name"])
            if found is None:
                unknown.add(row["Name"])
            elif len(found) > 1:
                shared.add(row["Name"])
            elif found == {""}:
                uncategorized += 1
            else:
                row[CODE_COLUMN] = next(iter(found))
                filled += 1
        if unknown:
            raise CommandException(f"{path}: {len(unknown)} fact(s) are not on the org, e.g. {min(unknown)!r}. "
                                   "Point the task at the org the extraction came from.")
        if shared:
            raise CommandException(f"{path}: {len(shared)} fact Name(s) have more than one category on the org, "
                                   f"e.g. {min(shared)!r}. Fill {CODE_COLUMN} by hand for those.")
        return header, rows, filled, uncategorized
