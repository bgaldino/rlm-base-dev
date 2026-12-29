from scripts.txn_data_harness import discovery


class _Client:
    def __init__(self):
        self.queries = []

    def query(self, soql):
        self.queries.append(soql)
        if "FROM Account" in soql:
            return [{"Id": "001A", "Name": "Apex Dynamics"}]
        return []


def test_unbounded_account_pool_does_not_add_implicit_limit(monkeypatch):
    client = _Client()
    monkeypatch.setattr(discovery, "_query_id_batches", lambda *_: [])
    monkeypatch.setattr(discovery, "_resolve_default_contact_id", lambda *_: {})
    monkeypatch.setattr(discovery, "_account_currency_map", lambda *_: {})
    monkeypatch.setattr(discovery, "_resolve_account_addresses", lambda *_: {})
    accounts = discovery.discover_any_accounts(client, limit=None)
    assert [account.name for account in accounts] == ["Apex Dynamics"]
    assert client.queries[0] == "SELECT Id, Name FROM Account ORDER BY Name, Id"


def test_account_pool_name_allowlist_is_scoped_and_escaped(monkeypatch):
    client = _Client()
    monkeypatch.setattr(discovery, "_query_id_batches", lambda *_: [])
    monkeypatch.setattr(discovery, "_resolve_default_contact_id", lambda *_: {})
    monkeypatch.setattr(discovery, "_account_currency_map", lambda *_: {})
    monkeypatch.setattr(discovery, "_resolve_account_addresses", lambda *_: {})
    discovery.discover_any_accounts(client, limit=None, account_names=["Apex Dynamics", "O'Brian"])
    assert client.queries[0] == (
        "SELECT Id, Name FROM Account WHERE Name IN ('Apex Dynamics', 'O\\'Brian') ORDER BY Name, Id"
    )
