"""Robot Framework keyword library for Salesforce REST API operations.

Provides keywords for creating, querying, and deleting Salesforce records
via the REST API. Used by E2E tests to set up test data, poll async
operations, and verify record state without relying on the UI.

Authentication uses the ORG_ALIAS variable and the repo's shared helper,
``scripts/sf_token.py`` (``org_auth``): the instance URL comes from
``sf org display --json``, and when the token there is redacted (sf 2.136.8+
without ``SF_TEMP_SHOW_SECRETS``) the helper fetches it with
``sf org auth show-access-token --json``. The helper owns the token rule and
its no-leak rules; this library only turns its ``SfTokenError`` into the
``AssertionError`` Robot reports. The token is never logged or included in an
error message.
"""

import logging
import sys
import time
from pathlib import Path

import requests
from robot.api.deco import keyword
from robot.libraries.BuiltIn import BuiltIn

# scripts/ is found from this file, so the import works however Robot is run
# (cci robot_e2e or a bare robot call from a clone). Appended, not inserted, so
# no module in scripts/ can shadow an installed package.
_SCRIPTS_DIR = str(Path(__file__).resolve().parents[3] / "scripts")
if _SCRIPTS_DIR not in sys.path:
    sys.path.append(_SCRIPTS_DIR)
from sf_token import SfTokenError, org_auth  # noqa: E402

_logger = logging.getLogger(__name__)


class SalesforceAPI:
    """Keyword library for Salesforce REST API operations in E2E tests."""

    ROBOT_LIBRARY_SCOPE = "TEST"

    # Kept in step with the project's API version; the constant below is the single
    # source of truth. Naming the version in this comment too put it out of the bump
    # script's reach (a version inside prose is not a quoted literal), so the comment
    # went stale against the line it describes.
    API_VERSION = "v68.0"

    # Default timeout (seconds) for all outbound REST requests.
    # Prevents CI runners from blocking indefinitely on network stalls.
    REQUEST_TIMEOUT = 30

    def __init__(self):
        self._access_token = None
        self._instance_url = None
        self._created_record_ids = []

    # ── Authentication ───────────────────────────────────────────────

    def _ensure_authenticated(self):
        """Authenticate via the shared sf token helper if not already authenticated."""
        if self._access_token and self._instance_url:
            return
        org_alias = BuiltIn().get_variable_value("${ORG_ALIAS}", "")
        if not org_alias:
            raise AssertionError(
                "ORG_ALIAS variable must be set "
                "(e.g. -v ORG_ALIAS:my-scratch)"
            )
        try:
            instance_url, access_token = org_auth(org_alias, timeout=self.REQUEST_TIMEOUT)
        except SfTokenError as exc:
            # The helper's message never holds the token; `from None` keeps the
            # Robot failure to that one message.
            raise AssertionError(str(exc)) from None
        self._access_token = access_token
        self._instance_url = instance_url
        # No org identifier: a CCI name can be the username, an email address, and the log is kept.
        _logger.info("Authenticated for the target org")

    def _headers(self):
        """Return HTTP headers for REST API calls."""
        return {
            "Authorization": f"Bearer {self._access_token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _sobject_url(self, sobject, record_id=""):
        """Return the SObject REST API URL."""
        base = f"{self._instance_url}/services/data/{self.API_VERSION}/sobjects/{sobject}"
        if record_id:
            base = f"{base}/{record_id}"
        return base

    def _query_url(self):
        """Return the SOQL query REST API URL."""
        return f"{self._instance_url}/services/data/{self.API_VERSION}/query"

    # ── Record Creation ──────────────────────────────────────────────

    @keyword
    def create_account_via_api(self, name):
        """Create an Account record and return its Id.

        Args:
            name: Account name.

        Returns:
            The new Account record Id.
        """
        return self._create_record("Account", {"Name": name})

    @keyword
    def create_opportunity_via_api(self, name, account_id, stage="Prospecting",
                                   close_date=None):
        """Create an Opportunity record and return its Id.

        Args:
            name: Opportunity name.
            account_id: Parent Account Id.
            stage: Stage name (default: Prospecting).
            close_date: Close date in YYYY-MM-DD format. Defaults to 90 days from now.

        Returns:
            The new Opportunity record Id.
        """
        if not close_date:
            close_date = time.strftime(
                "%Y-%m-%d", time.localtime(time.time() + 90 * 86400)
            )
        return self._create_record(
            "Opportunity",
            {
                "Name": name,
                "AccountId": account_id,
                "StageName": stage,
                "CloseDate": close_date,
            },
        )

    @keyword
    def create_quote_via_api(self, name, opportunity_id, pricebook2_id=None):
        """Create a Quote record and return its Id.

        Args:
            name: Quote name.
            opportunity_id: Parent Opportunity Id.
            pricebook2_id: Optional price book. The line editor's quick add searches
                the quote's price book, so a quote made for it needs one.

        Returns:
            The new Quote record Id.
        """
        fields = {"Name": name, "OpportunityId": opportunity_id}
        if pricebook2_id:
            self._validate_salesforce_id(pricebook2_id)
            fields["Pricebook2Id"] = pricebook2_id
        return self._create_record("Quote", fields)

    @keyword
    def add_quote_line_item_via_api(self, quote_id, product2_id, quantity=1,
                                     unit_price=None, pricebook_entry_id=None):
        """Add a QuoteLineItem to a Quote.

        Args:
            quote_id: Quote Id.
            product2_id: Product2 Id.
            quantity: Quantity (default: 1).
            unit_price: Unit price override. Optional if PricebookEntryId is provided.
            pricebook_entry_id: PricebookEntryId. Required — no automatic lookup
                is performed. Use find_pricebook_entry() to obtain one if needed.

        Returns:
            The new QuoteLineItem record Id.
        """
        fields = {
            "QuoteId": quote_id,
            "Product2Id": product2_id,
            "Quantity": int(quantity),
        }
        if pricebook_entry_id:
            fields["PricebookEntryId"] = pricebook_entry_id
        if unit_price is not None:
            fields["UnitPrice"] = float(unit_price)
        return self._create_record("QuoteLineItem", fields)

    def _create_record(self, sobject, fields):
        """Create a record and track its Id for cleanup."""
        self._ensure_authenticated()
        resp = requests.post(
            self._sobject_url(sobject),
            headers=self._headers(),
            json=fields,
            timeout=self.REQUEST_TIMEOUT,
        )
        if resp.status_code not in (200, 201):
            raise AssertionError(
                f"Failed to create {sobject}: {resp.status_code} {resp.text}"
            )
        record_id = resp.json().get("id")
        self._created_record_ids.append((sobject, record_id))
        _logger.info("Created %s: %s", sobject, record_id)
        return record_id

    # ── Querying ─────────────────────────────────────────────────────

    @staticmethod
    def _validate_salesforce_id(value):
        """Validate that value matches the Salesforce 15- or 18-character Id format.

        Raises AssertionError if the value does not match [A-Za-z0-9]{15} or
        [A-Za-z0-9]{18}, preventing malformed or injected values from reaching
        SOQL string interpolation.
        """
        import re
        if not re.fullmatch(r'[A-Za-z0-9]{15}|[A-Za-z0-9]{18}', str(value)):
            raise AssertionError(
                f"Invalid Salesforce Id format: '{value}'. "
                "Expected 15 or 18 alphanumeric characters."
            )

    @keyword
    def validate_salesforce_id(self, value):
        """Validate that value matches the Salesforce 15- or 18-character Id format.

        Args:
            value: The Id string to validate.

        Raises:
            AssertionError: If the value is not a valid Salesforce Id.
        """
        self._validate_salesforce_id(value)

    @staticmethod
    def _soql_escape(value):
        """Escape a string value for embedding in a SOQL string literal.

        Replaces single quotes with escaped single quotes to prevent
        SOQL injection from user-supplied names or CLI overrides.
        """
        return str(value).replace("'", "\\'")

    @keyword
    def query_records(self, soql):
        """Execute a SOQL query and return the list of records.

        Returns only the first page of results (up to 2,000 rows). Salesforce
        returns done=false and a nextRecordsUrl when results exceed one page;
        this method does not follow pagination. All callers should include a
        LIMIT clause or use aggregate queries (e.g. COUNT) to stay within a
        single page and avoid silently truncated results.

        Args:
            soql: SOQL query string. Must include LIMIT or be an aggregate
                query to guarantee complete results.

        Returns:
            List of record dictionaries (first page only).
        """
        self._ensure_authenticated()
        resp = requests.get(
            self._query_url(),
            headers=self._headers(),
            params={"q": soql},
            timeout=self.REQUEST_TIMEOUT,
        )
        if resp.status_code != 200:
            raise AssertionError(
                f"SOQL query failed: {resp.status_code} {resp.text}"
            )
        return resp.json().get("records", [])

    @keyword
    def query_record_by_id(self, sobject, record_id, fields="Id,Name"):
        """Query a single record by Id.

        Args:
            sobject: SObject API name.
            record_id: Record Id.
            fields: Comma-separated field list.

        Returns:
            Record dictionary.
        """
        self._ensure_authenticated()
        resp = requests.get(
            self._sobject_url(sobject, record_id),
            headers=self._headers(),
            params={"fields": fields},
            timeout=self.REQUEST_TIMEOUT,
        )
        if resp.status_code != 200:
            raise AssertionError(
                f"GET {sobject}/{record_id} failed: {resp.status_code} {resp.text}"
            )
        return resp.json()

    @keyword
    def query_field_value(self, sobject, record_id, field_name):
        """Query a single field value from a record.

        Args:
            sobject: SObject API name.
            record_id: Record Id.
            field_name: API name of the field to query.

        Returns:
            The field value as a string.
        """
        record = self.query_record_by_id(sobject, record_id, fields=field_name)
        value = record.get(field_name)
        return str(value) if value is not None else ""

    @keyword
    def get_order_status(self, order_id):
        """Get the Status field of an Order.

        Args:
            order_id: Order record Id.

        Returns:
            Order status string.
        """
        return self.query_field_value("Order", order_id, "Status")

    @keyword
    def get_asset_count_for_account(self, account_id):
        """Count Asset records linked to an Account.

        Args:
            account_id: Account record Id.

        Returns:
            Integer count of assets.
        """
        records = self.query_records(
            f"SELECT COUNT(Id) cnt FROM Asset WHERE AccountId = '{self._soql_escape(account_id)}'"
        )
        if records:
            return int(records[0].get("cnt", 0))
        return 0

    @keyword
    def find_account_by_name(self, account_name):
        """Find an Account record by Name.

        Args:
            account_name: Account name to search for.

        Returns:
            Account record Id, or raises if not found.
        """
        records = self.query_records(
            f"SELECT Id, Name FROM Account WHERE Name = '{self._soql_escape(account_name)}' LIMIT 1"
        )
        if not records:
            raise AssertionError(f"Account not found: {account_name}")
        return records[0]["Id"]

    @keyword
    def find_product_by_name(self, product_name):
        """Find a Product2 record by Name.

        Args:
            product_name: Product name to search for.

        Returns:
            Product2 record Id, or raises if not found.
        """
        records = self.query_records(
            f"SELECT Id, Name FROM Product2 WHERE Name = '{self._soql_escape(product_name)}' LIMIT 1"
        )
        if not records:
            raise AssertionError(f"Product2 not found: {product_name}")
        return records[0]["Id"]

    @keyword
    def find_pricebook_entry(self, product2_id, pricebook_name="Standard Price Book"):
        """Find a PricebookEntry for a product in a pricebook.

        Args:
            product2_id: Product2 Id.
            pricebook_name: Pricebook name (default: Standard Price Book).

        Returns:
            PricebookEntry Id, or raises if not found.
        """
        records = self.query_records(
            f"SELECT Id, UnitPrice FROM PricebookEntry "
            f"WHERE Product2Id = '{self._soql_escape(product2_id)}' "
            f"AND Pricebook2.Name = '{self._soql_escape(pricebook_name)}' "
            f"AND IsActive = true LIMIT 1"
        )
        if not records:
            raise AssertionError(
                f"PricebookEntry not found for Product2 {product2_id} "
                f"in pricebook '{pricebook_name}'"
            )
        return records[0]["Id"]

    # ── Record Deletion ──────────────────────────────────────────────

    @keyword
    def delete_record_by_id(self, sobject, record_id):
        """Delete a single record by Id.

        Args:
            sobject: SObject API name.
            record_id: Record Id.
        """
        self._ensure_authenticated()
        resp = requests.delete(
            self._sobject_url(sobject, record_id),
            headers=self._headers(),
            timeout=self.REQUEST_TIMEOUT,
        )
        if resp.status_code not in (200, 204):
            _logger.warning(
                "Failed to delete %s/%s: %s %s",
                sobject, record_id, resp.status_code, resp.text,
            )
        else:
            _logger.info("Deleted %s: %s", sobject, record_id)

    @keyword
    def cleanup_test_data(self):
        """Delete all records created during this test session.

        Deletes in reverse creation order (child records first).
        Errors are logged but do not fail the keyword.
        """
        self._ensure_authenticated()
        for sobject, record_id in reversed(self._created_record_ids):
            try:
                resp = requests.delete(
                    self._sobject_url(sobject, record_id),
                    headers=self._headers(),
                    timeout=self.REQUEST_TIMEOUT,
                )
                if resp.status_code in (200, 204):
                    _logger.info("Cleanup: deleted %s %s", sobject, record_id)
                else:
                    _logger.warning(
                        "Cleanup: failed to delete %s %s: %s",
                        sobject, record_id, resp.status_code,
                    )
            except Exception as e:
                _logger.warning(
                    "Cleanup: error deleting %s %s: %s", sobject, record_id, e
                )
        self._created_record_ids.clear()

    # ── Verification helpers ─────────────────────────────────────────

    @keyword
    def verify_field_value_via_api(self, sobject, record_id, field_name,
                                    expected_value):
        """Assert that a record field matches the expected value.

        Raises AssertionError if the value does not match (useful with
        ``Wait Until Keyword Succeeds`` for polling).

        Args:
            sobject: SObject API name.
            record_id: Record Id.
            field_name: API name of the field.
            expected_value: Expected value (compared as strings).
        """
        actual = self.query_field_value(sobject, record_id, field_name)
        if str(actual) != str(expected_value):
            raise AssertionError(
                f"{sobject}.{field_name} = '{actual}', "
                f"expected '{expected_value}'"
            )

    @keyword
    def verify_related_record_exists(self, soql):
        """Assert that a SOQL query returns at least one record.

        Raises AssertionError if no records found (useful with
        ``Wait Until Keyword Succeeds`` for polling).

        Args:
            soql: SOQL query that should return at least one record.
        """
        records = self.query_records(soql)
        if not records:
            raise AssertionError(f"No records found for: {soql}")
        return records[0].get("Id", records[0].get("id", ""))

    # ── Revenue Cloud actions ────────────────────────────────────────

    @staticmethod
    def _json_or_none(resp, empty):
        """Parse a response body, returning ``empty`` for a blank or non-JSON one
        (e.g. an HTML 502 page), so the caller reports the status and text instead
        of a JSONDecodeError."""
        if not resp.content:
            return empty
        try:
            return resp.json()
        except ValueError:
            return empty

    @keyword
    def reprice_quote_via_api(self, quote_id):
        """Force a full reprice of a Quote through Place Sales Transaction.

        Sends a header-only PATCH graph with ``pricingPref: Force`` (the 264 dev
        guide's "update a quote" shape). Tax runs as it does from the UI, so a
        successful reprice ends at CompletedWithTax where estimated tax is on, and
        at CompletedWithPricing on a default build, which has it off. Used once, to recover a quote
        the platform left in a failed CalculationStatus; the caller then waits for
        the status to settle again.

        Args:
            quote_id: Quote Id.

        Returns:
            The Place Sales Transaction response body.
        """
        self._validate_salesforce_id(quote_id)
        self._ensure_authenticated()
        payload = {
            "pricingPref": "Force",
            "configurationPref": {"configurationMethod": "Skip"},
            "graph": {
                "graphId": "e2eReprice",
                "records": [{
                    "referenceId": "refQuote",
                    "record": {"attributes": {"type": "Quote", "method": "PATCH",
                                              "id": quote_id}},
                }],
            },
        }
        resp = requests.post(
            f"{self._instance_url}/services/data/{self.API_VERSION}"
            "/connect/rev/sales-transaction/actions/place",
            headers=self._headers(),
            json=payload,
            timeout=self.REQUEST_TIMEOUT,
        )
        body = self._json_or_none(resp, {})
        if resp.status_code not in (200, 201, 202) or (
                isinstance(body, dict) and body.get("isSuccess") is False):
            raise AssertionError(
                f"Reprice of Quote {quote_id} failed: {resp.status_code} {resp.text[:500]}"
            )
        _logger.info("Repriced Quote %s: %s", quote_id, resp.text[:300])
        return body

    @keyword
    def assetize_order_via_api(self, order_id):
        """Request assetization of an activated Order directly.

        Calls the ``createOrUpdateAssetFromOrder`` standard invocable action (264
        dev guide, "Create or Update Asset From Order Action"), which needs the
        Assetize Order permission set (granted through the RLM_PSL permission set
        group). Used once, when activation produced no
        Assets; the caller keeps polling for them.

        Args:
            order_id: Order Id.

        Returns:
            The action's ``requestId``.
        """
        self._validate_salesforce_id(order_id)
        self._ensure_authenticated()
        resp = requests.post(
            f"{self._instance_url}/services/data/{self.API_VERSION}"
            "/actions/standard/createOrUpdateAssetFromOrder",
            headers=self._headers(),
            json={"inputs": [{"orderId": order_id}]},
            timeout=self.REQUEST_TIMEOUT,
        )
        body = self._json_or_none(resp, [])
        result = body[0] if isinstance(body, list) and body and isinstance(body[0], dict) else {}
        if resp.status_code != 200 or not result.get("isSuccess"):
            raise AssertionError(
                f"Assetization of Order {order_id} failed: {resp.status_code} {resp.text[:500]}"
            )
        request_id = (result.get("outputValues") or {}).get("requestId")
        _logger.info("Requested assetization of Order %s: %s", order_id, request_id)
        return request_id
