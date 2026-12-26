"""seed_large_stx_favorites: resolve, deploy, read back and rerun against a scripted `sf`."""
import contextlib
import json
import logging
import re
import subprocess
import sys
import tempfile
import types
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

# Import repo `tasks.*` modules before cumulusci (see rlm_manage_flows).
import tasks.rlm_large_stx_favorites as mod  # noqa: E402

USER = "user@example.test"
TOKEN = "00Dxx0000000001!TOKEN"
BOOK = {"Id": "01sxx0000000001AAA", "Name": "Standard Price Book"}
MODEL_TYPES = {"One-Time": "OneTime", "Evergreen Monthly": "Evergreen", "Term Annual": "TermDefined",
               "Evergreen Annual": "Evergreen"}
NS = {"md": "http://soap.sforce.com/2006/04/metadata"}
XSI_TYPE = "{http://www.w3.org/2001/XMLSchema-instance}type"
SHIPPED = mod.load_favorites(REPO / mod.DEFAULT_FILE)


class Raised:
    value = None


@contextlib.contextmanager
def raises(kind, match=None):
    """The block must raise `kind`, its text matching the regular expression `match`."""
    caught = Raised()
    try:
        yield caught
    except kind as exc:
        caught.value = exc
        assert match is None or re.search(match, str(exc)), f"{exc!r} does not match {match!r}"
    else:
        raise AssertionError(f"{kind.__name__} not raised")


def entry(n, code, model, currency="USD", bundle=False):
    return {"Id": f"01uxx{n:013d}", "CurrencyIsoCode": currency,
            "Product2": {"ProductCode": code, "Type": "Bundle" if bundle else None},
            "ProductSellingModel": {"Name": model, "SellingModelType": MODEL_TYPES[model]}}


def catalog(favorites=SHIPPED, currency="USD", skip=()):
    """An entry for every product the favorites name, bundles typed as bundles, less `skip`."""
    bundles = {(f[r]["productCode"], f[r]["sellingModel"]) for f in favorites for r in mod.BUNDLE_ROLES if r in f}
    return [entry(n, code, model, currency, (code, model) in bundles)
            for n, (code, model) in enumerate(mod.wanted_products(favorites), 1) if (code, model) not in skip]


class FakeOrg:
    """Plays `sf data query`, `sf sobject describe` and `sf project deploy` for one org.

    store_on_deploy False: a deploy reports success but stores nothing (to test the read-back).
    """

    def __init__(self, entries, multi_currency=True, org_currency="USD", records=None, store_on_deploy=True):
        self.entries = entries
        self.multi_currency = multi_currency
        self.org_currency = org_currency
        self.records = dict(records or {})
        self.store_on_deploy = store_on_deploy
        self.argvs, self.deploys, self.queries = [], [], []

    @staticmethod
    def ok(result):
        return subprocess.CompletedProcess([], 0, json.dumps({"status": 0, "result": result}), "")

    def run(self, argv, **_kw):
        self.argvs.append(argv)
        if argv[1:3] == ["data", "query"]:
            soql = argv[argv.index("--query") + 1]
            self.queries.append(soql)
            return self.ok({"records": self.query(soql)})
        if argv[1:3] == ["sobject", "describe"]:
            fields = [{"name": "Id"}] + ([{"name": "CurrencyIsoCode"}] if self.multi_currency else [])
            return self.ok({"fields": fields})
        if argv[1:3] == ["project", "deploy"]:
            return self.deploy(Path(argv[argv.index("--metadata-dir") + 1]))
        raise AssertionError(f"unexpected sf call {argv}")

    def query(self, soql):
        if "FROM Pricebook2" in soql:
            return [dict(BOOK)]
        if "FROM Organization" in soql:
            return [{"DefaultCurrencyIsoCode": self.org_currency}]
        if "FROM PricebookEntry" in soql:
            assert "CurrencyIsoCode" not in soql or self.multi_currency, "currency filter in a single-currency org"
            codes = set(re.findall(r"'([^']*)'", soql.split("ProductCode IN (")[1].split(")")[0]))
            currency = re.search(r"CurrencyIsoCode = '([^']*)'", soql)
            return [e for e in self.entries if e["Product2"]["ProductCode"] in codes
                    and (not currency or e["CurrencyIsoCode"] == currency.group(1))]
        if "FROM RLM_Favorite__mdt" in soql:
            names = set(re.findall(r"'([^']*)'", soql.split("DeveloperName IN (")[1]))
            return [dict(r, DeveloperName=n) for n, r in self.records.items() if n in names]
        raise AssertionError(f"unexpected query {soql}")

    def deploy(self, bundle):
        package = ET.parse(bundle / "package.xml").getroot()
        assert package.find("md:types/md:name", NS).text == "CustomMetadata"
        members = [m.text for m in package.findall("md:types/md:members", NS)]
        sent = {}
        for member in members:
            root = ET.parse(bundle / "customMetadata" / f"{member}.md").getroot()
            row = {"MasterLabel": root.find("md:label", NS).text}
            for value in root.findall("md:values", NS):
                node = value.find("md:value", NS)
                kind, text = node.get(XSI_TYPE), node.text
                row[value.find("md:field", NS).text] = (text == "true" if kind == "xsd:boolean"
                                                       else float(text) if kind == "xsd:double" else text)
            sent[member.split(".", 1)[1]] = row
        self.deploys.append(sent)
        if self.store_on_deploy:
            self.records.update(sent)
        return self.ok({"status": "Succeeded"})


def run(org, options=None):
    task = mod.SeedLargeStxFavorites.__new__(mod.SeedLargeStxFavorites)
    task.org_config = types.SimpleNamespace(username=USER, access_token=TOKEN)
    task.project_config = types.SimpleNamespace(project__package__api_version="68.0")
    task.options = options or {}
    task.logger = logging.getLogger(f"t{id(task)}")
    with mock.patch.object(subprocess, "run", side_effect=org.run):
        task._run_task()


def stored_recipe(org, name="Gold"):
    return json.loads(org.records[name]["RLM_Recipe_JSON__c"])


def test_shipped_file_names_gold_with_both_bundles_and_three_selling_models():
    gold = next(f for f in SHIPPED if f["developerName"] == "Gold")
    assert {r for r in mod.BUNDLE_ROLES if r in gold} == set(mod.BUNDLE_ROLES)
    assert {MODEL_TYPES[s["sellingModel"]] for s in gold["singleProducts"]} == {"OneTime", "Evergreen", "TermDefined"}


def test_first_run_deploys_gold_and_every_id_resolves_to_its_product_and_model():
    org = FakeOrg(catalog())
    run(org)
    assert len(org.deploys) == 1 and set(org.deploys[0]) == {"Gold"}
    row, recipe = org.records["Gold"], stored_recipe(org)
    assert row["RLM_Active__c"] is True and row["RLM_Display_Name__c"] == "Gold" and row["MasterLabel"] == "Gold"
    assert row["RLM_Measured_Bundle_Expansion__c"] == 7
    by_id = {e["Id"]: e for e in org.entries}
    gold = SHIPPED[0]
    for role in mod.BUNDLE_ROLES:
        e = by_id[recipe[role]["pbeId"]]
        assert (e["Product2"]["ProductCode"], e["ProductSellingModel"]["Name"]) == (
            gold[role]["productCode"], gold[role]["sellingModel"])
        assert {k: recipe[role][k] for k in mod.BUNDLE_KEYS[role]} == {k: gold[role][k] for k in mod.BUNDLE_KEYS[role]}
    assert len(recipe["singleProducts"]) == len(gold["singleProducts"])
    for single, wanted in zip(recipe["singleProducts"], gold["singleProducts"]):
        e = by_id[single["pbeId"]]
        assert (e["Product2"]["ProductCode"], e["ProductSellingModel"]["Name"]) == (
            wanted["productCode"], wanted["sellingModel"])
        assert single["sellingModel"] == e["ProductSellingModel"]["SellingModelType"]
    assert (recipe["priceBookId"], recipe["priceBookName"], recipe["currencyCode"]) == (BOOK["Id"], BOOK["Name"], "USD")


def test_second_run_changes_nothing():
    org = FakeOrg(catalog())
    run(org)
    before = json.dumps(org.records, sort_keys=True)
    run(org)
    assert len(org.deploys) == 1
    assert json.dumps(org.records, sort_keys=True) == before


def test_a_record_with_other_ids_is_rewritten():
    org = FakeOrg(catalog())
    run(org)
    stale = stored_recipe(org)
    stale["singleProducts"][0]["pbeId"] = "01uxx9999999999999"
    org.records["Gold"]["RLM_Recipe_JSON__c"] = json.dumps(stale)
    run(org)
    assert len(org.deploys) == 2
    assert stored_recipe(org)["singleProducts"][0]["pbeId"] == org.entries[2]["Id"]


def test_an_inactive_record_is_reactivated():
    org = FakeOrg(catalog())
    run(org)
    org.records["Gold"]["RLM_Active__c"] = False
    run(org)
    assert len(org.deploys) == 2 and org.records["Gold"]["RLM_Active__c"] is True


def test_a_missing_product_stops_before_any_deploy_and_is_named():
    org = FakeOrg(catalog(skip={("QB-HD 4TB", "One-Time"), ("TEST-SUB", "Term Annual")}))
    with raises(mod.CommandException) as error:
        run(org)
    text = str(error.value)
    assert "QB-HD 4TB with selling model One-Time" in text and "TEST-SUB with selling model Term Annual" in text
    assert "nothing was deployed" in text
    assert org.deploys == [] and org.records == {}


def test_an_entry_in_another_currency_does_not_count():
    org = FakeOrg(catalog(currency="EUR"))
    with raises(mod.CommandException, match="no active USD entry"):
        run(org)
    assert org.deploys == []


def test_a_bundle_role_needs_a_bundle():
    entries = catalog()
    for e in entries:
        if e["Product2"]["ProductCode"] == "QB-QRack-750":
            e["Product2"]["Type"] = None
    with raises(mod.CommandException, match="QB-QRack-750 with selling model One-Time: is not a bundle"):
        run(FakeOrg(entries))


def test_two_matching_entries_stop_the_task():
    entries = catalog()
    entries.append(dict(entries[0], Id="01uxx0000000000999"))
    with raises(mod.CommandException, match="2 entries match"):
        run(FakeOrg(entries))


def test_a_deploy_the_org_did_not_store_fails_the_read_back():
    org = FakeOrg(catalog(), store_on_deploy=False)
    with raises(mod.CommandException, match="Read back after the deploy: Gold"):
        run(org)


def test_a_refused_deploy_fails():
    org = FakeOrg(catalog(), store_on_deploy=False)
    org.deploy = lambda bundle: subprocess.CompletedProcess([], 1, '{"status": 1, "message": "refused"}', "")
    with raises(mod.CommandException, match="Favorite deploy failed"):
        run(org)


def test_single_currency_org_reads_entries_without_a_currency_filter():
    org = FakeOrg(catalog(), multi_currency=False, org_currency="USD")
    run(org)
    assert stored_recipe(org)["currencyCode"] == "USD"
    assert not any("CurrencyIsoCode =" in q for q in org.queries)


def test_single_currency_org_in_another_currency_stops():
    org = FakeOrg(catalog(), multi_currency=False, org_currency="EUR")
    with raises(mod.CommandException, match="only currency is EUR"):
        run(org)
    assert org.deploys == []


def test_every_sf_call_names_the_username_and_never_the_token():
    org = FakeOrg(catalog())
    run(org)
    for argv in org.argvs:
        assert argv[argv.index("--target-org") + 1] == USER
        assert TOKEN not in " ".join(argv)


def test_recipe_keys_are_fields_of_the_apex_recipe():
    """The JSON keys the task writes must be fields of RLM_FavoriteService's classes, or Apex drops them."""
    apex = (REPO / "unpackaged/post_large_stx/classes/RLM_FavoriteService.cls").read_text()

    def fields(cls):
        body = apex.split(f"public class {cls} {{", 1)[1].split("}", 1)[0]
        return set(re.findall(r"public\s+[\w<>]+\s+(\w+);", body))

    org = FakeOrg(catalog())
    run(org)
    recipe = stored_recipe(org)
    assert set(recipe) <= fields("Recipe")
    for role in mod.BUNDLE_ROLES:
        assert set(recipe[role]) <= fields("BundleRule")
    for single in recipe["singleProducts"]:
        assert set(single) <= fields("SingleRule")


MALFORMED = [
    ({}, "not a favorites file"),
    ({"favorites": [{"developerName": "A", "displayName": "x" * 41, "currencyCode": "USD",
                     "singleProducts": [{"productCode": "X", "sellingModel": "One-Time"}]}]}, "over 40 characters"),
    ({"favorites": [{"developerName": "Gold__x", "displayName": "A", "currencyCode": "USD",
                     "singleProducts": [{"productCode": "X", "sellingModel": "One-Time"}]}]}, "valid API name"),
    ({"favorites": []}, "at least one entry"),
    ({"favorites": [{"developerName": "A", "displayName": "A", "currencyCode": "USD"}]}, "has no singleProducts"),
    ({"favorites": [{"developerName": "A", "displayName": "A", "currencyCode": "USD",
                     "singleProducts": [{"productCode": "X", "sellingModel": "One-Time"}],
                     "bulkBundle": {"productCode": "B", "sellingModel": "One-Time"}}]}, "bulkBundle has no expansion"),
]


def test_a_malformed_favorites_file_is_refused():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "favorites.json"
        for body, message in MALFORMED:
            path.write_text(json.dumps(body))
            with raises(mod.TaskOptionsError, match=message):
                mod.load_favorites(path)


if __name__ == "__main__":
    sys.path.insert(0, str(REPO / "tests"))
    from _harness import Harness

    sys.exit(Harness("large_stx favorites seed").run_tests(globals()))
