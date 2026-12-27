"""Write the large_stx Favorite recipes (`RLM_Favorite__mdt`) for the org's own price book entries.

A Favorite recipe names price book entries by Id, and those Ids differ in every org, so the records
cannot ship as metadata. `config/large_stx_favorites.json` names each product by its code and its
selling model by name; this task resolves them in the org's Standard Price Book, deploys one record
per Favorite, and reads each one back. A record that already holds the recipe is left alone, so a
second run changes nothing. A product the org lacks stops the task with its code and selling model.
"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape

# Import before CumulusCI: cumulusci's project_config does sys.modules.setdefault("tasks", <synthetic>) and then
# sets tasks.__path__ = [], which empties the repo package's path, so a later `tasks.soql_utils` import fails.
from tasks.soql_utils import option_text, project_api_version, soql_quote
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from sf_errors import parse_sf_json, sf_error_detail  # noqa: E402

try:
    from cumulusci.tasks.salesforce import BaseSalesforceTask
    from cumulusci.core.exceptions import CommandException, TaskOptionsError
except ImportError:
    BaseSalesforceTask = object
    CommandException = RuntimeError
    TaskOptionsError = ValueError

REPO = Path(__file__).resolve().parents[1]
DEFAULT_FILE = "config/large_stx_favorites.json"
METADATA_TYPE = "RLM_Favorite"
BUNDLE_ROLES = ("bulkBundle", "largeBundle")
# A custom metadata record name: a letter, then letters, digits and single underscores, no trailing underscore.
DEVELOPER_NAME = re.compile(r"[A-Za-z](?:[A-Za-z0-9]|_(?!_))*(?<!_)")
# The recipe keys each bundle role carries besides its entry Id, as RLM_FavoriteService reads them.
BUNDLE_KEYS = {"bulkBundle": ("expansion", "divisor", "maxQuantity"),
               "largeBundle": ("expansion", "threshold", "excludedTargets")}


def load_favorites(path: Path) -> list:
    """The favorites in `path`, each checked for the keys the recipe needs."""
    try:
        favorites = json.loads(path.read_text(encoding="utf-8"))["favorites"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise TaskOptionsError(f"{path}: not a favorites file ({exc}).") from exc
    if not isinstance(favorites, list) or not favorites:
        raise TaskOptionsError(f"{path}: 'favorites' must be a list with at least one entry.")
    names = set()
    for favorite in favorites:
        name = favorite.get("developerName") if isinstance(favorite, dict) else None
        if not isinstance(name, str) or not DEVELOPER_NAME.fullmatch(name) or name in names:
            raise TaskOptionsError(f"{path}: every favorite needs its own developerName, a valid API name "
                                   f"(found {name!r}).")
        names.add(name)
        for key in ("displayName", "currencyCode", "singleProducts"):
            if not favorite.get(key):
                raise TaskOptionsError(f"{path}: favorite {name} has no {key}.")
        if len(favorite["displayName"]) > 40:
            # It is also the record's label, which custom metadata caps at 40 characters.
            raise TaskOptionsError(f"{path}: favorite {name} displayName is over 40 characters.")
        for role in BUNDLE_ROLES:
            if role in favorite:
                missing = [k for k in ("productCode", "sellingModel", *BUNDLE_KEYS[role]) if k not in favorite[role]]
                if missing:
                    raise TaskOptionsError(f"{path}: favorite {name} {role} has no {', '.join(missing)}.")
        for single in favorite["singleProducts"]:
            if not isinstance(single, dict) or not single.get("productCode") or not single.get("sellingModel"):
                raise TaskOptionsError(f"{path}: favorite {name} has a single product without productCode and sellingModel.")
    return favorites


def wanted_products(favorites: list) -> list:
    """Every (productCode, sellingModel name) the favorites name, each once, in file order."""
    seen = {}
    for favorite in favorites:
        for role in BUNDLE_ROLES:
            if role in favorite:
                seen.setdefault((favorite[role]["productCode"], favorite[role]["sellingModel"]), None)
        for single in favorite["singleProducts"]:
            seen.setdefault((single["productCode"], single["sellingModel"]), None)
    return list(seen)


def index_entries(records: list) -> dict:
    """(productCode, sellingModel name) -> the price book entry rows that match it."""
    found = {}
    for row in records:
        product = row.get("Product2") or {}
        model = row.get("ProductSellingModel") or {}
        found.setdefault((product.get("ProductCode"), model.get("Name")), []).append(row)
    return found


def build_recipes(favorites: list, pricebook: dict, currency_of: dict, entries: dict) -> dict:
    """developerName -> recipe dict, as RLM_FavoriteService.Recipe reads it.

    `currency_of` maps each favorite's developerName to its currency; `entries` maps a currency to
    `index_entries` of the entries read in it. Raises CommandException naming every product and
    selling model that does not resolve, across all the favorites.
    """
    problems, recipes = [], {}

    def entry(favorite, code, model, bundle):
        currency = currency_of[favorite["developerName"]]
        rows = entries.get(currency, {}).get((code, model), [])
        what = f"{favorite['developerName']}: product {code} with selling model {model}"
        if not rows:
            problems.append(f"{what}: no active {currency} entry in "
                            f"{pricebook['Name']} (load the QuantumBit pricing data, or change {DEFAULT_FILE})")
            return None
        if len(rows) > 1:
            problems.append(f"{what}: {len(rows)} entries match; product codes must be unique")
            return None
        row = rows[0]
        is_bundle = (row.get("Product2") or {}).get("Type") == "Bundle"
        if is_bundle != bundle:
            problems.append(f"{what}: is {'a bundle' if is_bundle else 'not a bundle'}, but its role needs "
                            f"{'a bundle' if bundle else 'a product that is not one'}")
            return None
        return row

    for favorite in favorites:
        recipe = {"version": 1, "displayName": favorite["displayName"], "priceBookId": pricebook["Id"],
                  "priceBookName": pricebook["Name"], "currencyCode": currency_of[favorite["developerName"]]}
        for role in BUNDLE_ROLES:
            rule = favorite.get(role)
            if rule:
                row = entry(favorite, rule["productCode"], rule["sellingModel"], True)
                if row:
                    recipe[role] = {"pbeId": row["Id"], **{k: rule[k] for k in BUNDLE_KEYS[role]}}
        singles = []
        for single in favorite["singleProducts"]:
            row = entry(favorite, single["productCode"], single["sellingModel"], False)
            if row:
                singles.append({"pbeId": row["Id"], "productCode": single["productCode"],
                                "sellingModel": row["ProductSellingModel"]["SellingModelType"]})
        recipe["singleProducts"] = singles
        recipes[favorite["developerName"]] = recipe
    if problems:
        raise CommandException("Favorite recipes not written; nothing was deployed:\n  " + "\n  ".join(problems))
    return recipes


def measured_expansion(recipe: dict) -> int:
    return (recipe.get("bulkBundle") or {}).get("expansion") or 0


def record_matches(row: dict, favorite: dict, recipe: dict) -> bool:
    """Whether a queried RLM_Favorite__mdt row already holds this favorite's recipe, active."""
    if not row or row.get("RLM_Active__c") is not True or row.get("RLM_Display_Name__c") != favorite["displayName"]:
        return False
    if row.get("MasterLabel") != favorite["displayName"]:
        return False
    if (row.get("RLM_Measured_Bundle_Expansion__c") or 0) != measured_expansion(recipe):
        return False
    try:
        return json.loads(row.get("RLM_Recipe_JSON__c") or "") == recipe
    except ValueError:
        return False


def record_xml(favorite: dict, recipe: dict) -> str:
    recipe_json = json.dumps(recipe, separators=(",", ":"))
    label = escape(favorite["displayName"])
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<CustomMetadata xmlns="http://soap.sforce.com/2006/04/metadata" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema">
    <label>{label}</label>
    <protected>false</protected>
    <values><field>RLM_Active__c</field><value xsi:type="xsd:boolean">true</value></values>
    <values><field>RLM_Display_Name__c</field><value xsi:type="xsd:string">{label}</value></values>
    <values><field>RLM_Measured_Bundle_Expansion__c</field><value xsi:type="xsd:double">{measured_expansion(recipe)}</value></values>
    <values><field>RLM_Recipe_JSON__c</field><value xsi:type="xsd:string">{escape(recipe_json)}</value></values>
</CustomMetadata>
"""


def package_xml(names: list, api_version: str) -> str:
    members = "".join(f"<members>{METADATA_TYPE}.{escape(name)}</members>" for name in names)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<Package xmlns="http://soap.sforce.com/2006/04/metadata">'
            f"<types>{members}<name>CustomMetadata</name></types><version>{api_version}</version></Package>\n")


class SeedLargeStxFavorites(BaseSalesforceTask):
    task_docs = """
    Resolve each Favorite in the favorites file (product code and selling model name) to the org's Standard Price
    Book entries and write one active RLM_Favorite record per Favorite, then read every record back. Records that
    already hold their recipe are left as they are. Stops before deploying anything when a product, its selling
    model or its entry is missing, naming each one.
    """
    task_options = {
        "favorites_file": {
            "description": f"The favorites file, relative to the repository root. Default: {DEFAULT_FILE}",
            "required": False,
        },
    }

    def _sf(self, args):
        return subprocess.run(["sf", *args, "--target-org", self._username, "--json"],
                              capture_output=True, text=True)

    def _query(self, soql: str) -> list:
        result = self._sf(["data", "query", "--query", soql])
        payload = parse_sf_json(result.stdout)
        if result.returncode != 0 or not payload or payload.get("status") != 0:
            raise CommandException(f"Query failed ({soql.split(' FROM ')[1].split()[0]}): {sf_error_detail(result)}")
        return (payload.get("result") or {}).get("records") or []

    def _entry_has_currency(self) -> bool:
        result = self._sf(["sobject", "describe", "--sobject", "PricebookEntry"])
        payload = parse_sf_json(result.stdout)
        if result.returncode != 0 or not payload or payload.get("status") != 0:
            raise CommandException(f"Describing PricebookEntry failed: {sf_error_detail(result)}")
        return any(field.get("name") == "CurrencyIsoCode" for field in (payload.get("result") or {}).get("fields", []))

    def _run_task(self):
        name = option_text(self.options.get("favorites_file"), "favorites_file", TaskOptionsError) or DEFAULT_FILE
        favorites = load_favorites(REPO / name)
        self._username = getattr(self.org_config, "username", None)
        if not self._username:
            raise TaskOptionsError("No target org username available for the query and deploy.")
        api_version = project_api_version(self.project_config, TaskOptionsError)

        books = self._query("SELECT Id, Name FROM Pricebook2 WHERE IsStandard = true AND IsActive = true LIMIT 1")
        if not books:
            raise CommandException("The org has no active Standard Price Book; load the QuantumBit pricing data first.")
        pricebook = books[0]
        multi_currency = self._entry_has_currency()
        if multi_currency:
            currency_of = {f["developerName"]: f["currencyCode"] for f in favorites}
        else:
            # A single-currency org has one currency for every entry: each favorite must name it.
            org_currency = self._query("SELECT DefaultCurrencyIsoCode FROM Organization LIMIT 1")[0]["DefaultCurrencyIsoCode"]
            wrong = [f["developerName"] for f in favorites if f["currencyCode"] != org_currency]
            if wrong:
                raise CommandException(f"The org's only currency is {org_currency}; favorite(s) {', '.join(wrong)} "
                                       "name another. Nothing was deployed.")
            currency_of = {f["developerName"]: org_currency for f in favorites}

        codes = sorted({code for code, _ in wanted_products(favorites)})
        entries = {}
        for currency in sorted(set(currency_of.values())):
            soql = ("SELECT Id, Product2.ProductCode, Product2.Type, ProductSellingModel.Name, "
                    "ProductSellingModel.SellingModelType FROM PricebookEntry "
                    f"WHERE Pricebook2Id = {soql_quote(pricebook['Id'])} AND IsActive = true AND IsDerived = false "
                    f"AND Product2.IsActive = true AND Product2.ProductCode IN ({', '.join(soql_quote(c) for c in codes)})")
            if multi_currency:
                soql += f" AND CurrencyIsoCode = {soql_quote(currency)}"
            entries[currency] = index_entries(self._query(soql))
        recipes = build_recipes(favorites, pricebook, currency_of, entries)

        by_name = {f["developerName"]: f for f in favorites}
        changed = [n for n, row in self._read_records(list(recipes)).items()
                   if not record_matches(row, by_name[n], recipes[n])]
        if not changed:
            self.logger.info(f"All {len(recipes)} Favorite record(s) already hold their recipes; nothing deployed.")
            return
        self.logger.info(f"Deploying {len(changed)} Favorite record(s): {', '.join(changed)}")
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp)
            (bundle / "customMetadata").mkdir()
            for n in changed:
                (bundle / "customMetadata" / f"{METADATA_TYPE}.{n}.md").write_text(
                    record_xml(by_name[n], recipes[n]), encoding="utf-8")
            (bundle / "package.xml").write_text(package_xml(changed, api_version), encoding="utf-8")
            result = self._sf(["project", "deploy", "start", "--metadata-dir", str(bundle), "--wait", "10"])
            if result.returncode != 0:
                raise CommandException(f"Favorite deploy failed: {sf_error_detail(result)}")

        stale = [n for n, row in self._read_records(changed).items() if not record_matches(row, by_name[n], recipes[n])]
        if stale:
            raise CommandException(f"Read back after the deploy: {', '.join(stale)} do(es) not hold the recipe sent.")
        for n in changed:
            self.logger.info(f"  {n}: {len(recipes[n]['singleProducts'])} single product(s), "
                             f"bundles {', '.join(r for r in BUNDLE_ROLES if r in recipes[n]) or 'none'}; read back")

    def _read_records(self, names: list) -> dict:
        """developerName -> its RLM_Favorite__mdt row, or None when the org has none."""
        rows = self._query(
            "SELECT DeveloperName, MasterLabel, RLM_Active__c, RLM_Display_Name__c, RLM_Measured_Bundle_Expansion__c, "
            f"RLM_Recipe_JSON__c FROM {METADATA_TYPE}__mdt WHERE DeveloperName IN ({', '.join(soql_quote(n) for n in names)})")
        found = {row.get("DeveloperName"): row for row in rows}
        return {n: found.get(n) for n in names}
