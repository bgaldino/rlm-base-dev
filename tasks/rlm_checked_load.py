"""Load an SFDMU plan with checks before it and a read-back after it.

SFDMU matches records by the key it is given and says nothing when that goes wrong: with two records of one name it
picks one, and it sends a child whose parent it cannot find with a blank lookup. `CheckedLoadSFDMUData` stops before
loading in both cases, for the names a subclass lists, and compares what the org holds with the files after it.
"""
import json
import os
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

# Import before CumulusCI (see tasks/rlm_sfdmu.py).
from tasks.rlm_sfdmu import (EXPORT_JSON_FILENAME, LoadSFDMUData, sf_query_records, sfdmu_cli_org, sfdmu_export,
                             sfdmu_id_lookups)
from tasks.soql_utils import option_flag, soql_quote

from cumulusci.core.exceptions import CommandException, TaskOptionsError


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


def _with_split_keys(rows: list) -> list:
    """The rows, with `Parent.$$A$B.C` (`a;b`) also as `Parent.A` and `Parent.B.C`: SFDMU's composite lookup column."""
    composite = [column for column in (rows[0] if rows else ()) if ".$$" in column]
    for row in rows:
        for column in composite:
            parent, _, fields = column.partition(".$$")
            fields, values = fields.split("$"), _key_text(row[column]).split(";")
            row.update(zip((f"{parent}.{field}" for field in fields), values if len(values) == len(fields)
                           else [""] * len(fields)))
    return rows


class CheckedLoadSFDMUData(LoadSFDMUData):
    """`LoadSFDMUData` that refuses names the org has twice or not at all, and reads back what it wrote."""

    # What the plan writes, parents first, and the key that finds each record again.
    WRITTEN = ()
    # Columns the org sets itself on every save, whatever a load sends.
    CALCULATED = ()
    # (object, label): the org may hold only one record of each Name in the object's CSV.
    UNIQUE_NAMES = ()
    # (object, column, looked up object, its field, label, what to do): every row of that object's CSV names, in that
    # column, a record that must be on the org.
    REQUIRED = ()
    # Lookup columns that a file carries and the plan's queries name only by Id, so they are not compared.
    NOT_COMPARED = ()
    # What hangs off the uniquely named records, for the message when a CSV names none.
    ATTACHED = "records"

    def _apply_parent_id_lookups(self) -> None:
        super()._apply_parent_id_lookups()
        if os.path.isfile(os.path.join(self.pathtoexportjson, EXPORT_JSON_FILENAME)):
            sent = {name: self._csv_to_load(name) for name, _ in self.WRITTEN}  # what the read-back reads
            self._refuse_missing()
            self._refuse_shared_names()
            for name, rows in sent.items():
                if not rows:
                    raise CommandException(f"{name}.csv has no rows, so there would be nothing to read back.\n"
                                           "Nothing was loaded.")

    def _refuse_missing(self) -> None:
        """Stop when the org lacks a record that the plan only looks up."""
        org = sfdmu_cli_org(self.org_config, self.options.get("targetusername"))
        for name, column, parent, field, label, advice in self.REQUIRED:
            values = sorted({_key_text(row.get(column)) for row in self._csv_to_load(name)})
            if not all(values) or not values:
                raise CommandException(f"{name}.csv has a row that names no {label} in {column}, or no rows.\n"
                                       "Nothing was loaded.")
            held = {record[field] for record in sf_query_records(
                org, f"SELECT {field} FROM {parent} WHERE {field} IN ({', '.join(map(soql_quote, values))})")}
            missing = [value for value in values if value not in held]
            if missing:
                raise CommandException(f"The org has no {label} {', '.join(missing)}, which the plan looks up. "
                                       f"{advice}\nNothing was loaded.")

    def _csv_to_load(self, name: str) -> list:
        try:
            return sfdmu_id_lookups._read_csv(os.path.join(self.pathtoexportjson, f"{name}.csv"))[1]
        except FileNotFoundError:
            raise CommandException(f"The plan has no {name}.csv.\nNothing was loaded.") from None

    def _refuse_shared_names(self) -> None:
        """Stop when the org has two records with a name the plan matches on."""
        org = sfdmu_cli_org(self.org_config, self.options.get("targetusername"))
        for name, label in self.UNIQUE_NAMES:
            names = sorted({row["Name"] for row in self._csv_to_load(name) if row.get("Name")})
            if not names:
                raise CommandException(f"{name}.csv names no {label}, so the plan has nothing to attach its "
                                       f"{self.ATTACHED} to.\nNothing was loaded.")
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
        results = {name: self._compare(name, key) for name, key in self.WRITTEN}
        self.return_values = {name: counts for name, (counts, _) in results.items()}
        problems = [line for _, lines in results.values() for line in lines]
        calculated = (f"{' and '.join(self.CALCULATED)} are not compared: the org calculates them."
                      if self.CALCULATED else "")
        filled = [column for column in self.NOT_COMPARED if self._holds_a_value(column)]
        if filled:
            self.logger.warning(f"NOT compared with the org, although the files hold values: {', '.join(filled)}. "
                                "Check them there yourself.")
        if not problems:
            totals = ", ".join(f"{counts['expected']} {name}" for name, (counts, _) in results.items())
            besides = ", apart from the columns named in the warning" if filled else ""
            blank = [column for column in self.NOT_COMPARED if column not in filled]
            self.logger.info(" ".join(filter(None, [
                f"Read back {totals}: each is on the org once and holds every value the plan sends{besides}.",
                f"Not compared, and blank in the files: {', '.join(blank)}." if blank else "", calculated])))
            return
        message = "\n".join(filter(None, ["The org does not hold what the plan sends.", *problems, calculated]))
        if option_flag(self.options.get("fail_on_row_errors"), "fail_on_row_errors", TaskOptionsError, True):
            raise CommandException(message)
        self.logger.warning(message)

    def _holds_a_value(self, column: str) -> bool:
        name, _, field = column.partition(".")
        _, rows = sfdmu_id_lookups._read_csv(os.path.join(self.options["pathtoexportjson"], f"{name}.csv"))
        return any(_key_text(row.get(field)) for row in rows)

    def _rows_to_compare(self, name: str) -> tuple:
        """`(header, rows)` that the org should hold: the file's own. A load that changes rows on the way overrides it."""
        return sfdmu_id_lookups._read_csv(os.path.join(self.options["pathtoexportjson"], f"{name}.csv"))

    def _compare(self, name: str, key: tuple) -> tuple:
        """`({counts}, [problem lines])` for the records of one object."""
        plan = self.options["pathtoexportjson"]
        header, rows = self._rows_to_compare(name)
        rows = _with_split_keys(rows)
        if not rows:
            raise CommandException(f"{name}.csv has no rows, so there is nothing to read back.")
        columns = self._sent_columns(plan, name, list(dict.fromkeys((*header, *rows[0]))))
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

    @classmethod
    def _sent_columns(cls, plan: str, name: str, header: list) -> list:
        """The columns of the file that SFDMU writes: those a query of the plan names, in any pass that writes."""
        with open(os.path.join(plan, EXPORT_JSON_FILENAME), encoding="utf-8") as handle:
            passes = sfdmu_export.normalize_object_sets(json.load(handle))
        fields = {field for one in passes for item in one.get("objects", [])
                  if sfdmu_export.extract_object_name(item.get("query", "")) == name
                  and not sfdmu_export.is_js_truthy(item.get("excluded"))
                  and sfdmu_export.resolve_operation(item.get("operation")) != "readonly"
                  for field in sfdmu_export.parse_select_fields(item["query"])}
        composite = {f"{column.partition('.$$')[0]}.{field}" for column in header if ".$$" in column
                     and f"{column.partition('.$$')[0]}Id" in fields for field in column.partition(".$$")[2].split("$")}
        return [column for column in header if column in fields | composite and column not in ("Id", *cls.CALCULATED)]
