"""RLM_RenewalQuotes lets a sales rep run the two renewal buttons, and opens nothing more (todo 738).

Generate Renewal Quote and Consolidate Renewals run with the user's own access. Each fails with "No such
column" for a user who cannot read a field it selects or filters on, so the set grants read on the two that
the sales rep persona lacks (measured on 264 by running both buttons as that user, without and with them).

Stdlib only; the gate runs it as `python tests/test_renewal_quotes_access.py`.
"""
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

UNPACKAGED = Path(__file__).resolve().parents[1] / "unpackaged"
UTILS = UNPACKAGED / "post_utils"
PERMSET = UTILS / "permissionsets" / "RLM_RenewalQuotes.permissionset-meta.xml"
NS = {"sf": "http://soap.sforce.com/2006/04/metadata"}


def _rows(root, tag):
    """Each <tag> of the permission set as a dict of its children."""
    return [{child.tag.split("}")[1]: child.text for child in e} for e in root.findall(f"sf:{tag}", NS)]


def _fields_read(flow, sobject, bundle="post_utils"):
    """Fields the flow's record lookups on sobject filter on or select."""
    root = ET.parse(UNPACKAGED / bundle / "flows" / f"{flow}.flow-meta.xml").getroot()
    return {e.text for lookup in root.findall("sf:recordLookups", NS)
            if lookup.findtext("sf:object", namespaces=NS) == sobject
            for path in ("sf:filters/sf:field", "sf:queriedFields") for e in lookup.findall(path, NS)}


class RenewalQuotesAccessTest(unittest.TestCase):
    def setUp(self):
        self.root = ET.parse(PERMSET).getroot()

    def test_the_two_fields_are_read_and_not_edit(self):
        self.assertCountEqual(_rows(self.root, "fieldPermissions"), [
            {"field": "Asset.CurrentQuantity", "readable": "true", "editable": "false"},
            {"field": "OpportunityLineItem.AssetId", "readable": "true", "editable": "false"}])

    def test_the_set_grants_nothing_beyond_them_the_lock_and_reads(self):
        self.assertEqual(_rows(self.root, "classAccesses"), [{"apexClass": "RLM_RenewalAssetLock", "enabled": "true"}])
        read_only = {"allowRead": "true", "allowCreate": "false", "allowEdit": "false", "allowDelete": "false",
                     "viewAllRecords": "false", "modifyAllRecords": "false"}
        self.assertCountEqual(_rows(self.root, "objectPermissions"),
                              [{"object": name, **read_only} for name in ("Account", "Asset", "Contact")])
        self.assertEqual({e.tag.split("}")[1] for e in self.root},
                         {"classAccesses", "fieldPermissions", "hasActivationRequired", "label", "objectPermissions"})

    def test_the_flows_still_need_both_fields(self):
        """Take a grant out only when no flow below reads the field. The five quick action flows of the
        flag asset_lifecycle_actions have no set of their own that grants it."""
        self.assertIn("AssetId", _fields_read("RLM_CreateQuoteFromRenewalOpp", "OpportunityLineItem"))
        self.assertIn("AssetId", _fields_read("RLM_ConsolidateRenewalOpportunities", "OpportunityLineItem"))
        self.assertIn("CurrentQuantity", _fields_read("RLM_ConsolidateRenewalOpportunities", "Asset"))
        for flow in ("RLM_AmendFromOpportunity", "RLM_AddFilteredAssets", "RLM_AmendAsset", "RLM_RenewAsset",
                     "RLM_CancelAsset"):
            self.assertIn("CurrentQuantity", _fields_read(flow, "Asset", "post_asset_lifecycle_actions"), flow)


if __name__ == "__main__":
    unittest.main()
