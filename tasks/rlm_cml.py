"""
Consolidated CML (Constraint Modeling Language) utility for CumulusCI.

Provides three CCI tasks for managing constraint model data:
  - ExportCML:   Export constraint model metadata + blob from a Salesforce org
  - ImportCML:   Import constraint model metadata + blob into a Salesforce org
  - ValidateCML: Validate CML file structure and ESC association coverage

"""

import base64
import csv
import os
import re
from typing import Any, Dict, List, Optional, Set, Tuple

import requests

# Import before CumulusCI: cumulusci's project_config does sys.modules.setdefault("tasks", <synthetic>) and then
# sets tasks.__path__ = [], which empties the repo package's path, so a later `tasks.soql_utils` import fails.
from tasks.soql_utils import option_flag, project_api_version, requested_names, soql_quote

try:
    from cumulusci.core.tasks import BaseTask
    from cumulusci.tasks.salesforce import BaseSalesforceTask
    from cumulusci.core.exceptions import CumulusCIFailure, TaskOptionsError
except ImportError:
    BaseTask = object
    BaseSalesforceTask = object
    CumulusCIFailure = Exception
    TaskOptionsError = Exception

# ---------------------------------------------------------------------------
# Salesforce object ID prefix -> object name mapping for polymorphic
# ReferenceObjectId resolution on ExpressionSetConstraintObj
# ---------------------------------------------------------------------------
ID_PREFIX_MAP = {
    "01t": "Product2",
    "11B": "ProductClassification",
    "0dS": "ProductRelatedComponent",
}

# ---------------------------------------------------------------------------
# CML validation regex patterns
# ---------------------------------------------------------------------------
# The leading annotation prefix is `(?:@\(.*\)\s*)?`, not `*`: the greedy `.*` already
# spans every `@(...)` on the line, and repeating the group made a non-matching line
# backtrack exponentially in its annotation count (CodeQL py/redos).
TYPE_RE = re.compile(
    r"^\s*(?:@\(.*\)\s*)?type\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?::\s*([A-Za-z_][A-Za-z0-9_]*))?\s*(\{|;)\s*$"
)
DEFINE_RE = re.compile(r"^\s*define\s+([A-Za-z_][A-Za-z0-9_]*)\s+\[(.*)\]\s*$")
RELATION_RE = re.compile(
    r"^\s*(?:@\(.*\)\s*)?relation\s+([A-Za-z_][A-Za-z0-9_]*)\s*:\s*([A-Za-z_][A-Za-z0-9_]*)"
)
EXTERN_RE = re.compile(
    r"^\s*(?:@\(.*\)\s*)?extern\s+([A-Za-z0-9_()]+)\s+([A-Za-z_][A-Za-z0-9_]*)\s*(=\s*[^;]+)?;"
)
CONSTRAINT_LINE_RE = re.compile(
    r"^\s*(?:@\(.*\)\s*)?(constraint|message|preference|require|exclude|rule|setdefault)\b"
)
ORDER_RE = re.compile(r"order\s*\(([^)]*)\)")
FIELD_RE = re.compile(
    r"^\s*(?:@\(.*\)\s*)?(string|int|boolean|decimal(?:\(\d+\))?)\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*([^;]+);"
)
DEFAULT_RE = re.compile(r"defaultValue\s*=\s*(\"[^\"]*\"|[^,\)]+)")
RANGE_RE = re.compile(r"\[\s*(\d+)\s*\.\.\s*(\d+)\s*\]")
ANNOTATION_KEY_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*=")
ANNOTATION_KV_RE = re.compile(
    r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(\"[^\"]*\"|[^,\)]+)"
)
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# Matched right after the relation's type name, so a bracket inside an annotation is not read.
CARDINALITY_RE = re.compile(r"\s*\[\s*(\d+)\s*(?:\.\.\s*(\d+))?\s*\]")
HEADER_DECL_RE = re.compile(r"^\s*(define|property|extern)\b")

# ---------------------------------------------------------------------------
# ESC import failure reporting
# ---------------------------------------------------------------------------
#: Unresolved tags listed inline in the failure message before it truncates and
#: defers the rest to a separate log line.
MAX_INLINE_UNRESOLVED_TAGS = 10


#: A double- or single-quoted CML string literal, honouring backslash escapes.
STRING_LITERAL_RE = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'')


#: CSVs ImportCML reads from a model's data_dir unconditionally (the ESC rows
#: come from data_dir unless a dataset_dirs entry ships its own; the flow's
#: dataset dir does not). ValidateCML's data_dirs mode requires each one.
REQUIRED_MODEL_CSVS = (
    "ExpressionSetDefinitionVersion.csv",
    "ExpressionSetDefinitionContextDefinition.csv",
    "ExpressionSet.csv",
    "ExpressionSetConstraintObj.csv",
)


def expected_blob_filename(esdv: Dict[str, str]) -> str:
    """The ``blobs/`` file ImportCML uploads for an ExpressionSetDefinitionVersion row.

    Shared with ValidateCML so the validator checks exactly the file the import
    reads, not merely any ``.ffxblob`` in the directory.
    """
    devname = esdv.get("DeveloperName") or ""
    version_num = esdv.get("VersionNumber") or "1"
    suffix = f"_V{version_num}"
    base_dev = devname.replace(suffix, "") if suffix in devname else devname
    return f"ESDV_{base_dev}_V{version_num}.ffxblob"


def describe_esc_import_failure(
    import_failed: bool,
    unresolved_tags: List[str],
    esc_total: int,
    created_count: int,
) -> Tuple[str, Optional[List[str]]]:
    """Explain why an ESC import failed, for the caller to raise on.

    ``ImportCML`` creates ESC records inline as it walks the list, so a failure
    part-way leaves the org holding some new rows plus the entire previous
    generation. There are two distinct ways to get there and they used to be
    reported very differently:

    * a reference that will not resolve -- raised, but only after the resolved
      rows had already been written; and
    * ``create_record()`` returning ``None`` while every reference resolved --
      which raised nothing at all, uploaded the blob anyway, logged
      "Import complete" and returned success over a partial ESC set.

    Both now converge here. Returns ``("", None)`` when the import succeeded, so
    the caller can treat a truthy detail as "fail and do not upload the blob".

    The second element is the full sorted tag list when it overflows
    ``MAX_INLINE_UNRESOLVED_TAGS`` and should be logged separately, else ``None``.
    """
    if not import_failed:
        return "", None

    if unresolved_tags:
        unique = sorted(set(unresolved_tags))
        overflow = unique if len(unique) > MAX_INLINE_UNRESOLVED_TAGS else None
        if overflow:
            inline = (
                ", ".join(unique[:MAX_INLINE_UNRESOLVED_TAGS])
                + f" … and {len(unique) - MAX_INLINE_UNRESOLVED_TAGS} more (see log above)"
            )
        else:
            inline = ", ".join(unique)
        return (
            f"{len(unique)} ESC association(s) could not be resolved: {inline}. "
            f"This usually means the product catalog the model configures (qb-pcm or "
            f"mfg-pcm) has not been loaded or contains product names that don't match "
            f"the constraint data plan. Reload that catalog and retry.",
            overflow,
        )

    # Every reference resolved, so this is an API/validation/limit failure.
    return (
        f"{esc_total - created_count} of {esc_total} ESC record(s) failed to be created "
        f"(see the 'Failed to create ExpressionSetConstraintObj' errors above). Every "
        f"reference resolved, so this is an API/validation/limit failure rather than a "
        f"data-matching problem.",
        None,
    )


# ---------------------------------------------------------------------------
# CML annotation dictionaries
# ---------------------------------------------------------------------------
SUPPORTED_ANNOTATIONS = {
    "type": {
        "sequence", "groupBy", "peelable", "sharingCount", "source", "split",
        "virtual", "minInstanceQty", "maxInstanceQty",
        "computeDomainBeforeRelation", "computeDomainBeforeAttribute",
        "computeDomainBeforeAllAttributesAndRelations",
    },
    "port": {
        "closeRelation", "compNumberVar", "configurable",
        "disableCardinalityConstraint", "domainComputation", "filterExpression",
        "generic", "goal", "goalFactory", "noneLeafCardVar", "orderBy",
        "domainOrder", "propagateUp", "relatedAttributes", "relatedRelations",
        "sequence", "sharing", "singleton", "source", "sourceAttribute",
        "sourceContextNode", "sharingExpression", "sharingClass",
        "sharingSource", "readOnly", "allowNewInstance",
        "removeAssetWithZeroQuantity",
    },
    "attribute": {
        "allowOverride", "configurable", "contextPath", "defaultValue",
        "domainComputation", "goal", "goalFactory", "nullAssignable",
        "peelable", "relatedAttributes", "relatedRelations", "sequence",
        "setDefault", "source", "sourceAttribute", "strategy", "tagName",
        "domainScope", "attributeSource", "productGroup",
        "skipParentAttributeValidation",
    },
    "extern": {"contextPath", "tagName"},
    "constraint": {
        "sequence", "abort", "active", "endDate", "startDate", "targetType",
        "skipValidation",
    },
}

BOOLEAN_ANNOTATIONS = {
    "allowOverride", "configurable", "domainComputation", "nullAssignable",
    "setDefault", "closeRelation", "allowNewInstance",
    "disableCardinalityConstraint", "generic", "noneLeafCardVar",
    "propagateUp", "readOnly", "sharing", "singleton", "abort", "active",
    "skipValidation", "peelable",
}

INTEGER_ANNOTATIONS = {
    "sequence", "sharingCount", "maxInstanceQty", "minInstanceQty",
    "productGroup",
}

ENUM_ANNOTATIONS = {
    "split": {"true", "false", "none"},
}


# ===================================================================
# CMLBaseTask -- shared utilities for Export, Import, and Validate
# ===================================================================

class CMLBaseTask(BaseSalesforceTask):
    """Base class providing shared Salesforce REST and CSV utilities.

    Extends BaseSalesforceTask so CCI provides org config and the --org CLI flag.
    """

    task_options: Dict[str, Dict[str, Any]] = {
        "api_version": {
            "description": "Override Salesforce API version (e.g. 67.0)",
            "required": False,
        },
    }

    # -- Auth properties (from CCI org config) -------------------------

    @property
    def _access_token(self) -> str:
        return self.org_config.access_token

    @property
    def _instance_url(self) -> str:
        return self.org_config.instance_url

    @property
    def _api_version(self) -> str:
        return project_api_version(self.project_config, TaskOptionsError, option=self.options.get("api_version"))

    @property
    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self._access_token}",
            "Content-Type": "application/json",
        }

    @property
    def _query_url(self) -> str:
        return f"{self._instance_url}/services/data/v{self._api_version}/query"

    # -- REST helpers --------------------------------------------------

    #: What to do when a query is refused: log it and return what was read so far, or raise.
    _stop_on_failed_query = False

    def _query_failed(self, message: str) -> None:
        self.logger.error(message)
        if self._stop_on_failed_query:
            raise CumulusCIFailure(message)

    def soql_query(self, soql: str) -> List[dict]:
        """Execute a SOQL query and return all records (handles pagination)."""
        records = []
        resp = requests.get(self._query_url, headers=self._headers, params={"q": soql})
        if resp.status_code != 200:
            self._query_failed(f"SOQL query failed ({resp.status_code}): {resp.text}")
            return records
        body = resp.json()
        records.extend(body.get("records", []))
        while not body.get("done", True) and body.get("nextRecordsUrl"):
            url = f"{self._instance_url}{body['nextRecordsUrl']}"
            resp = requests.get(url, headers=self._headers)
            if resp.status_code != 200:
                self._query_failed(f"SOQL query failed on a later page ({resp.status_code}): {resp.text}")
                break
            body = resp.json()
            records.extend(body.get("records", []))
        return records

    def create_record(self, obj_name: str, record: dict) -> Optional[str]:
        """POST a new sObject record. Returns the new record Id or None."""
        url = f"{self._instance_url}/services/data/v{self._api_version}/sobjects/{obj_name}/"
        payload = {k: v for k, v in record.items() if k != "Id"}
        resp = requests.post(url, headers=self._headers, json=payload)
        if resp.status_code == 201:
            new_id = resp.json()["id"]
            self.logger.info(f"Created {obj_name} -> {record.get('Name', record.get('ApiName', new_id))}")
            return new_id
        self.logger.error(f"Failed to create {obj_name}: {resp.status_code} - {resp.text}")
        return None

    def update_record(self, obj_name: str, record_id: str, data: dict) -> bool:
        """PATCH an existing sObject record. Returns True on success."""
        url = f"{self._instance_url}/services/data/v{self._api_version}/sobjects/{obj_name}/{record_id}"
        resp = requests.patch(url, headers=self._headers, json=data)
        if resp.status_code in (200, 204):
            return True
        self.logger.error(f"Failed to update {obj_name}/{record_id}: {resp.status_code} - {resp.text}")
        return False

    def delete_record(self, obj_name: str, record_id: str) -> bool:
        """DELETE an sObject record. Returns True on success."""
        url = f"{self._instance_url}/services/data/v{self._api_version}/sobjects/{obj_name}/{record_id}"
        resp = requests.delete(url, headers=self._headers)
        if resp.status_code in (200, 204):
            return True
        self.logger.error(f"Failed to delete {obj_name}/{record_id}: {resp.status_code} - {resp.text}")
        return False

    def upload_blob(self, obj_name: str, record_id: str, field_name: str, blob_path: str) -> bool:
        """PATCH a base64-encoded blob field on a record."""
        url = f"{self._instance_url}/services/data/v{self._api_version}/sobjects/{obj_name}/{record_id}"
        with open(blob_path, "rb") as f:
            encoded = base64.b64encode(f.read()).decode("utf-8")
        resp = requests.patch(url, headers=self._headers, json={field_name: encoded})
        if resp.status_code in (200, 204):
            self.logger.info(f"Uploaded blob to {obj_name}/{record_id}.{field_name}")
            return True
        self.logger.error(f"Blob upload failed for {obj_name}/{record_id}: {resp.status_code} - {resp.text}")
        return False

    def download_blob(self, blob_url: str, dest_path: str) -> bool:
        """Download a blob from a Salesforce URL to a local file."""
        headers = {"Authorization": f"Bearer {self._access_token}"}
        full_url = blob_url if blob_url.startswith("http") else f"{self._instance_url}{blob_url}"
        resp = requests.get(full_url, headers=headers)
        if resp.status_code == 200:
            os.makedirs(os.path.dirname(dest_path), exist_ok=True)
            with open(dest_path, "wb") as f:
                f.write(resp.content)
            self.logger.info(f"Downloaded blob to {dest_path}")
            return True
        self.logger.error(f"Blob download failed ({resp.status_code}): {resp.text}")
        return False

    def resolve_name_map(self, obj_name: str, names: Set[str]) -> Dict[str, str]:
        """Query an sObject by Name and return a Name->Id mapping."""
        if not names:
            return {}
        name_filter = ",".join(soql_quote(n) for n in names)
        records = self.soql_query(f"SELECT Id, Name FROM {obj_name} WHERE Name IN ({name_filter})")
        return {r["Name"]: r["Id"] for r in records}

    # -- CSV helpers ---------------------------------------------------

    @staticmethod
    def read_csv(path: str) -> List[dict]:
        """Read a CSV file and return a list of row dicts."""
        with open(path, newline="") as f:
            return list(csv.DictReader(f))

    @staticmethod
    def read_csv_optional(path: str) -> List[dict]:
        """Read a CSV file if it exists, else return empty list."""
        if not os.path.exists(path):
            return []
        with open(path, newline="") as f:
            return list(csv.DictReader(f))

    @staticmethod
    def write_csv(path: str, fieldnames: List[str], rows: List[dict]) -> None:
        """Write rows to a CSV file, creating parent dirs as needed."""
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, mode="w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    @staticmethod
    def write_csv_raw(path: str, fieldnames: List[str], rows: List[List]) -> None:
        """Write rows (as value lists) to a CSV file."""
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, mode="w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(fieldnames)
            for row in rows:
                writer.writerow(row)

    @staticmethod
    def get_field_value(record: dict, dotted_field: str):
        """Extract a possibly nested field value (e.g. 'Parent.Name')."""
        if "." in dotted_field:
            parent, child = dotted_field.split(".", 1)
            parent_obj = record.get(parent)
            if parent_obj and isinstance(parent_obj, dict):
                return parent_obj.get(child, "")
            return ""
        return record.get(dotted_field, "")


# ===================================================================
# ExportCML
# ===================================================================

class ExportCML(CMLBaseTask):
    """Export constraint model data from an org to a local directory.

    Exports:
      - ExpressionSetDefinitionVersion (with ConstraintModel blob URL)
      - ExpressionSetDefinitionContextDefinition
      - ExpressionSet
      - ExpressionSetConstraintObj (all associations)
      - Referenced Product2, ProductClassification, ProductRelatedComponent
      - ConstraintModel blob file
    """

    task_options = {
        **CMLBaseTask.task_options,
        "developer_name": {
            "description": "DeveloperName of the Expression Set Definition",
            "required": True,
        },
        "version": {
            "description": "Version number (default: 1)",
            "required": False,
        },
        "output_dir": {
            "description": "Directory to write CSV exports and blobs",
            "required": True,
        },
    }

    def _run_task(self):
        dev_name = self.options["developer_name"]
        version = str(self.options.get("version", "1")).strip()
        if not (version.isascii() and version.isdigit() and int(version) > 0):
            raise TaskOptionsError(f"version must be a whole number, got {version!r}")
        version = str(int(version))  # "01" -> "1": the SOQL and the X_V<n> DeveloperName must agree
        output_dir = self.options["output_dir"]
        api_name_versioned = f"{dev_name}_V{version}"

        os.makedirs(output_dir, exist_ok=True)
        self.logger.info(f"Exporting CML model '{dev_name}' v{version} to {output_dir}")

        # 1. ExpressionSetDefinitionVersion
        self._export_esdv(dev_name, version, api_name_versioned, output_dir)

        # 2. ExpressionSetDefinitionContextDefinition
        self._export_query(
            soql=f"""
                SELECT ContextDefinitionApiName, ContextDefinitionId,
                       ExpressionSetApiName, ExpressionSetDefinitionId
                FROM ExpressionSetDefinitionContextDefinition
                WHERE ExpressionSetDefinition.DeveloperName = {soql_quote(dev_name)}
            """,
            fields=["ContextDefinitionApiName", "ContextDefinitionId",
                     "ExpressionSetApiName", "ExpressionSetDefinitionId"],
            dest=os.path.join(output_dir, "ExpressionSetDefinitionContextDefinition.csv"),
        )

        # 3. ExpressionSet
        self._export_query(
            soql=f"""
                SELECT ApiName, Description, ExpressionSetDefinitionId, Id,
                       InterfaceSourceType, Name, ResourceInitializationType, UsageType
                FROM ExpressionSet
                WHERE ExpressionSetDefinition.DeveloperName = {soql_quote(dev_name)}
            """,
            fields=["ApiName", "Description", "ExpressionSetDefinitionId", "Id",
                     "InterfaceSourceType", "Name", "ResourceInitializationType", "UsageType"],
            dest=os.path.join(output_dir, "ExpressionSet.csv"),
        )

        # 4. ExpressionSetConstraintObj
        self._export_query(
            soql=f"""
                SELECT Name, ExpressionSetId, ExpressionSet.ApiName,
                       ReferenceObjectId, ConstraintModelTag, ConstraintModelTagType
                FROM ExpressionSetConstraintObj
                WHERE ExpressionSet.ApiName = {soql_quote(dev_name)}
            """,
            fields=["Name", "ExpressionSetId", "ExpressionSet.ApiName",
                     "ReferenceObjectId", "ConstraintModelTag", "ConstraintModelTagType"],
            dest=os.path.join(output_dir, "ExpressionSetConstraintObj.csv"),
        )

        # 5. Referenced objects (filtered by ID prefix from ESC)
        self._export_referenced_objects(output_dir)

        # 6. Download ConstraintModel blob
        self._download_blob(api_name_versioned, output_dir)

        self.logger.info(f"Export complete -> {output_dir}")

    # -- Export helpers ------------------------------------------------

    def _export_esdv(self, dev_name: str, version: str, api_name_versioned: str, output_dir: str):
        """Export ExpressionSetDefinitionVersion, trying ConstraintModel field first."""
        primary_fields = [
            "ConstraintModel", "DeveloperName",
            "ExpressionSetDefinition.DeveloperName", "ExpressionSetDefinitionId",
            "Id", "Language", "MasterLabel", "Status", "VersionNumber",
        ]
        primary_soql = f"""
            SELECT {', '.join(primary_fields)}
            FROM ExpressionSetDefinitionVersion
            WHERE ExpressionSetDefinition.DeveloperName = {soql_quote(dev_name)}
              AND VersionNumber = {version}
        """
        dest = os.path.join(output_dir, "ExpressionSetDefinitionVersion.csv")
        if self._export_query(soql=primary_soql, fields=primary_fields, dest=dest):
            return

        # Fallback without ConstraintModel (non-Industries orgs)
        fallback_fields = [f for f in primary_fields if f != "ConstraintModel"]
        fallback_soql = f"""
            SELECT {', '.join(fallback_fields)}
            FROM ExpressionSetDefinitionVersion
            WHERE ExpressionSetDefinition.DeveloperName = {soql_quote(dev_name)}
              AND VersionNumber = {version}
        """
        self._export_query(soql=fallback_soql, fields=fallback_fields, dest=dest)

    def _export_query(self, soql: str, fields: List[str], dest: str) -> bool:
        """Run a SOQL query and write results as CSV. Returns True on success."""
        self.logger.info(f"Exporting {os.path.basename(dest)}...")
        records = self.soql_query(soql)
        if records is None:
            return False
        self.logger.info(f"  {len(records)} records fetched")
        rows = [[self.get_field_value(rec, f) for f in fields] for rec in records]
        self.write_csv_raw(dest, fields, rows)
        return len(records) > 0

    def _export_referenced_objects(self, output_dir: str):
        """Export Product2, ProductClassification, and ProductRelatedComponent
        records that are referenced by ExpressionSetConstraintObj."""
        esc_path = os.path.join(output_dir, "ExpressionSetConstraintObj.csv")
        if not os.path.exists(esc_path):
            self.logger.warning("Skipping reference exports; ESC CSV missing")
            return

        product_ids = self._get_ref_ids_by_prefix(esc_path, "01t")
        classification_ids = self._get_ref_ids_by_prefix(esc_path, "11B")
        component_ids = self._get_ref_ids_by_prefix(esc_path, "0dS")

        # Product2
        self._export_query(
            soql=self._build_id_query("Product2", ["Id", "Name"], product_ids),
            fields=["Id", "Name"],
            dest=os.path.join(output_dir, "Product2.csv"),
        )

        # ProductClassification
        self._export_query(
            soql=self._build_id_query("ProductClassification", ["Id", "Name"], classification_ids),
            fields=["Id", "Name"],
            dest=os.path.join(output_dir, "ProductClassification.csv"),
        )

        # ProductRelatedComponent (with traversal fields for portable resolution)
        prc_fields = [
            "Id", "Name", "ParentProductId", "ParentProduct.Name",
            "ChildProductId", "ChildProduct.Name",
            "ChildProductClassificationId", "ChildProductClassification.Name",
            "ProductRelationshipTypeId", "ProductRelationshipType.Name", "Sequence",
        ]
        if component_ids:
            id_filter = ",".join(soql_quote(str(i)) for i in component_ids)
            prc_soql = f"SELECT {', '.join(prc_fields)} FROM ProductRelatedComponent WHERE Id IN ({id_filter})"
        else:
            prc_soql = f"SELECT Id, Name FROM ProductRelatedComponent WHERE Id = '000000000000000AAA'"
            prc_fields = ["Id", "Name"]
        self._export_query(soql=prc_soql, fields=prc_fields, dest=os.path.join(output_dir, "ProductRelatedComponent.csv"))

    def _download_blob(self, api_name_versioned: str, output_dir: str):
        """Download the ConstraintModel blob from the ESDV CSV."""
        esdv_path = os.path.join(output_dir, "ExpressionSetDefinitionVersion.csv")
        if not os.path.exists(esdv_path):
            self.logger.warning("Skipping blob download; ESDV CSV missing")
            return

        rows = self.read_csv(esdv_path)
        for row in rows:
            if row.get("DeveloperName") != api_name_versioned:
                continue
            blob_url = row.get("ConstraintModel", "")
            if not blob_url or not blob_url.startswith("/services"):
                self.logger.warning(f"No valid blob URL for {api_name_versioned}")
                continue
            dev_name = api_name_versioned.rsplit("_V", 1)[0]
            version = api_name_versioned.rsplit("_V", 1)[1] if "_V" in api_name_versioned else "1"
            dest = os.path.join(output_dir, "blobs", f"ESDV_{dev_name}_V{version}.ffxblob")
            self.download_blob(blob_url, dest)
            return

        # ConstraintModel column may not have been available
        if rows and "ConstraintModel" not in (rows[0] if rows else {}):
            self.logger.info("ConstraintModel field not available in ESDV export; skipping blob")

    @staticmethod
    def _get_ref_ids_by_prefix(csv_path: str, prefix: str) -> List[str]:
        """Filter ReferenceObjectId values from ESC CSV by ID prefix."""
        ids = set()
        try:
            with open(csv_path, newline="") as f:
                for row in csv.DictReader(f):
                    ref_id = row.get("ReferenceObjectId", "")
                    if ref_id.startswith(prefix):
                        ids.add(ref_id)
        except Exception:
            pass
        return list(ids)

    @staticmethod
    def _build_id_query(obj_name: str, fields: List[str], ids: List[str]) -> str:
        """Build a SELECT ... WHERE Id IN (...) query, with a no-match fallback."""
        field_str = ", ".join(fields)
        if not ids:
            return f"SELECT {field_str} FROM {obj_name} WHERE Id = '000000000000000AAA'"
        id_filter = ",".join(soql_quote(str(i)) for i in ids)
        return f"SELECT {field_str} FROM {obj_name} WHERE Id IN ({id_filter})"


# ===================================================================
# ImportCML
# ===================================================================

class ImportCML(CMLBaseTask):
    """Import constraint model data from a local directory into an org.

    Steps:
      1. Upsert ExpressionSet (by ApiName)
      2. Resolve ExpressionSetDefinitionVersion by DeveloperName
      3. Upsert ExpressionSetDefinitionContextDefinition
      4. Build polymorphic lookup maps for ReferenceObjectId resolution
      5. Create ExpressionSetConstraintObj records
      6. Delete old ESC records (only if all new ones succeeded)
      7. Upload ConstraintModel blob via PATCH

    A run that cannot finish raises CumulusCIFailure: before step 1 when the model file or the
    context definition is missing, else at the first step the org refuses. A dry run only logs.
    """

    task_options = {
        **CMLBaseTask.task_options,
        "data_dir": {
            "description": "Directory containing CML CSV exports and blobs/",
            "required": True,
        },
        "dataset_dirs": {
            "description": "Additional directories for cross-referencing, a list or comma-separated (e.g. qb-pcm plan dir)",
            "required": False,
        },
        "dry_run": {
            "description": "Log operations without executing (default: false, also when blank; a list or an unparseable value is refused)",
            "required": False,
        },
    }

    def _run_task(self):
        data_dir = self.options["data_dir"]
        # Read before any request. None, blank or whitespace is unset (no extra dirs; not a dry run,
        # while a padded " true " is one); a list item that is not a string, a list for dry_run or an
        # unparseable dry_run is a TaskOptionsError naming the option.
        dataset_dirs = requested_names(self.options.get("dataset_dirs"), "dataset_dirs", TaskOptionsError)
        dry_run = option_flag(self.options.get("dry_run"), "dry_run", TaskOptionsError)
        # An empty answer to a refused query would read as "no such record" and, for the old ESC
        # rows, leave them in place beside the new ones.
        self._stop_on_failed_query = not dry_run
        blob_dir = os.path.join(data_dir, "blobs")

        self.logger.info(f"Importing CML data from {data_dir} (dry_run={dry_run})")

        # Load input CSVs
        esdv = self.read_csv(os.path.join(data_dir, "ExpressionSetDefinitionVersion.csv"))[0]
        esdcd = self.read_csv(os.path.join(data_dir, "ExpressionSetDefinitionContextDefinition.csv"))[0]
        ess = self.read_csv(os.path.join(data_dir, "ExpressionSet.csv"))[0]

        # Load ESC records (try dataset_dirs first, then data_dir)
        esc_list = []
        for dd in dataset_dirs:
            esc_path = os.path.join(dd, "ExpressionSetConstraintObj.csv")
            if os.path.exists(esc_path):
                esc_list = self.read_csv_optional(esc_path)
                self.logger.info(f"Loaded {len(esc_list)} ESC records from {esc_path}")
                break
        if not esc_list:
            esc_list = self.read_csv(os.path.join(data_dir, "ExpressionSetConstraintObj.csv"))
            self.logger.info(f"Loaded {len(esc_list)} ESC records from {data_dir}")

        # Before any write: what the later steps need from the dataset and the org.
        devname = esdv["DeveloperName"]
        blob_file = os.path.join(blob_dir, expected_blob_filename(esdv))
        if not os.path.exists(blob_file):
            self._cannot_import(devname, f"model file not found: {blob_file}", dry_run)
        cd_id = self._resolve_context_definition(devname, esdcd, dry_run)

        # Step 1: Upsert ExpressionSet.
        # NOTE: creating an ExpressionSet with UsageType=Constraint causes the platform
        # to auto-provision the backing ExpressionSetDefinition + a V1
        # ExpressionSetDefinitionVersion + ExpressionSetVersion (all inactive). This is
        # why Step 2 can *resolve* the ESDV by DeveloperName even on a fresh org where no
        # ExpressionSetDefinition metadata is deployed -- the version was just provisioned
        # here. (Every shipped constraint model relies on this; none ship ESD metadata.)
        ess.pop("Id", None)
        ess_id = self._upsert_expression_set(ess, dry_run)
        if not ess_id:
            self._cannot_import(
                devname, "its ExpressionSet could not be created or updated (see the error above)", dry_run
            )
            return

        # Step 2: Resolve ESDV (auto-provisioned by the ExpressionSet upsert in Step 1).
        esdv_records = self.soql_query(
            f"SELECT Id FROM ExpressionSetDefinitionVersion WHERE DeveloperName = {soql_quote(devname)}"
        )
        if not esdv_records:
            if dry_run:
                self.logger.error(
                    f"Could not find ExpressionSetDefinitionVersion for {devname}. On an org without the model "
                    f"this is expected: a real run creates it in step 1. No association row was checked."
                )
                return
            self._cannot_import(devname, "the org has no ExpressionSetDefinitionVersion of that name", dry_run)
        esdv_id = esdv_records[0]["Id"]
        self.logger.info(f"Resolved ESDV '{devname}' -> {esdv_id}")

        # Step 3: Upsert ESDCD
        self._upsert_esdcd(devname, cd_id, ess, dry_run)

        # Step 4: Build polymorphic maps
        legacy_to_uk, product_names, classification_names, prc_parent_names = (
            self._build_legacy_maps(data_dir, dataset_dirs)
        )
        uk_to_target_prod = self.resolve_name_map("Product2", product_names)
        uk_to_target_class = self.resolve_name_map("ProductClassification", classification_names)
        uk_to_target_prc = self._resolve_prc_composite_map(prc_parent_names)
        prc_name_to_id = self.resolve_name_map("ProductRelatedComponent", prc_parent_names)

        self.logger.info(
            f"Resolution maps: Product2={len(uk_to_target_prod)}, "
            f"Classification={len(uk_to_target_class)}, "
            f"PRC_composite={len(uk_to_target_prc)}, PRC_name={len(prc_name_to_id)}"
        )

        # Step 5: Create ESC records
        existing_esc = self.soql_query(
            f"SELECT Id FROM ExpressionSetConstraintObj WHERE ExpressionSetId = {soql_quote(ess_id)}"
        )
        existing_esc_ids = [r["Id"] for r in existing_esc]
        self.logger.info(f"Found {len(existing_esc_ids)} existing ESC records to replace")

        import_failed = False
        unresolved_tags = []
        new_count = 0

        for row in esc_list:
            # Capture reference info before cleaning
            ref_id = row.get("ReferenceObjectId", "").strip()
            ref_name = row.get("ReferenceObject.Name", "").strip()
            ref_type = row.get("ReferenceObject.Type", "").strip()
            tag_type = row.get("ConstraintModelTagType", "").strip()
            tag = row.get("ConstraintModelTag", "")

            # Clean row for insert
            clean = {}
            for k, v in row.items():
                if k in ("Id", "Name") or k.startswith("$$") or "." in k:
                    continue
                clean[k] = v
            clean["ExpressionSetId"] = ess_id

            # Resolve polymorphic ReferenceObjectId
            resolved_id = self._resolve_reference_id(
                ref_id, ref_name, ref_type, tag_type,
                legacy_to_uk, uk_to_target_prod, uk_to_target_class,
                uk_to_target_prc, prc_name_to_id,
            )

            if resolved_id:
                clean["ReferenceObjectId"] = resolved_id
                if dry_run:
                    self.logger.info(f"[DRY RUN] Would create ESC: tag={tag}, ref={resolved_id}")
                    new_count += 1
                else:
                    if self.create_record("ExpressionSetConstraintObj", clean):
                        new_count += 1
                    else:
                        import_failed = True
            else:
                uk = legacy_to_uk.get(ref_id, "N/A")
                self.logger.warning(f"Could not resolve ReferenceObjectId: {ref_id} (UK: {uk}, name: {ref_name})")
                unresolved_tags.append(f"{tag} ({tag_type})")
                import_failed = True

        self.logger.info(f"{new_count} ESC records {'would be ' if dry_run else ''}created")

        self._finalize_esc_import(
            import_failed=import_failed,
            unresolved_tags=unresolved_tags,
            esc_total=len(esc_list),
            created_count=new_count,
            existing_esc_ids=existing_esc_ids,
            dry_run=dry_run,
            esdv=esdv,
            devname=devname,
            blob_dir=blob_dir,
            esdv_id=esdv_id,
        )

    def _finalize_esc_import(
        self,
        *,
        import_failed: bool,
        unresolved_tags: List[str],
        esc_total: int,
        created_count: int,
        existing_esc_ids: List[str],
        dry_run: bool,
        esdv: dict,
        devname: str,
        blob_dir: str,
        esdv_id: str,
    ) -> None:
        """Steps 6-7: delete the old ESC rows, then upload the blob -- or fail.

        Split out of ``_run_task`` so the safety behaviour is directly testable:
        that a failed import raises, deletes nothing, and above all does NOT
        upload the blob. Testing only the message formatter would still pass if
        this ordering regressed, which is the whole defect this guards.
        """
        # Diagnose the failure, but do NOT raise yet -- both failure modes must reach
        # step 6 so the operator is always told the org was left holding a mix. The
        # raise happens after, before the blob upload.
        failure_detail, overflow_tags = describe_esc_import_failure(
            import_failed, unresolved_tags, esc_total, created_count
        )
        if overflow_tags:
            self.logger.error("Full unresolved tag list: %s", ", ".join(overflow_tags))

        # Step 6: Delete old ESC records
        if not import_failed and not dry_run:
            self.logger.info(f"Deleting {len(existing_esc_ids)} old ESC records...")
            kept = [eid for eid in existing_esc_ids if not self.delete_record("ExpressionSetConstraintObj", eid)]
            if kept:
                raise CumulusCIFailure(
                    f"Constraint model {devname}: {len(kept)} of {len(existing_esc_ids)} old ESC record(s) could "
                    f"not be deleted (see the errors above), so the org holds them alongside the new ones. The "
                    f"ConstraintModel blob was NOT uploaded. Fix the cause and re-run: a clean pass clears it "
                    f"by itself."
                )
            self.logger.info("Old ESC records deleted")
        elif import_failed and not dry_run:
            self.logger.warning(
                "Import had errors -- skipping deletion of old ESC records. "
                "Target org may contain a mix of old and new constraints."
            )

        # Fail before uploading the blob. Uploading it on a partial ESC set leaves the
        # model referencing tags whose rows never landed, and the caller cannot tell.
        # Recovery is a plain re-run: the existing-ESC snapshot is retaken at the top of
        # every run (step 5), so a pass that resolves and creates everything deletes the
        # old generation AND the partial rows from this one.
        if import_failed:
            if dry_run:
                # A dry run wrote nothing, so do not claim the org was left changed.
                self.logger.error(
                    f"{failure_detail} This is a dry run, so nothing was written -- "
                    f"the same failure against a real org would leave the previous ESC "
                    f"rows in place alongside any that were created before the failure."
                )
                return
            raise CumulusCIFailure(
                f"{failure_detail} The ConstraintModel blob was NOT uploaded, and the old "
                f"ESC records were NOT deleted, so the org still holds the previous "
                f"generation alongside whatever was created before the failure. Fix the "
                f"cause and re-run: a clean pass clears it by itself."
            )

        # Step 7: Upload blob
        blob_file = os.path.join(blob_dir, expected_blob_filename(esdv))
        if dry_run:
            if os.path.exists(blob_file):
                self.logger.info(f"[DRY RUN] Would upload blob {blob_file} to ESDV {esdv_id}")
        elif not self.upload_blob("ExpressionSetDefinitionVersion", esdv_id, "ConstraintModel", blob_file):
            raise CumulusCIFailure(
                f"Constraint model {devname}: the ConstraintModel blob was not accepted (see the error above). "
                f"The ESC records are the new ones, but the stored model text is still the previous one, or "
                f"empty on a first import. Fix the cause and re-run."
            )

        self.logger.info("Dry run finished: nothing was written" if dry_run else "Import complete")

    # -- Import helpers ------------------------------------------------

    def _cannot_import(self, devname: str, reason: str, dry_run: bool) -> None:
        """Log why the model cannot be imported; outside a dry run, fail the task."""
        message = f"Constraint model {devname} cannot be imported: {reason}"
        self.logger.error(message)
        if not dry_run:
            raise CumulusCIFailure(message)

    def _resolve_context_definition(self, devname: str, esdcd: dict, dry_run: bool) -> Optional[str]:
        """Id of the ContextDefinition the dataset names (None only in a dry run)."""
        cd_apiname = (esdcd.get("ContextDefinitionApiName") or "").strip()
        if not cd_apiname:
            self._cannot_import(
                devname,
                "ExpressionSetDefinitionContextDefinition.csv has no ContextDefinitionApiName. "
                "Ensure your CML uses a custom Context Definition.",
                dry_run,
            )
            return None
        records = self.soql_query(f"SELECT Id FROM ContextDefinition WHERE DeveloperName = {soql_quote(cd_apiname)}")
        if not records:
            self._cannot_import(devname, f"no ContextDefinition '{cd_apiname}' was found in the org", dry_run)
            return None
        return records[0]["Id"]

    def _upsert_expression_set(self, record: dict, dry_run: bool) -> Optional[str]:
        """Upsert an ExpressionSet by ApiName. Returns the record Id."""
        api_name = record.get("ApiName")
        if not api_name:
            self.logger.error("ExpressionSet record missing ApiName")
            return None

        existing = self.soql_query(f"SELECT Id FROM ExpressionSet WHERE ApiName = {soql_quote(api_name)}")
        record.pop("ExpressionSetDefinitionId", None)

        if existing:
            record_id = existing[0]["Id"]
            if dry_run:
                self.logger.info(f"[DRY RUN] Would update ExpressionSet '{api_name}' ({record_id})")
                return record_id
            patch_data = {k: v for k, v in record.items() if k != "ApiName"}
            if self.update_record("ExpressionSet", record_id, patch_data):
                self.logger.info(f"Updated ExpressionSet '{api_name}' -> {record_id}")
                return record_id
            return None
        else:
            if dry_run:
                self.logger.info(f"[DRY RUN] Would create ExpressionSet '{api_name}'")
                return "DRY_RUN_ID"
            return self.create_record("ExpressionSet", record)

    def _upsert_esdcd(self, devname: str, cd_id: Optional[str], ess: dict, dry_run: bool):
        """Upsert ExpressionSetDefinitionContextDefinition, linking the set to context definition cd_id."""
        if not cd_id:
            return  # A dry run that already logged the missing context definition.
        api_name = ess.get("ApiName", "")

        # Resolve ExpressionSetDefinition by DeveloperName
        esd_records = self.soql_query(f"SELECT Id FROM ExpressionSetDefinition WHERE DeveloperName = {soql_quote(api_name)}")
        if not esd_records:
            self._cannot_import(devname, f"the org has no ExpressionSetDefinition '{api_name}'", dry_run)
            return
        esd_id = esd_records[0]["Id"]

        # Check if ESDCD already exists
        existing = self.soql_query(
            f"SELECT Id FROM ExpressionSetDefinitionContextDefinition WHERE ExpressionSetDefinitionId = {soql_quote(esd_id)}"
        )

        if existing:
            record_id = existing[0]["Id"]
            if dry_run:
                self.logger.info(f"[DRY RUN] Would update ESDCD {record_id} with ContextDefinitionId={cd_id}")
                return
            linked = self.update_record(
                "ExpressionSetDefinitionContextDefinition", record_id, {"ContextDefinitionId": cd_id}
            )
            if linked:
                self.logger.info(f"Updated ESDCD -> {record_id}")
        else:
            payload = {"ContextDefinitionId": cd_id, "ExpressionSetDefinitionId": esd_id}
            if dry_run:
                self.logger.info(f"[DRY RUN] Would create ESDCD for ESD={esd_id}, CD={cd_id}")
                return
            linked = self.create_record("ExpressionSetDefinitionContextDefinition", payload)
        if not linked:
            self._cannot_import(devname, "its context definition link was refused (see the error above)", dry_run)

    # ``describe_esc_import_failure`` lives at module scope -- see below.

    def _build_legacy_maps(self, data_dir: str, dataset_dirs: List[str]):
        """Build legacy ID -> portable unique key maps from CSV data.

        The legacy-to-UK map MUST come from the constraints export (data_dir)
        because it contains source org IDs. The dataset_dirs provide
        additional name candidates for resolution in the target org.
        """
        legacy_to_uk = {}
        product_names = set()
        classification_names = set()
        prc_parent_names = set()

        # Product2 -- legacy IDs from data_dir, names from both
        for row in self.read_csv_optional(os.path.join(data_dir, "Product2.csv")):
            legacy_id = row.get("Id", "")
            name = row.get("Name", "")
            if name:
                product_names.add(name)
            if legacy_id:
                legacy_to_uk[legacy_id] = name
        for dd in dataset_dirs:
            for row in self.read_csv_optional(os.path.join(dd, "Product2.csv")):
                name = row.get("Name", "")
                if name:
                    product_names.add(name)

        # ProductClassification -- legacy IDs from data_dir, names from both
        for row in self.read_csv_optional(os.path.join(data_dir, "ProductClassification.csv")):
            legacy_id = row.get("Id", "")
            name = row.get("Name", "")
            if name:
                classification_names.add(name)
            if legacy_id:
                legacy_to_uk[legacy_id] = name
        for dd in dataset_dirs:
            for row in self.read_csv_optional(os.path.join(dd, "ProductClassification.csv")):
                name = row.get("Name", "")
                if name:
                    classification_names.add(name)

        # ProductRelatedComponent (composite unique key) -- legacy from data_dir
        for row in self.read_csv_optional(os.path.join(data_dir, "ProductRelatedComponent.csv")):
            legacy_id = row.get("Id", "")
            name = row.get("Name", "")
            if legacy_id and row.get("ParentProduct.Name"):
                uk = (
                    row["ParentProduct.Name"] + "|"
                    + (row.get("ChildProduct.Name") or "") + "|"
                    + (row.get("ChildProductClassification.Name") or "") + "|"
                    + (row.get("ProductRelationshipType.Name") or "") + "|"
                    + (row.get("Sequence") or "")
                )
                prc_parent_names.add(row["ParentProduct.Name"])
                legacy_to_uk[legacy_id] = uk
            if name:
                prc_parent_names.add(name)
        for dd in dataset_dirs:
            for row in self.read_csv_optional(os.path.join(dd, "ProductRelatedComponent.csv")):
                name = row.get("Name", "")
                if name:
                    prc_parent_names.add(name)
                pp = row.get("ParentProduct.Name", "")
                if pp:
                    prc_parent_names.add(pp)

        return legacy_to_uk, product_names, classification_names, prc_parent_names

    def _resolve_prc_composite_map(self, prc_parent_names: Set[str]) -> Dict[str, str]:
        """Query target org for ProductRelatedComponent records and build composite UK -> Id map."""
        if not prc_parent_names:
            return {}
        name_filter = ",".join(soql_quote(n) for n in prc_parent_names)
        records = self.soql_query(f"""
            SELECT Id, Name, ParentProduct.Name, ChildProduct.Name,
                   ChildProductClassification.Name, ProductRelationshipType.Name, Sequence
            FROM ProductRelatedComponent
            WHERE ParentProduct.Name IN ({name_filter}) OR Name IN ({name_filter})
        """)
        result = {}
        for r in records:
            pp = r.get("ParentProduct")
            if not pp:
                continue
            uk = (
                pp["Name"] + "|"
                + (r["ChildProduct"]["Name"] if r.get("ChildProduct") else "") + "|"
                + (r["ChildProductClassification"]["Name"] if r.get("ChildProductClassification") else "") + "|"
                + (r["ProductRelationshipType"]["Name"] if r.get("ProductRelationshipType") else "") + "|"
                + (str(r["Sequence"]) if r.get("Sequence") is not None else "")
            )
            result[uk] = r["Id"]
        return result

    @staticmethod
    def _resolve_reference_id(
        ref_id: str, ref_name: str, ref_type: str, tag_type: str,
        legacy_to_uk: dict,
        uk_to_prod: dict, uk_to_class: dict, uk_to_prc: dict,
        prc_name_to_id: dict,
    ) -> Optional[str]:
        """Resolve a polymorphic ReferenceObjectId to a target org Id."""
        if ref_id:
            uk = legacy_to_uk.get(ref_id)
            if ref_id.startswith("01t"):
                return uk_to_prod.get(uk)
            elif ref_id.startswith("11B"):
                return uk_to_class.get(uk)
            elif ref_id.startswith("0dS"):
                return uk_to_prc.get(uk)
        if ref_name:
            if ref_type == "ProductRelatedComponent" or tag_type.lower() == "port":
                return prc_name_to_id.get(ref_name)
            elif ref_type == "ProductClassification":
                return uk_to_class.get(ref_name)
            elif ref_type == "Product2":
                return uk_to_prod.get(ref_name)
            else:
                return uk_to_class.get(ref_name) or uk_to_prod.get(ref_name)
        return None


# ===================================================================
# ValidateCML
# ===================================================================

class ValidateCML(BaseTask):
    """Validate CML constraint model files and ESC association coverage.

    This task does NOT require Salesforce org access -- it validates
    dataset blobs against their ExpressionSetConstraintObj CSV data, or
    explicitly selected local .cml files with optional association checks.

    Extends BaseTask (not CMLBaseTask) since no org connection is needed.
    """

    task_options = {
        "cml_dir": {
            "description": "Explicit directory containing standalone .cml files",
            "required": False,
        },
        "data_dir": {
            "description": "Constraints data plan directory for association checking",
            "required": False,
        },
        "data_dirs": {
            "description": (
                "Constraints data directories, a list or comma-separated. Each directory's own "
                "blobs/*.ffxblob (the model import_cml uploads) is validated against that "
                "directory's ESC associations. Replaces cml_dir/data_dir when set."
            ),
            "required": False,
        },
        "expression_set_name": {
            "description": "Override Expression Set name for association checks",
            "required": False,
        },
    }

    def _collect_targets(self) -> List[Tuple[str, str, List[str]]]:
        """Return ``(path, label, dataset_dirs)`` for every model file to validate.

        With ``data_dirs``, each directory's blob is checked against that
        directory alone, so every model is validated against its own ESC rows.
        The blob must be exactly the one ImportCML uploads (named from
        ``ExpressionSetDefinitionVersion.csv``), and no other may sit beside it:
        a stale or misnamed blob would otherwise pass here while the import
        uploads nothing. Otherwise an explicit ``cml_dir`` is required and its
        files are checked against the single optional ``data_dir``.
        """
        # A task option, so requested_names (a list is read, not stringified; a non-string item is
        # refused by name); _split_list_values stays for CML source text.
        data_dirs = requested_names(self.options.get("data_dirs"), "data_dirs", TaskOptionsError)
        if data_dirs:
            targets = []
            problems = []
            for dd in data_dirs:
                # Every CSV import_cml reads unconditionally must be present with a
                # row, so the flow fails here, before any import of the same data
                # set, rather than part-way through steps 7-8 (qb) or 12-13 (mfg).
                rows_by_file = {}
                for name in REQUIRED_MODEL_CSVS:
                    path = os.path.join(dd, name)
                    if not os.path.exists(path):
                        problems.append(f"{path} is missing")
                        continue
                    with open(path, newline="") as handle:
                        rows_by_file[name] = list(csv.DictReader(handle))
                    if not rows_by_file[name]:
                        problems.append(f"{path} has no rows")
                esdv_rows = rows_by_file.get("ExpressionSetDefinitionVersion.csv")
                if not esdv_rows:
                    continue
                expected = expected_blob_filename(esdv_rows[0])
                blob_dir = os.path.join(dd, "blobs")
                present = sorted(
                    name for name in (os.listdir(blob_dir) if os.path.isdir(blob_dir) else [])
                    if name.endswith(".ffxblob")
                )
                if expected not in present:
                    problems.append(
                        f"{os.path.join(blob_dir, expected)} not found: import_cml would "
                        f"stop before its first write (present: {', '.join(present) or 'none'})"
                    )
                    continue
                unexpected = [name for name in present if name != expected]
                if unexpected:
                    problems.append(
                        f"Unexpected blob(s) in {blob_dir}: {', '.join(unexpected)}; "
                        f"import_cml uploads only {expected}"
                    )
                    continue
                targets.append((os.path.join(blob_dir, expected),
                                os.path.join(dd, "blobs", expected), [dd]))
            if problems:
                raise TaskOptionsError("Incomplete model data: " + "; ".join(problems))
            return targets

        cml_dir = self.options.get("cml_dir")
        if not cml_dir:
            raise TaskOptionsError(
                "Specify data_dirs to validate shipped model blobs, or cml_dir "
                "to validate standalone .cml files."
            )
        data_dir = self.options.get("data_dir")
        dataset_dirs = [data_dir] if data_dir else []
        return [
            (os.path.join(cml_dir, name), name, dataset_dirs)
            for name in sorted(os.listdir(cml_dir))
            if name.endswith(".cml")
        ]

    def _run_task(self):
        expression_set_override = (self.options.get("expression_set_name") or "").strip()
        targets = self._collect_targets()

        if not targets:
            self.logger.warning("No CML model files found to validate")
            return

        self.logger.info(f"Validating {len(targets)} CML model file(s)")

        all_issues = {}
        association_issues = {}
        has_errors = False

        for path, rel_path, dataset_dirs in targets:
            # Associations come from this target's own data directories only.
            associations = {}
            for dd in dataset_dirs:
                associations.update(self._read_dataset_associations(dd))
            issues, types, relations, leaf_types = self._validate_file(path)

            if issues:
                all_issues[rel_path] = issues
                if any(sev == "error" for sev, _, _ in issues):
                    has_errors = True

            if dataset_dirs:
                model_name = expression_set_override or self._infer_expression_set_name(path, dataset_dirs)
                assoc = associations.get(model_name, {"type": set(), "port": set()})
                assoc_issues_list = []

                relation_names = {rel_name for _, rel_name, _ in relations}
                for rel_name in sorted(relation_names):
                    if rel_name not in assoc["port"]:
                        assoc_issues_list.append(("warning", None, f"Missing port association for relation '{rel_name}' in '{model_name}'"))

                for type_name in sorted(leaf_types):
                    if type_name not in assoc["type"]:
                        assoc_issues_list.append(("warning", None, f"Missing type association for leaf type '{type_name}' in '{model_name}'"))

                for tag in sorted(assoc["type"]):
                    if tag not in types:
                        assoc_issues_list.append(("warning", None, f"Type association '{tag}' not found in CML types for '{model_name}'"))

                for tag in sorted(assoc["port"]):
                    if tag not in relation_names:
                        assoc_issues_list.append(("warning", None, f"Port association '{tag}' not found in CML relations for '{model_name}'"))

                if assoc_issues_list:
                    association_issues[rel_path] = assoc_issues_list

        # Report results
        if not all_issues and not association_issues:
            self.logger.info("No structural issues found in CML files")
            return

        for rel_path, issues in all_issues.items():
            self.logger.warning(f"\n{rel_path}:")
            for severity, line_no, message in issues:
                loc = f"L{line_no}: " if line_no else ""
                self.logger.warning(f"  [{severity}] {loc}{message}")

        for rel_path, issues in association_issues.items():
            self.logger.warning(f"\n{rel_path} (associations):")
            for severity, line_no, message in issues:
                loc = f"L{line_no}: " if line_no else ""
                self.logger.warning(f"  [{severity}] {loc}{message}")

        if has_errors:
            # Steps 6 and 11 of prepare_constraints guard the imports that follow, so a
            # structural error must stop the flow rather than only be logged.
            raise CumulusCIFailure("CML validation found errors (see the [error] lines above)")

    # -- CML Parsing ---------------------------------------------------

    def _validate_file(self, path: str) -> Tuple[list, dict, list, set]:
        """Validate a single CML file. Returns (issues, types, relations, leaf_types)."""
        issues = []
        types = {}
        abstract_types = set()
        child_types = set()
        defines = {}
        relations = []
        # (line_no, owning type, relation, target type, min, upper bound or None, sourceContextNode)
        relation_details = []
        current_type = None
        type_order_refs = []
        pending_annotations = []
        supported = SUPPORTED_ANNOTATIONS
        supported_any = set()
        for vals in supported.values():
            supported_any |= vals

        with open(path, "r", encoding="utf-8") as handle:
            raw_lines = handle.readlines()
        lines = self._strip_comments(raw_lines)

        brace_balance = 0
        paren_balance = 0
        first_type_line = None

        for line_no, line in enumerate(lines, start=1):
            # Count delimiters outside string literals only: a value such as
            # "}" is data, and a structural error now fails the task.
            syntax = STRING_LITERAL_RE.sub('""', line)
            brace_balance += syntax.count("{") - syntax.count("}")
            paren_balance += syntax.count("(") - syntax.count(")")
            if brace_balance < 0:
                issues.append(("error", line_no, "Unbalanced '}' brace."))
                brace_balance = 0
            if paren_balance < 0:
                issues.append(("error", line_no, "Unbalanced ')' parenthesis."))
                paren_balance = 0
            # Types are top level: the scope ends when the braces balance. A relation on the
            # line that closes its type still belongs to that type, so keep the owner for this line.
            owner_type = current_type
            if brace_balance == 0:
                current_type = None

            define_parsed = self._parse_define(line)
            if define_parsed:
                if first_type_line is not None:
                    issues.append(("warning", line_no, "Header declarations should appear before the first type."))
                defines[define_parsed[0]] = define_parsed[1]
                continue

            if HEADER_DECL_RE.match(line):
                if first_type_line is not None:
                    issues.append(("warning", line_no, "Header declarations should appear before the first type."))

            type_match = TYPE_RE.match(line)
            if type_match:
                type_name = type_match.group(1)
                base_name = type_match.group(2)
                body_token = type_match.group(3)
                if first_type_line is None:
                    first_type_line = line_no
                annotation_text = " ".join(pending_annotations + [line])
                pending_annotations = []
                keys = extract_annotation_keys(annotation_text)
                values = extract_annotation_kv(annotation_text)
                for key in sorted(keys):
                    if key not in supported["type"]:
                        issues.append(("warning", line_no, f"Unsupported annotation '{key}' on type '{type_name}'."))
                _validate_annotation_values(keys, values, line_no, issues, f"type '{type_name}'")
                if type_name in types:
                    issues.append(("error", line_no, f"Duplicate type definition '{type_name}'."))
                types[type_name] = base_name
                if base_name:
                    child_types.add(base_name)
                if body_token == ";":
                    abstract_types.add(type_name)
                else:
                    current_type = type_name
                continue

            relation_match = RELATION_RE.match(line)
            if relation_match:
                rel_name, rel_type = relation_match.groups()
                annotation_text = " ".join(pending_annotations + [line])
                pending_annotations = []
                keys = extract_annotation_keys(annotation_text)
                values = extract_annotation_kv(annotation_text)
                for key in sorted(keys):
                    if key not in supported["port"]:
                        issues.append(("warning", line_no, f"Unsupported annotation '{key}' on relation '{rel_name}'."))
                _validate_annotation_values(keys, values, line_no, issues, f"relation '{rel_name}'")
                relations.append((line_no, rel_name, rel_type))
                card_match = CARDINALITY_RE.match(line, relation_match.end())
                low, upper = 0, None
                if card_match:
                    min_val = card_match.group(1)
                    max_val = card_match.group(2)
                    if max_val is not None and int(max_val) < int(min_val):
                        issues.append(("warning", line_no, f"Relation '{rel_name}' cardinality has max < min."))
                    # `[N]` fixes the count, so it is an upper bound as well as a lower one.
                    low, upper = int(min_val), int(max_val if max_val is not None else min_val)
                relation_details.append((line_no, owner_type, rel_name, rel_type, low, upper,
                                         values.get("sourceContextNode")))
                order_match = ORDER_RE.search(line)
                if order_match:
                    for item in order_match.group(1).split(","):
                        item = item.strip()
                        if item:
                            type_order_refs.append((line_no, item))
                continue

            if line.strip().startswith("@("):
                pending_annotations.append(line.strip())
                continue

            extern_match = EXTERN_RE.match(line)
            if extern_match:
                _, extern_name, extern_default = extern_match.groups()
                annotation_text = " ".join(pending_annotations + [line])
                pending_annotations = []
                if first_type_line is not None:
                    issues.append(("warning", line_no, "Header declarations should appear before the first type."))
                keys = extract_annotation_keys(annotation_text)
                values = extract_annotation_kv(annotation_text)
                for key in sorted(keys):
                    if key not in supported["extern"]:
                        issues.append(("warning", line_no, f"Unsupported annotation '{key}' on extern '{extern_name}'."))
                _validate_annotation_values(keys, values, line_no, issues, f"extern '{extern_name}'")
                if "contextPath" not in keys and not extern_default:
                    issues.append(("warning", line_no, f"Extern '{extern_name}' has no default and no contextPath; it may remain unbound."))
                continue

            constraint_match = CONSTRAINT_LINE_RE.match(line)
            if constraint_match:
                annotation_text = " ".join(pending_annotations + [line])
                pending_annotations = []
                keys = extract_annotation_keys(annotation_text)
                values = extract_annotation_kv(annotation_text)
                for key in sorted(keys):
                    if key not in supported["constraint"]:
                        issues.append(("warning", line_no, f"Unsupported annotation '{key}' on constraint/rule."))
                _validate_annotation_values(keys, values, line_no, issues, "constraint/rule")
                continue

            field_match = FIELD_RE.match(line)
            if field_match:
                field_type, field_name, raw_rhs = field_match.groups()
                annotation_text = " ".join(pending_annotations + [line])
                pending_annotations = []
                keys = extract_annotation_keys(annotation_text)
                values = extract_annotation_kv(annotation_text)
                for key in sorted(keys):
                    if key not in supported_any:
                        issues.append(("warning", line_no, f"Unsupported annotation '{key}' on attribute '{field_name}'."))
                if "contextPath" in keys:
                    issues.append(("warning", line_no, f"contextPath should only be used on extern variables (found on attribute '{field_name}')."))
                if "productGroup" in keys:
                    issues.append(("warning", line_no, "productGroup is deprecated; use minInstanceQty/maxInstanceQty type annotations instead."))
                _validate_annotation_values(keys, values, line_no, issues, f"attribute '{field_name}'")

                default_value = _parse_default_value(annotation_text)
                if default_value is not None:
                    rhs = raw_rhs.strip()
                    domain_values = None
                    range_match = RANGE_RE.search(rhs)
                    if rhs.startswith("[") and rhs.endswith("]"):
                        domain_values = _split_list_values(rhs[1:-1])
                    elif rhs in defines:
                        domain_values = defines[rhs]

                    if field_type.startswith("string"):
                        if domain_values is not None and default_value not in domain_values:
                            issues.append(("warning", line_no, f"Default '{default_value}' not in enum for '{field_name}'."))
                    elif field_type.startswith("int") or field_type.startswith("decimal"):
                        if range_match:
                            low, high = int(range_match.group(1)), int(range_match.group(2))
                            try:
                                numeric_default = int(float(default_value))
                                if numeric_default < low or numeric_default > high:
                                    issues.append(("warning", line_no, f"Default '{default_value}' outside range for '{field_name}'."))
                            except ValueError:
                                issues.append(("warning", line_no, f"Default '{default_value}' is not numeric for '{field_name}'."))
                continue

            if line.strip() and not line.strip().startswith("//"):
                if pending_annotations:
                    annotation_text = " ".join(pending_annotations)
                    keys = extract_annotation_keys(annotation_text)
                    for key in sorted(keys):
                        if key not in supported_any:
                            issues.append(("warning", line_no, f"Unsupported annotation '{key}'."))
                pending_annotations = []

        if brace_balance != 0:
            issues.append(("error", None, "Unbalanced '{'/'}' braces in file."))
        if paren_balance != 0:
            issues.append(("error", None, "Unbalanced '('/')' parentheses in file."))

        for line_no, rel_name, rel_type in relations:
            if rel_type not in types:
                issues.append(("error", line_no, f"Relation '{rel_name}' references missing type '{rel_type}'."))

        for line_no, order_type in type_order_refs:
            if order_type not in types:
                issues.append(("warning", line_no, f"Order list references missing type '{order_type}'."))

        for type_name, base_name in types.items():
            if base_name and base_name not in types:
                issues.append(("warning", None, f"Type '{type_name}' extends missing base '{base_name}'."))

        issues.extend(self._asset_relation_issues(types, relation_details))

        leaf_types = {t for t in types if t not in child_types and t not in abstract_types}
        return issues, types, relations, leaf_types

    @staticmethod
    def _asset_relation_issues(types: dict, relation_details: list) -> list:
        """Warn on the two `Asset`-sourced relation shapes measured to refuse owned accounts.

        An upper bound refuses an account that owns more than it allows. A target type that
        needs a child of its own (a relation of minimum 1 or more, on the type, a base or a
        subtype) blocks the account, because an owned asset is read without its children.
        Both are warnings: the text cannot know what the accounts own.
        """
        def ancestors(name):
            seen = []
            while types.get(name) and types[name] not in seen:
                name = types[name]
                seen.append(name)
            return seen

        issues = []
        for line_no, _owner, rel_name, rel_type, _low, upper, source in relation_details:
            if (source or "").strip().strip("'\"").strip() != "Asset":
                continue
            if upper is not None:
                issues.append(("warning", line_no, (
                    f"Relation '{rel_name}' reads owned assets with an upper bound of {upper}: "
                    f"an account that owns more is refused. Leave the bound off.")))
            family = {rel_type, *ancestors(rel_type)} | {t for t in types if rel_type in ancestors(t)}
            required = [f"'{owner}.{child_rel}' (at least {low})"
                        for _ln, owner, child_rel, _child_type, low, _up, _src in relation_details
                        if owner in family and low >= 1]
            if required:
                more = f" and {len(required) - 3} more" if len(required) > 3 else ""
                issues.append(("warning", line_no, (
                    f"Relation '{rel_name}' reads owned '{rel_type}' assets, but {', '.join(required[:3])}{more} "
                    f"must have children: an owned asset is read without its children, so this can block "
                    f"every configuration on the account. Relate to a type with no required children.")))
        return issues

    @staticmethod
    def _strip_comments(lines: List[str]) -> List[str]:
        """Remove // and /* */ comments from source lines, leaving string literals intact.

        Scans character by character so a comment marker inside a quoted string
        (``"/*"``, ``'//'``) is data, not the start of a comment: treating it as a
        comment would drop real code and, now that a structural error fails the
        task, reject a valid model. Strings honour backslash escapes and end at
        the line; block comments may span lines.
        """
        cleaned = []
        in_block = False
        for line in lines:
            out = []
            i, n = 0, len(line)
            quote = ""
            while i < n:
                ch = line[i]
                nxt = line[i + 1] if i + 1 < n else ""
                if in_block:
                    if ch == "*" and nxt == "/":
                        in_block = False
                        i += 2
                    else:
                        i += 1
                    continue
                if quote:
                    out.append(ch)
                    if ch == "\\" and nxt:
                        out.append(nxt)
                        i += 2
                        continue
                    if ch == quote:
                        quote = ""
                    i += 1
                    continue
                if ch in "\"'":
                    quote = ch
                    out.append(ch)
                    i += 1
                elif ch == "/" and nxt == "/":
                    break
                elif ch == "/" and nxt == "*":
                    in_block = True
                    i += 2
                else:
                    out.append(ch)
                    i += 1
            text = "".join(out)
            cleaned.append(text if text.endswith("\n") or not line.endswith("\n") else text + "\n")
        return cleaned

    @staticmethod
    def _parse_define(line: str) -> Optional[Tuple[str, list]]:
        """Parse a 'define Name [values]' declaration."""
        match = DEFINE_RE.match(line)
        if not match:
            return None
        name = match.group(1)
        raw_vals = match.group(2).strip()
        values = _split_list_values(raw_vals) if raw_vals else []
        return name, values

    @staticmethod
    def _read_dataset_associations(dataset_dir: str) -> dict:
        """Read ESC associations from a data directory."""
        esc_path = os.path.join(dataset_dir, "ExpressionSetConstraintObj.csv")
        if not os.path.exists(esc_path):
            return {}
        # ApiName -> display Name from the same directory, so a row is reachable
        # by either: the inferred name is the ApiName, but an
        # expression_set_name override may pass the display Name
        # (a display label vs its API name).
        display_names = {}
        expr_path = os.path.join(dataset_dir, "ExpressionSet.csv")
        if os.path.exists(expr_path):
            with open(expr_path, newline="") as handle:
                for row in csv.DictReader(handle):
                    api = (row.get("ApiName") or "").strip()
                    name = (row.get("Name") or "").strip()
                    if api and name:
                        display_names[api] = name
        associations_by_model = {}
        with open(esc_path, newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                api = row.get("ExpressionSet.ApiName", "").strip()
                keys = {k for k in (api, row.get("ExpressionSet.Name", "").strip(),
                                    display_names.get(api, "")) if k}
                if not keys:
                    continue
                tag = row.get("ConstraintModelTag", "").strip()
                tag_type = row.get("ConstraintModelTagType", "").strip().lower()
                if not tag or not tag_type:
                    continue
                for model_name in keys:
                    entry = associations_by_model.setdefault(model_name, {"type": set(), "port": set()})
                    if tag_type == "type":
                        entry["type"].add(tag)
                    elif tag_type == "port":
                        entry["port"].add(tag)
        return associations_by_model

    @staticmethod
    def _infer_expression_set_name(cml_path: str, dataset_dirs: List[str]) -> str:
        """Infer the Expression Set name from CSVs or CML filename."""
        cml_name = os.path.splitext(os.path.basename(cml_path))[0]
        for dd in dataset_dirs:
            expr_path = os.path.join(dd, "ExpressionSet.csv")
            if not os.path.exists(expr_path):
                continue
            with open(expr_path, newline="") as handle:
                reader = csv.DictReader(handle)
                for row in reader:
                    # ESC rows are keyed by ExpressionSet.ApiName, which differs
                    # from the display Name for models such as "QuantumBit Bundle".
                    name = (row.get("ApiName") or row.get("Name") or "").strip()
                    if name:
                        return name
        return cml_name


# ---------------------------------------------------------------------------
# Module-level helper functions used by ValidateCML
# (kept at module level for clarity since they are pure functions)
# ---------------------------------------------------------------------------

def _split_list_values(raw: str) -> List[str]:
    """Parse comma-separated list values, stripping quotes."""
    values = []
    for part in raw.split(","):
        part = part.strip()
        if part.startswith('"') and part.endswith('"'):
            part = part[1:-1]
        values.append(part)
    return [v for v in values if v != ""]


def _parse_default_value(annotation_text: str) -> Optional[str]:
    """Extract defaultValue from an annotation string."""
    match = DEFAULT_RE.search(annotation_text)
    if not match:
        return None
    raw = match.group(1).strip()
    if raw.startswith('"') and raw.endswith('"'):
        return raw[1:-1]
    return raw


def extract_annotation_keys(annotation_text: str) -> Set[str]:
    """Extract annotation key names from annotation text."""
    return {match.group(1) for match in ANNOTATION_KEY_RE.finditer(annotation_text)}


def extract_annotation_kv(annotation_text: str) -> Dict[str, str]:
    """Extract annotation key-value pairs from annotation text."""
    result = {}
    for match in ANNOTATION_KV_RE.finditer(annotation_text):
        key, raw = match.group(1), match.group(2).strip()
        if raw.startswith('"') and raw.endswith('"'):
            raw = raw[1:-1]
        result[key] = raw
    return result


def _validate_annotation_values(
    keys: Set[str], values: Dict[str, str], line_no, issues: list, context_label: str
):
    """Validate annotation value types (boolean, integer, enum, date)."""
    for key in sorted(keys):
        value = values.get(key)
        if value is None:
            continue
        if key in BOOLEAN_ANNOTATIONS and value not in {"true", "false"}:
            issues.append(("warning", line_no, f"Annotation '{key}' expects true/false on {context_label}."))
        if key in INTEGER_ANNOTATIONS and not value.isdigit():
            issues.append(("warning", line_no, f"Annotation '{key}' expects an integer on {context_label}."))
        if key in ENUM_ANNOTATIONS and value not in ENUM_ANNOTATIONS[key]:
            issues.append(("warning", line_no, f"Annotation '{key}' expects one of {sorted(ENUM_ANNOTATIONS[key])} on {context_label}."))
        if key in {"startDate", "endDate"} and not DATE_RE.match(value):
            issues.append(("warning", line_no, f"Annotation '{key}' expects ISO date YYYY-MM-DD on {context_label}."))
