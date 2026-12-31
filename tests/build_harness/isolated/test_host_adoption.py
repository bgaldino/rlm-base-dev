from datetime import datetime
import sys
import types

import pytest

from scripts.build_harness.isolated.host_adoption import adopt_host_created_scratch


class FakeScratchOrgConfig:
    def __init__(self, config, name, keychain=None):
        self.config = config
        self.name = name
        self.keychain = keychain

    @property
    def created(self):
        return self.config.get("created")

    @property
    def scratch(self):
        return self.config.get("scratch")

    @property
    def org_id(self):
        return self.config.get("org_id")

    @property
    def username(self):
        return self.config.get("username")

    @property
    def sfdx_alias(self):
        return self.config.get("sfdx_alias")

    @property
    def config_file(self):
        return self.config.get("config_file")


class FakeKeychain:
    def __init__(self):
        self.orgs = {}

    def set_org(self, org):
        org.config["scratch"] = True
        self.orgs[org.name] = org

    def reload_org(self, name):
        return self.orgs[name]


def _install_cci(monkeypatch):
    package = types.ModuleType("cumulusci")
    package.__path__ = []
    core = types.ModuleType("cumulusci.core")
    core.__path__ = []
    config = types.ModuleType("cumulusci.core.config")
    config.ScratchOrgConfig = FakeScratchOrgConfig
    monkeypatch.setitem(sys.modules, "cumulusci", package)
    monkeypatch.setitem(sys.modules, "cumulusci.core", core)
    monkeypatch.setitem(sys.modules, "cumulusci.core.config", config)


def test_adopts_and_reads_back_worker_scratch_registration(monkeypatch):
    _install_cci(monkeypatch)
    keychain = FakeKeychain()
    org = adopt_host_created_scratch(
        types.SimpleNamespace(keychain=keychain),
        org_alias="worker-org",
        org_id="00D000000000001",
        username="worker@example.invalid",
        worker_sf_alias="worker-cli-alias",
        created_at="2026-12-28T12:30:00Z",
        days=7,
    )

    assert isinstance(org, FakeScratchOrgConfig)
    assert org.scratch is True
    assert org.created is True
    assert org.org_id == "00D000000000001"
    assert org.sfdx_alias == "worker-cli-alias"
    assert org.config["date_created"] == datetime(2026, 12, 28, 12, 30)
    assert org.config["days"] == 7
    assert org.config_file is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"days": 0},
        {"days": 31},
        {"days": True},
        {"created_at": "2026-12-28T12:30:00"},
        {"created_at": "2026-12-28T12:30:00+01:00"},
        {"org_id": ""},
    ],
)
def test_rejects_invalid_adoption_metadata(monkeypatch, overrides):
    _install_cci(monkeypatch)
    values = {
        "org_alias": "worker-org",
        "org_id": "00D000000000001",
        "username": "worker@example.invalid",
        "worker_sf_alias": "worker-cli-alias",
        "created_at": "2026-12-28T12:30:00Z",
        "days": 7,
    }
    values.update(overrides)

    with pytest.raises(ValueError):
        adopt_host_created_scratch(
            types.SimpleNamespace(keychain=FakeKeychain()), **values
        )


def test_rejects_wrong_readback(monkeypatch):
    _install_cci(monkeypatch)

    class WrongReadback(FakeKeychain):
        def reload_org(self, name):
            org = self.orgs[name]
            org.config["org_id"] = "different-id"
            return org

    with pytest.raises(ValueError, match="identity"):
        adopt_host_created_scratch(
            types.SimpleNamespace(keychain=WrongReadback()),
            org_alias="worker-org",
            org_id="00D000000000001",
            username="worker@example.invalid",
            worker_sf_alias="worker-cli-alias",
            created_at="2026-12-28T12:30:00Z",
            days=7,
        )
