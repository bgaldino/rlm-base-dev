"""Create Lightning Email Templates for RLM Approval notifications.

EmailTemplatePage FlexiPages cannot be deployed via Metadata API or Tooling API
(platform restriction). This task creates EmailTemplate SObject records directly
via the REST API, reading template definitions from the dataset CSV.

Template definitions are stored in:
  datasets/sfdmu/qb/en-US/qb-approvals/EmailTemplate.csv

The alerts that use the templates are loaded and linked afterwards, by the qb-approvals
plan (insert_qb_approvals_data).

An approval alert uses its template only when the template is active ("Available for Use") and its
entity (RelatedEntityType) is the object the approval runs on. A template created over REST has
neither unless the call sets them.

The task is idempotent: a template that already exists by Name keeps its content, and only these two
fields are set if they differ.
"""

import csv
import json
import requests
from pathlib import Path

# Import repo `tasks.*` before cumulusci: its project_config empties tasks.__path__, so a later `tasks.soql_utils` import fails.
from tasks.soql_utils import project_api_version, soql_quote

try:
    from cumulusci.tasks.salesforce import BaseSalesforceTask
    from cumulusci.core.exceptions import TaskOptionsError
except ImportError:
    BaseSalesforceTask = object  # type: ignore
    TaskOptionsError = Exception  # type: ignore

DEFAULT_TEMPLATE_CSV = "datasets/sfdmu/qb/en-US/qb-approvals/EmailTemplate.csv"


class CreateApprovalEmailTemplates(BaseSalesforceTask):
    """Create SFX-type Lightning Email Templates from the qb-approvals EmailTemplate.csv."""

    task_options = {
        "template_csv": {
            "description": (
                "Path to EmailTemplate CSV (relative to repo root). "
                f"Defaults to {DEFAULT_TEMPLATE_CSV}."
            ),
            "required": False,
        },
    }

    def _run_task(self):
        repo_root = Path(self.project_config.repo_root)

        template_csv = repo_root / (
            self.options.get("template_csv") or DEFAULT_TEMPLATE_CSV
        )

        if not template_csv.exists():
            raise TaskOptionsError(f"EmailTemplate CSV not found: {template_csv}")

        templates = self._read_csv(template_csv)

        self.logger.info("Read %d template(s) from %s", len(templates), template_csv)

        headers, base_url = self._api_headers()
        session = requests.Session()
        session.headers.update(headers)

        folder_id = self._get_org_id(base_url, session)

        self.logger.info("Using org ID as FolderId (Unfiled Public): %s", folder_id)

        self._create_templates(base_url, session, templates, folder_id)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _read_csv(self, path):
        with open(path, newline="", encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))

    def _api_headers(self):
        access_token = self.org_config.access_token
        instance_url = self.org_config.instance_url
        api_version = project_api_version(self.project_config, default="68.0")
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }
        base_url = f"{instance_url}/services/data/v{api_version}"
        return headers, base_url

    _TIMEOUT = 30  # seconds; prevents indefinite hang if Salesforce stalls

    def _get_org_id(self, base_url, session):
        resp = session.get(
            f"{base_url}/query",
            params={"q": "SELECT Id FROM Organization LIMIT 1"},
            timeout=self._TIMEOUT,
        )
        resp.raise_for_status()
        return resp.json()["records"][0]["Id"]

    def _create_templates(self, base_url, session, templates, folder_id):
        if not templates:
            self.logger.info("No template rows in CSV; skipping template creation.")
            return

        no_entity = [t["Name"] for t in templates if not (t.get("RelatedEntityType") or "").strip()]
        if no_entity:
            raise TaskOptionsError(
                f"No RelatedEntityType in the template CSV for: {', '.join(no_entity)}. "
                "Set it to the object the approval runs on, such as Quote."
            )

        names = [t["Name"] for t in templates]
        names_soql = ", ".join(soql_quote(n) for n in names)
        soql = f"SELECT Id, Name, IsActive, RelatedEntityType FROM EmailTemplate WHERE Name IN ({names_soql})"
        resp = session.get(
            f"{base_url}/query",
            params={"q": soql},
            timeout=self._TIMEOUT,
        )
        resp.raise_for_status()
        existing = {}
        for record in resp.json()["records"]:
            if record["Name"] in existing:
                raise RuntimeError(
                    f"The org has more than one email template named '{record['Name']}': "
                    f"{existing[record['Name']]['Id']} and {record['Id']}. The approval alerts find their "
                    "template by name, so rename or delete the one they should not use, then run this again."
                )
            existing[record["Name"]] = record

        for tmpl in templates:
            name = tmpl["Name"]
            usable = {"IsActive": True, "RelatedEntityType": tmpl["RelatedEntityType"].strip()}
            if name in existing:
                if all(existing[name][field] == value for field, value in usable.items()):
                    self.logger.info("Template already exists, skipping: %s", name)
                else:
                    self._make_usable(base_url, session, existing[name], usable)
                continue

            payload = {
                "Name": name,
                "DeveloperName": tmpl["DeveloperName"],
                "Subject": tmpl["Subject"],
                "HtmlValue": tmpl["HtmlValue"],
                "TemplateType": "custom",
                "UiType": tmpl.get("UiType") or "SFX",
                "FolderId": folder_id,
                **usable,
            }
            resp = session.post(
                f"{base_url}/sobjects/EmailTemplate",
                data=json.dumps(payload),
                timeout=self._TIMEOUT,
            )
            if resp.status_code in (200, 201):
                self.logger.info("Created template: %s (%s)", name, resp.json()["id"])
            else:
                raise RuntimeError(
                    f"Failed to create EmailTemplate '{name}': {resp.text}"
                )

    def _make_usable(self, base_url, session, template, usable):
        resp = session.patch(
            f"{base_url}/sobjects/EmailTemplate/{template['Id']}",
            data=json.dumps(usable),
            timeout=self._TIMEOUT,
        )
        if not resp.ok:
            raise RuntimeError(
                f"Failed to update EmailTemplate '{template['Name']}': {resp.text}"
            )
        self.logger.info("Set existing template active, with its entity: %s", template["Name"])
