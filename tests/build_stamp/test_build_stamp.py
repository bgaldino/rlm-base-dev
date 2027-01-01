#!/usr/bin/env python3
"""
Offline tests for scripts/build_stamp (stdlib unittest; PyYAML only for the v1 flags case).

    python tests/build_stamp/test_build_stamp.py

Every git and `sf` call goes through a fake runner (subprocess.run signature), so there is no
repository read, no org and no network. Fixtures under tests/fixtures/build_stamp/ are the
single source for the record formats: v1 (the exact shape the old task wrote) and v2.
"""
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))

from scripts import build_stamp as bs  # noqa: E402
from scripts.build_stamp import __main__ as cli, collect, org, record  # noqa: E402
from scripts.build_stamp.model import BuildStamp, BuildStampError, cut_text, normalize_datetime  # noqa: E402

FIX = REPO_ROOT / "tests" / "fixtures" / "build_stamp"
SCHEMA = json.loads((REPO_ROOT / "scripts" / "build_stamp" / "payload.schema.json").read_text(encoding="utf-8"))
FULL = "abc1234def5678abc1234def5678abc1234def56"
OTHER = "fff1234def5678abc1234def5678abc1234def56"
NOW = datetime(2026, 11, 19, 2, 30, 15, tzinfo=timezone.utc)
ORG_ID = "00DXX0000000001AAA"
HUB_ID = "00DXX0000000002AAA"


def fixture(name):
    return (FIX / name).read_text(encoding="utf-8")


def completed(cmd, stdout="", returncode=0, stderr=""):
    return subprocess.CompletedProcess(cmd, returncode, stdout=stdout, stderr=stderr)


# ---------------------------------------------------------------- schema check

def validate(instance, schema=SCHEMA, path="$"):
    """Validate with jsonschema when installed, else a minimal structural check."""
    try:
        import jsonschema
    except ImportError:
        return _minimal(instance, schema, path)
    jsonschema.validate(instance, schema)


def _minimal(inst, schema, path):
    if "const" in schema:
        assert inst == schema["const"], f"{path}: expected {schema['const']!r}"
    if "enum" in schema:
        assert inst in schema["enum"], f"{path}: {inst!r} not in enum"
    types = schema.get("type")
    if types:
        py = {"object": dict, "array": list, "string": str, "boolean": bool, "integer": int,
              "number": (int, float), "null": type(None)}
        allowed = tuple(t for n in ([types] if isinstance(types, str) else types)
                        for t in (py[n] if isinstance(py[n], tuple) else (py[n],)))
        assert isinstance(inst, allowed), f"{path}: {type(inst).__name__} not {types}"
    if isinstance(inst, dict):
        for req in schema.get("required", []):
            assert req in inst, f"{path}: missing {req}"
        for key, sub in (schema.get("properties") or {}).items():
            if key in inst:
                _minimal(inst[key], sub, f"{path}.{key}")
        extra = schema.get("additionalProperties")
        if isinstance(extra, dict):
            for key, val in inst.items():
                _minimal(val, extra, f"{path}.{key}")
    if isinstance(inst, list) and isinstance(schema.get("items"), dict):
        for i, val in enumerate(inst):
            _minimal(val, schema["items"], f"{path}[{i}]")
    if isinstance(inst, str) and "pattern" in schema:
        assert re.search(schema["pattern"], inst), f"{path}: {inst!r} !~ {schema['pattern']}"


# ---------------------------------------------------------------- fakes

class FakeRunner:
    """Answers git and sf from tables; records every call."""

    def __init__(self, git=None, sf=None, org_rows=None, deploy_stdout=None, deploy_returncode=0,
                 fields=None, rows_after_deploy=None):
        self.git = {
            ("rev-parse", "HEAD"): FULL,
            ("rev-parse", "--abbrev-ref", "HEAD"): "feature/x",
            ("status", "--porcelain", "-z"): "",
            ("diff", "HEAD", "--", ".", ":(exclude)unpackaged/post_ux"): "diff-bytes",
        }
        self.git.update(git or {})
        self.rows = list(org_rows or [])
        self.fields = fields if fields is not None else list(bs.model.V2_FIELDS)
        self.deploy_stdout = deploy_stdout or json.dumps({"status": 0, "result": {"success": True}})
        self.deploy_returncode = deploy_returncode
        self.rows_after_deploy = rows_after_deploy
        self.calls = []
        self.deployed = {}
        self.sf_extra = sf or {}

    def sf_calls(self):
        return [c for c, _ in self.calls if c[0] == "sf"]

    def git_calls(self):
        return [c for c, _ in self.calls if c[0] == "git"]

    def __call__(self, command, **kwargs):
        self.calls.append((list(command), kwargs))
        if command[0] == "git":
            assert command[1] == "-C", f"git must run with -C: {command}"
            key = tuple(command[3:])
            if key not in self.git:
                raise AssertionError(f"unexpected git call: {command}")
            if isinstance(self.git[key], BaseException):
                raise self.git[key]
            out = self.git[key]
            if isinstance(out, str):
                out += "" if key[0] == "status" else "\n"
                if kwargs.get("text") is False:
                    out = out.encode("utf-8")
            elif kwargs.get("text") is not False:
                out = out.decode("utf-8")  # text mode decodes, as subprocess does: bad bytes raise
            return completed(command, stdout=out)
        assert command[0] == "sf", command
        assert "--target-org" in command or command[1] == "--version" or command[1] == "plugins", command
        joined = " ".join(command)
        for needle, out in self.sf_extra.items():
            if needle in joined:
                return completed(command, stdout=out if isinstance(out, str) else json.dumps(out))
        if command[1:3] == ["org", "display"]:  # no instanceUrl: nothing may reach the network
            return completed(command, stdout=json.dumps({"status": 0, "result": {"id": ORG_ID}}))
        if command[1] == "--version":
            return completed(command, stdout="@salesforce/cli/2.140.6 darwin-arm64 node-v22.1.0\n")
        if command[1] == "plugins":
            # The real `sf plugins --json` prints a bare list, not the {"status", "result"} envelope.
            return completed(command, stdout=json.dumps(
                [{"name": "sfdmu", "version": "5.6.4"}, {"name": "x", "version": "1"}]))
        if command[1:4] == ["project", "deploy", "start"]:
            cwd = kwargs["cwd"]
            base = Path(cwd, "force-app", "main", "default", "customMetadata")
            self.deployed = {p.name: p.read_text(encoding="utf-8") for p in base.glob("*.xml")}
            self.deployed["sfdx-project.json"] = Path(cwd, "sfdx-project.json").read_text(encoding="utf-8")
            if self.rows_after_deploy is not None:
                self.rows = list(self.rows_after_deploy)
            return completed(command, stdout=self.deploy_stdout, returncode=self.deploy_returncode)
        if command[1:3] == ["sobject", "describe"]:
            return completed(command, stdout=json.dumps(
                {"status": 0, "result": {"fields": [{"name": f} for f in self.fields]}}))
        if command[1:3] == ["data", "query"]:
            soql = command[command.index("--query") + 1]
            if "FROM Organization" in soql:
                return completed(command, stdout=json.dumps({"status": 0, "result": {"records": [
                    {"Id": ORG_ID, "OrganizationType": "Developer Edition", "InstanceName": "CS1",
                     "IsSandbox": True}]}}))
            return completed(command, stdout=json.dumps(
                {"status": 0, "result": {"records": [dict(r, attributes={"type": "x"}) for r in self.rows]}}))
        raise AssertionError(f"unexpected sf call: {command}")


def row_from_record_xml(name):
    return record.parse_record_xml(fixture(name))


def make_stamp(**kw):
    base = dict(commit=FULL, branch="feature/x", dirty=False, flow="prepare_rlm_org",
                stamped_at="2026-11-19T02:30:15Z", started_at="2026-11-19T00:00:00Z")
    base.update(kw)
    return BuildStamp(**base)


# ---------------------------------------------------------------- tests

class Model(unittest.TestCase):
    def test_v1_decorated_org_definition_reads_as_the_bare_shape(self):
        row = dict(row_from_record_xml("v1_record.md-meta.xml"))
        self.assertEqual(BuildStamp.from_record(row).org_shape, "beta")

    def test_schema_version_constant(self):
        self.assertEqual(bs.SCHEMA_VERSION, 2)

    def test_payload_round_trip(self):
        payload = json.loads(fixture("v2_payload.json"))
        stamp = BuildStamp.from_payload(payload)
        self.assertEqual(stamp.to_payload(), payload)

    def test_fixture_payload_matches_schema(self):
        validate(json.loads(fixture("v2_payload.json")))

    def test_cut_text_and_datetime_helpers(self):
        self.assertEqual(cut_text("x" * 255), "x" * 255)
        self.assertEqual(cut_text("x" * 300), "x" * 254 + "\u2026")
        self.assertEqual(len(cut_text("x" * 300)), 255)
        for raw in ("2026-11-19T02:30:15Z", "2026-11-19T02:30:15.000+0000", "2026-11-19T04:30:15+02:00"):
            self.assertEqual(normalize_datetime(raw), "2026-11-19T02:30:15Z", raw)
        self.assertIsNone(normalize_datetime("garbage"))
        self.assertIsNone(normalize_datetime(None))

    def test_from_record_v2_xml_fixtures(self):
        for name, label in (("v2_latest.md-meta.xml", "Latest"),
                            ("v2_history.md-meta.xml", "B20261119023015_abc1234d")):
            stamp = BuildStamp.from_record(row_from_record_xml(name))
            self.assertEqual(stamp.record_name, label)
            self.assertEqual(stamp.source_schema, 2)
            self.assertEqual(stamp.commit, FULL)
            self.assertIs(stamp.dirty, True)
            self.assertEqual(stamp.flow, "prepare_rlm_org")
            self.assertEqual(stamp.org_release, "Summer '26")
            self.assertEqual(stamp.original_org_id, ORG_ID)
            self.assertEqual(stamp.flags["billing"], True)
            self.assertEqual(stamp.toolchain["sfdmu"], "5.6.4")
            self.assertEqual(stamp.git["dirty_count"], 2)
            self.assertEqual(stamp.notes, [])

    def test_from_record_soql_row_equals_xml_row(self):
        # What `sf data query --json` returns for the same record: typed JSON, long datetimes.
        xml_row = row_from_record_xml("v2_latest.md-meta.xml")
        soql_row = {
            "attributes": {"type": "RLM_Build_Info__mdt"}, "DeveloperName": "Latest", "MasterLabel": "Latest",
            "RLM_SchemaVersion__c": 2.0, "RLM_Commit__c": FULL, "RLM_Branch__c": "feature/x",
            "RLM_DirtyTree__c": True, "RLM_CCIFlow__c": "prepare_rlm_org", "RLM_OrgShape__c": "beta",
            "RLM_OrgRelease__c": "Summer '26", "RLM_OriginalOrgId__c": ORG_ID, "RLM_DevHubOrgId__c": HUB_ID,
            "RLM_StartedAt__c": "2026-11-19T00:00:00.000+0000", "RLM_StampedAt__c": "2026-11-19T02:30:15.000+0000",
            "RLM_Payload__c": xml_row["RLM_Payload__c"],
        }
        self.assertEqual(BuildStamp.from_record(soql_row).to_payload(),
                         BuildStamp.from_record(xml_row).to_payload())

    def test_from_record_v1_xml_fixture(self):
        stamp = BuildStamp.from_record(row_from_record_xml("v1_record.md-meta.xml"))
        self.assertEqual(stamp.source_schema, 1)
        self.assertEqual(stamp.commit, FULL)  # full SHA preferred over the short one
        self.assertEqual(stamp.branch, "feature/x")
        self.assertIs(stamp.dirty, False)
        self.assertEqual(stamp.flow, "prepare_rlm_org")
        self.assertEqual(stamp.org_shape, "beta")  # the decorated v1 string is reduced to the bare name
        self.assertEqual(stamp.stamped_at, "2026-11-19T02:30:15Z")
        self.assertEqual(stamp.flags, {"billing": True, "qb": False})
        self.assertIsNone(stamp.original_org_id)
        self.assertTrue(any("v1 record" in n for n in stamp.notes))

    def test_from_record_v1_soql_row_and_no_flags(self):
        stamp = BuildStamp.from_record({
            "DeveloperName": "Latest", "RLM_Commit_Hash__c": "abc1234", "RLM_Branch__c": "main",
            "RLM_Dirty_Tree__c": True, "RLM_Build_Timestamp__c": "2026-11-19T02:30:15.000+0000",
            "RLM_Feature_Flags__c": "none"})
        self.assertEqual(stamp.commit, "abc1234")
        self.assertEqual(stamp.flags, {})
        self.assertIs(stamp.dirty, True)
        self.assertEqual(stamp.stamped_at, "2026-11-19T02:30:15Z")

    def test_v2_ignores_stale_v1_fields_and_notes_them(self):
        row = row_from_record_xml("v2_latest.md-meta.xml")
        row.update({"RLM_Commit_Hash__c": "old1234", "RLM_Full_Commit_Hash__c": OTHER,
                    "RLM_Build_Timestamp__c": "2020-01-01T00:00:00Z"})
        stamp = BuildStamp.from_record(row)
        self.assertEqual(stamp.commit, FULL)
        self.assertEqual(stamp.stamped_at, "2026-11-19T02:30:15Z")
        self.assertEqual(len(stamp.notes), 1)
        self.assertIn("stale v1 fields", stamp.notes[0])

    def test_bad_payload_json_falls_back_to_scalars(self):
        row = row_from_record_xml("v2_latest.md-meta.xml")
        row["RLM_Payload__c"] = "{not json"
        stamp = BuildStamp.from_record(row)
        self.assertEqual(stamp.commit, FULL)
        self.assertTrue(any("not valid JSON" in n for n in stamp.notes))


class RecordXml(unittest.TestCase):
    def fixture_stamp(self):
        return BuildStamp.from_payload(json.loads(fixture("v2_payload.json")))

    def test_generated_xml_equals_fixtures(self):
        stamp = self.fixture_stamp()
        name = record.history_name(stamp)
        self.assertEqual(name, "B20261119023015_abc1234d")
        self.assertEqual(len(name), 24)
        recs, payload = record.build_records(stamp, [name, "Latest"])
        self.assertEqual(recs[name], fixture("v2_history.md-meta.xml"))
        self.assertEqual(recs["Latest"], fixture("v2_latest.md-meta.xml"))
        self.assertEqual(payload, json.loads(fixture("v2_payload.json")))

    def test_v2_field_names_are_exactly_the_contract(self):
        row = row_from_record_xml("v2_latest.md-meta.xml")
        self.assertEqual(set(row) - {"Label", "DeveloperName"}, set(bs.model.V2_FIELDS))
        for f in bs.model.V2_FIELDS:
            self.assertRegex(f, r"^RLM_[A-Z][A-Za-z0-9]*__c$")

    def test_values_are_escaped_by_elementtree_and_parse_back(self):
        stamp = make_stamp(branch="feat/a&b<c>", flow='flow "x" & y')
        recs, _ = record.build_records(stamp, ["Latest"])
        self.assertIn("feat/a&amp;b&lt;c&gt;", recs["Latest"])
        row = record.parse_record_xml(recs["Latest"])
        self.assertEqual(row["RLM_Branch__c"], "feat/a&b<c>")
        self.assertEqual(row["RLM_CCIFlow__c"], 'flow "x" & y')

    def test_empty_values_are_nil_and_read_back_as_none(self):
        recs, _ = record.build_records(make_stamp(started_at=None), ["Latest"])
        self.assertIn('xsi:nil="true"', recs["Latest"])
        row = record.parse_record_xml(recs["Latest"])
        self.assertIsNone(row["RLM_StartedAt__c"])
        self.assertIsNone(row["RLM_OrgRelease__c"])

    def test_long_branch_is_cut_in_the_field_but_whole_in_the_payload(self):
        branch = "feature/" + "x" * 400
        stamp = make_stamp(branch=branch)
        recs, payload = record.build_records(stamp, ["Latest"])
        row = record.parse_record_xml(recs["Latest"])
        self.assertEqual(len(row["RLM_Branch__c"]), 255)
        self.assertTrue(row["RLM_Branch__c"].endswith("\u2026"))
        self.assertEqual(json.loads(row["RLM_Payload__c"])["git"]["branch"], branch)
        self.assertEqual(payload["git"]["branch"], branch)
        # Reading returns the whole value from the payload; the cut field still reads back as a match.
        self.assertEqual(BuildStamp.from_record(row).branch, branch)
        self.assertEqual(org.compare_row(stamp, row)[0], "match")

    def test_oversized_payload_drops_sections_in_order_never_mid_json(self):
        stamp = make_stamp(
            toolchain={"python": "3.13", "pad": "t" * 3000},
            git={"dirty_paths": [f"path/{i}" + "p" * 100 for i in range(50)], "dirty_count": 50},
            flags={"a": True},
        )
        payload, text = record.fit_payload(stamp, max_len=20000)
        self.assertEqual(payload["truncated"], [])          # fits whole
        payload, text = record.fit_payload(stamp, max_len=6500)
        self.assertEqual(payload["truncated"], ["toolchain"])
        self.assertEqual(payload["toolchain"], {})
        payload, text = record.fit_payload(stamp, max_len=1000)
        self.assertEqual(payload["truncated"], ["toolchain", "git.dirty_paths"])
        self.assertNotIn("dirty_paths", payload["git"])
        self.assertEqual(payload["git"]["dirty_count"], 50)  # the count survives
        self.assertEqual(json.loads(text), payload)          # still whole JSON
        self.assertLessEqual(len(text), 1000)
        self.assertEqual(stamp.truncated, ["toolchain", "git.dirty_paths"])
        validate(payload)

    def test_payload_that_cannot_fit_raises(self):
        with self.assertRaises(BuildStampError):
            record.fit_payload(make_stamp(), max_len=50)

    def test_history_name_needs_a_timestamp(self):
        with self.assertRaises(BuildStampError):
            record.history_name(make_stamp(stamped_at=None))

    def test_project_files(self):
        recs, _ = record.build_records(make_stamp(), ["B20261119023015_abc1234d", "Latest"])
        with tempfile.TemporaryDirectory() as tmp:
            for version in ("v68.0", "70.0"):
                record.write_project(tmp, recs, version)
                self.assertEqual(json.loads(Path(tmp, "sfdx-project.json").read_text())["sourceApiVersion"],
                                 version.lstrip("v"))
            names = sorted(p.name for p in Path(tmp, record.CMDT_DIR).iterdir())
        self.assertEqual(names, ["RLM_Build_Info.B20261119023015_abc1234d.md-meta.xml",
                                 "RLM_Build_Info.Latest.md-meta.xml"])


class Hardening(unittest.TestCase):
    def test_a_clean_tree_never_lists_dirty_paths_as_dropped(self):
        stamp = make_stamp()
        stamp.git.pop("dirty_paths", None)
        stamp.flags = {f"flag_{i}": True for i in range(3000)}
        payload, _ = record.fit_payload(stamp, 20000)
        self.assertNotIn("git.dirty_paths", payload["truncated"])

    def test_text_cut_counts_utf16_units(self):
        text = "\U0001F600" * 200  # 400 UTF-16 units
        cut = cut_text(text, 255)
        self.assertLessEqual(bs.model.utf16_len(cut), 255)
        self.assertTrue(cut.endswith("\u2026"))

    def test_a_null_sf_result_is_not_a_crash(self):
        with mock.patch.object(org, "sf_json", return_value={"status": 0, "result": None}):
            self.assertIsNone(org.current_org_id("x"))


class Dirty(unittest.TestCase):
    def test_clean_and_dirty(self):
        self.assertEqual(collect.dirty_paths(""), [])
        self.assertEqual(collect.dirty_paths("?? scratch.txt\0"), ["scratch.txt"])
        self.assertEqual(collect.dirty_paths("M  tasks/x.py\0A  docs/new.md\0?? unpackaged/post_ux/x\0"),
                         ["tasks/x.py", "docs/new.md"])

    def test_only_build_output_is_clean(self):
        self.assertEqual(collect.dirty_paths(
            "M  unpackaged/post_ux/assembly_manifest.json\0 M unpackaged/post_ux/objects/Q.xml\0"
            "?? unpackaged/post_ux/layouts/\0"), [])

    def test_rename_across_build_output_boundary_counts_either_way(self):
        self.assertEqual(collect.dirty_paths("R  force-app/a.xml\0unpackaged/post_ux/a.xml\0"),
                         ["force-app/a.xml"])
        self.assertEqual(collect.dirty_paths("R  unpackaged/post_ux/a.xml\0force-app/a.xml\0"),
                         ["force-app/a.xml"])
        self.assertEqual(collect.dirty_paths("R  unpackaged/post_ux/b.xml\0unpackaged/post_ux/a.xml\0"), [])
        self.assertEqual(collect.dirty_paths("C  unpackaged/post_ux/b.xml\0force-app/a.xml\0"),
                         ["force-app/a.xml"])

    def test_first_entry_blank_index_column_and_spaces(self):
        self.assertEqual(collect.dirty_paths(" M unpackaged/post_ux/assembly_manifest.json\0"), [])
        self.assertEqual(collect.dirty_paths(" M tasks/x.py\0 M unpackaged/post_ux/a.json\0"), ["tasks/x.py"])
        self.assertEqual(collect.dirty_paths(" M unpackaged/post_ux/layouts/Account-RLM Account Layout.xml\0"), [])
        self.assertEqual(collect.dirty_paths("?? docs/a b.md\0"), ["docs/a b.md"])
        self.assertEqual(collect.dirty_paths("?? unpackaged/post_ux/a -> b.xml\0"), [])


class Flags(unittest.TestCase):
    def test_only_boolean_switches_can_reach_a_stamp(self):
        custom = {"billing": True, "qb": False, "count": 1, "permsets": ["A"], "nested": {"a": 1},
                  "api-key": "x", "session_id": "y", "Access.Token": "z", "client secret": "q",
                  "arbitrary_setting": "secret", "path": "datasets/example", "url": "https://h/x"}
        self.assertEqual(collect.flags_from_custom(custom), {"billing": True, "qb": False})

    def test_none_and_empty(self):
        self.assertEqual(collect.flags_from_custom(None), {})
        self.assertEqual(collect.flags_from_custom({"only_list": [1]}), {})


class Collect(unittest.TestCase):
    def collect(self, runner=None, env=None, **kw):
        runner = runner or FakeRunner()
        kw.setdefault("offline", True)
        return runner, collect.collect_stamp("/repo", "stamp@example.com", flow="prepare_rlm_org",
                                              runner=runner, env=env or {}, now=NOW, **kw)

    def test_git_is_read_with_dash_c_repo_root(self):
        runner, stamp = self.collect()
        self.assertEqual(stamp.commit, FULL)
        self.assertEqual(stamp.branch, "feature/x")
        self.assertIs(stamp.dirty, False)
        self.assertEqual(stamp.stamped_at, "2026-11-19T02:30:15Z")
        for call in runner.git_calls():
            self.assertEqual(call[:3], ["git", "-C", "/repo"])
        self.assertEqual(runner.sf_calls(), [], "offline must make no sf call")

    def test_dirty_details(self):
        runner = FakeRunner(git={("status", "--porcelain", "-z"):
                                 "M  tasks/x.py\0?? docs/a.md\0 M unpackaged/post_ux/z.json\0"})
        _, stamp = self.collect(runner)
        self.assertIs(stamp.dirty, True)
        self.assertEqual(stamp.git["dirty_paths"], ["tasks/x.py", "docs/a.md"])
        self.assertEqual(stamp.git["dirty_count"], 2)
        import hashlib
        self.assertEqual(stamp.git["diff_sha256"], hashlib.sha256(b"diff-bytes\n").hexdigest())

    def test_a_dirty_file_that_is_not_utf8_is_hashed_not_fatal(self):
        import hashlib
        runner = FakeRunner(git={("status", "--porcelain", "-z"): " M data.csv\0",
                                 ("diff", "HEAD", "--", ".", ":(exclude)unpackaged/post_ux"): b"caf\xe9\n"})
        _, stamp = self.collect(runner)
        self.assertEqual(stamp.git["diff_sha256"], hashlib.sha256(b"caf\xe9\n").hexdigest())

    def test_dirty_paths_capped_at_fifty_but_counted(self):
        entries = "".join(f"?? f{i}.txt\0" for i in range(60))
        runner = FakeRunner(git={("status", "--porcelain", "-z"): entries})
        _, stamp = self.collect(runner)
        self.assertEqual(stamp.git["dirty_count"], 60)
        self.assertEqual(len(stamp.git["dirty_paths"]), 50)

    def test_detached_head(self):
        runner = FakeRunner(git={("rev-parse", "--abbrev-ref", "HEAD"): "HEAD",
                                 ("describe", "--tags", "--exact-match", "HEAD"): "v264.1"})
        self.assertEqual(self.collect(runner)[1].branch, "v264.1")
        runner = FakeRunner(git={("rev-parse", "--abbrev-ref", "HEAD"): "HEAD"})
        # a non-zero git exit (as the real runner returns it) falls back to the short hash
        orig = runner.__call__

        def fail_describe(command, **kw):
            if "describe" in command:
                runner.calls.append((list(command), kw))
                return completed(command, returncode=128, stderr="no tag")
            return orig(command, **kw)
        self.assertEqual(self.collect(fail_describe)[1].branch, "detached@abc1234")

    def test_git_failure_is_an_error(self):
        def bad(command, **kw):
            return completed(command, returncode=128, stderr="fatal: not a git repository")
        with self.assertRaisesRegex(BuildStampError, "git command failed"):
            collect.collect_stamp("/repo", offline=True, runner=bad, env={}, now=NOW)

    def test_run_context_and_no_commit_drift(self):
        env = {"RLM_BUILD_RUN_ID": "run-1", "RLM_BUILD_SCENARIO": "ent-default",
               "RLM_BUILD_STARTED_AT": "2026-11-19T00:00:00Z", "RLM_BUILD_START_COMMIT": FULL,
               "RLM_BUILD_START_DIRTY": "false"}
        _, stamp = self.collect(env=env)
        self.assertEqual(stamp.run, {"run_id": "run-1", "scenario": "ent-default"})
        self.assertEqual(stamp.started_at, "2026-11-19T00:00:00Z")
        self.assertIs(stamp.git["commit_drift"], False)
        self.assertEqual(stamp.git["start_commit"], FULL)
        self.assertIs(stamp.git["dirty_at_start"], False)

    def test_commit_drift_records_both_commits(self):
        _, stamp = self.collect(env={"RLM_BUILD_START_COMMIT": OTHER, "RLM_BUILD_START_DIRTY": "1"})
        self.assertIs(stamp.git["commit_drift"], True)
        self.assertEqual(stamp.git["start_commit"], OTHER)
        self.assertEqual(stamp.commit, FULL)
        self.assertIs(stamp.git["dirty_at_start"], True)

    def test_github_run_url_only_when_all_parts_are_present(self):
        env = {"GITHUB_SERVER_URL": "https://github.com", "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "9"}
        self.assertEqual(self.collect(env=env)[1].run["github_run_url"], "https://github.com/o/r/actions/runs/9")
        env.pop("GITHUB_RUN_ID")
        self.assertNotIn("github_run_url", self.collect(env=env)[1].run)

    def test_no_run_context_when_env_is_empty(self):
        _, stamp = self.collect(env={})
        self.assertEqual(stamp.run, {})
        self.assertIsNone(stamp.started_at)
        self.assertNotIn("start_commit", stamp.git)

    def test_org_identity_resolves_dev_hub_id_and_never_stores_the_username(self):
        display = {"status": 0, "result": {
            "id": ORG_ID, "instanceUrl": "https://x.my.salesforce.com", "username": "stamp@example.com",
            "createdDate": "2026-11-19T00:01:00.000+0000", "expirationDate": "2026-11-26",
            "devHubId": "hub-user@example.com"}}
        hub = {"status": 0, "result": {"id": HUB_ID}}
        runner = FakeRunner(sf={"--target-org hub-user@example.com": hub,
                                "org display --target-org stamp@example.com": display})
        stamp = collect.collect_stamp(
            "/repo", "stamp@example.com", flow="f", runner=runner, env={}, now=NOW,
            http_get=lambda url: "<html>Summer '26 (264.0)</html>" if url.endswith("/releaseVersion.jsp") else "")
        self.assertEqual(stamp.original_org_id, ORG_ID)
        self.assertEqual(stamp.dev_hub_org_id, HUB_ID)
        self.assertEqual(stamp.org_release, "Summer '26")
        self.assertEqual(stamp.toolchain["sf"], "2.140.6")
        self.assertEqual(stamp.toolchain["sfdmu"], "5.6.4")
        self.assertEqual(stamp.org["org_type"], "Developer Edition")
        self.assertEqual(stamp.org["expires"], "2026-11-26")
        blob = json.dumps(stamp.to_payload())
        self.assertNotIn("hub-user@example.com", blob)
        self.assertNotIn("stamp@example.com", blob)
        self.assertNotIn("/repo", blob)
        # secrets stay off the command line
        for cmd in runner.sf_calls():
            self.assertNotIn("--access-token", cmd)
        validate(stamp.to_payload())

    def test_unresolvable_org_values_are_left_empty_not_failed(self):
        def failing_sf(command, **kw):
            if command[0] == "git":
                return FakeRunner()(command, **kw)
            return completed(command, stdout=json.dumps({"status": 1, "message": "no auth"}), returncode=1)
        stamp = collect.collect_stamp("/repo", "u@example.com", runner=failing_sf, env={}, now=NOW,
                                      http_get=lambda url: (_ for _ in ()).throw(OSError("offline")))
        self.assertIsNone(stamp.original_org_id)
        self.assertIsNone(stamp.dev_hub_org_id)
        self.assertEqual(stamp.org_release, "unknown")
        self.assertIn("org_display", stamp.org["unresolved"])
        validate(stamp.to_payload())

    def test_release_parsing(self):
        self.assertEqual(collect.parse_release("Winter \u201927 Patch 1"), "Winter '27")
        self.assertIsNone(collect.parse_release("nothing here"))
        page = "<html><pre>\nReleaseName=266.1\n</pre></html>"
        self.assertEqual(collect.parse_release(page), "266.1")

    def test_a_workspace_with_a_symlinked_dot_git_reads_the_real_checkout(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            real = os.path.join(tmp, "clone")
            work = os.path.join(tmp, "workspace")
            os.makedirs(os.path.join(real, ".git"))
            os.makedirs(work)
            os.symlink(os.path.join(real, ".git"), os.path.join(work, ".git"))
            self.assertEqual(os.path.realpath(collect.real_repo_root(work)), os.path.realpath(real))
            self.assertEqual(collect.real_repo_root(real), real)
        self.assertEqual(collect.resolve_org_release(None), "unknown")


class CompareRow(unittest.TestCase):
    """The read-back verdict for one stored row: its fields and its payload against the intent."""

    @staticmethod
    def row_for(stamp):
        recs, _ = record.build_records(stamp, ["Latest"])
        return record.parse_record_xml(recs["Latest"])

    def test_match_mismatch_unverified(self):
        want = make_stamp(started_at="2026-11-19T01:00:00Z")
        self.assertEqual(org.compare_row(want, self.row_for(want)), ("match", []))
        for other in (dict(commit=OTHER), dict(stamped_at="2026-11-19T02:30:16Z"), dict(dirty=True),
                      dict(started_at=None)):
            with self.subTest(other=other):
                stored = self.row_for(make_stamp(**dict(dict(started_at="2026-11-19T01:00:00Z"), **other)))
                self.assertEqual(org.compare_row(want, stored)[0], "mismatch")
        self.assertEqual(org.compare_row(want, dict(self.row_for(want), RLM_SchemaVersion__c="1"))[0], "mismatch")
        self.assertEqual(org.compare_row(make_stamp(commit=""), self.row_for(want))[0], "unverified")

    def test_a_corrupt_stored_payload_is_a_mismatch(self):
        want = make_stamp()
        verdict, diffs = org.compare_row(want, dict(self.row_for(want), RLM_Payload__c="{not json"))
        self.assertEqual(verdict, "mismatch")
        self.assertIn("payload: missing or not a JSON object", diffs)


class Org(unittest.TestCase):
    def test_deploy_wait_is_below_subprocess_timeout(self):
        self.assertLess(org.DEPLOY_WAIT_MINUTES * 60, org.DEPLOY_TIMEOUT_SECONDS)

    def test_write_deploys_history_and_latest_in_one_deploy_then_reads_back(self):
        stamp = make_stamp()
        name = record.history_name(stamp)
        recs, _ = record.build_records(stamp, [name, "Latest"])
        rows = [record.parse_record_xml(x) for x in recs.values()]
        runner = FakeRunner(rows_after_deploy=rows)
        result = org.write_stamp(stamp, "stamp@example.com", "68.0", runner=runner)
        self.assertEqual(result.verdict, "match")
        self.assertEqual(result.record_names, [name, "Latest"])
        self.assertEqual(set(result.rows), {name, "Latest"})
        deploys = [c for c in runner.sf_calls() if c[1:4] == ["project", "deploy", "start"]]
        self.assertEqual(len(deploys), 1)
        self.assertEqual(deploys[0], ["sf", "project", "deploy", "start", "--source-dir", "force-app",
                                      "--target-org", "stamp@example.com", "--ignore-conflicts",
                                      "--wait", "4", "--json"])
        self.assertEqual(sorted(k for k in runner.deployed if k.endswith(".xml")),
                         sorted([f"RLM_Build_Info.{name}.md-meta.xml", "RLM_Build_Info.Latest.md-meta.xml"]))
        self.assertEqual(json.loads(runner.deployed["sfdx-project.json"])["sourceApiVersion"], "68.0")
        query_cmds = [c for c in runner.sf_calls() if c[1:3] == ["data", "query"]]
        self.assertFalse([c for c in runner.sf_calls() if c[1:3] == ["sobject", "describe"]])
        self.assertTrue(any("WHERE DeveloperName IN" in c[c.index("--query") + 1] for c in query_cmds))
        for cmd in runner.sf_calls():
            self.assertIn("stamp@example.com", cmd)
            self.assertNotIn("--access-token", cmd)

    def test_query_total_size_must_match_the_records_listed(self):
        class Short(FakeRunner):
            def __call__(self, command, **kw):
                done = super().__call__(command, **kw)
                if command[1:3] == ["data", "query"] and "FROM Organization" not in command[command.index("--query") + 1]:
                    body = json.loads(done.stdout)
                    body["result"]["totalSize"] = 1
                    body["result"]["records"] = []
                    return completed(command, stdout=json.dumps(body))
                return done
        with self.assertRaises(BuildStampError):
            org.query_rows("u@example.com", Short())

    def test_status_zero_does_not_hide_a_failed_exit(self):
        result = completed(["sf"], stdout=json.dumps({"status": 0, "result": {}}), returncode=1)
        with self.assertRaises(BuildStampError):
            collect.sf_json(["org", "display"], lambda *a, **k: result)

    def test_named_read_ignores_a_malformed_neighbour(self):
        good = row_from_record_xml("v2_latest.md-meta.xml")
        bad = dict(good, DeveloperName="Other", RLM_SchemaVersion__c="1e999")
        stamps = org.read_stamps("u@example.com", "Latest", FakeRunner(org_rows=[good, bad]), check_org=False)
        self.assertEqual([s.record_name for s in stamps], ["Latest"])
        stamps = org.read_stamps("u@example.com", "all", FakeRunner(org_rows=[good, bad]), check_org=False)
        self.assertEqual(len(stamps), 2)  # an overflowing version is read as v1, not a crash

    def test_existing_history_name_is_refused_and_nothing_deploys(self):
        stamp = make_stamp()
        name = record.history_name(stamp)
        recs, _ = record.build_records(stamp, [name])
        runner = FakeRunner(org_rows=[record.parse_record_xml(recs[name])])
        with self.assertRaises(BuildStampError) as ctx:
            org.write_stamp(stamp, "u@example.com", "68.0", runner=runner)
        self.assertIn("append-only", str(ctx.exception))
        self.assertFalse([c for c in runner.sf_calls() if c[1:4] == ["project", "deploy", "start"]])

    def test_an_existing_name_in_other_casing_is_refused(self):
        stamp = make_stamp()
        name = record.history_name(stamp)
        runner = FakeRunner(org_rows=[{"DeveloperName": name.lower()}])
        with self.assertRaises(BuildStampError):
            org.write_stamp(stamp, "u@example.com", "68.0", runner=runner)
        self.assertFalse([c for c in runner.sf_calls() if c[1:4] == ["project", "deploy", "start"]])

    def test_record_name_override_may_not_be_latest_or_malformed(self):
        for bad in ("Latest", "latest", "LATEST", "x" * 41, "1abc", "a-b", "a__b", ""):
            with self.subTest(bad=bad):
                with self.assertRaises(BuildStampError):
                    org.plan_write(make_stamp(), record_name=bad)
        self.assertEqual(org.plan_write(make_stamp(), record_name="Manual_1").record_names[0], "Manual_1")

    def test_read_back_checks_scalars_and_payload_separately(self):
        stamp = make_stamp()
        name = record.history_name(stamp)
        recs, _ = record.build_records(stamp, [name, "Latest"])
        rows = [record.parse_record_xml(x) for x in recs.values()]
        # Scalar commit blanked: the payload alone must not make this a match.
        blank = [dict(r, RLM_Commit__c=None) for r in rows]
        v, d, _ = org.read_back(stamp, [name, "Latest"], "u@example.com", FakeRunner(org_rows=blank))
        self.assertEqual(v, "mismatch")
        self.assertTrue(any("RLM_Commit__c" in x for x in d))
        # Payload blanked: the scalars alone must not make this a match.
        nopayload = [dict(r, RLM_Payload__c=None) for r in rows]
        v, d, _ = org.read_back(stamp, [name, "Latest"], "u@example.com", FakeRunner(org_rows=nopayload))
        self.assertEqual(v, "mismatch")
        self.assertTrue(any("payload" in x for x in d))
        v, _, _ = org.read_back(stamp, [name, "Latest"], "u@example.com", FakeRunner(org_rows=rows))
        self.assertEqual(v, "match")

    def test_payload_read_back_is_exact_type_sensitive_and_does_not_echo_values(self):
        stamp = make_stamp(flags={"count": 1, "enabled": True}, run={"run_id": "run-123"})
        name = record.history_name(stamp)
        recs, _ = record.build_records(stamp, [name])
        row = record.parse_record_xml(recs[name])
        for change in ("scalar type", "run id", "schema version"):
            with self.subTest(change=change):
                payload = json.loads(row["RLM_Payload__c"])
                if change == "scalar type":
                    payload["flags"]["count"] = True  # Equal to 1 in Python, distinct in JSON.
                elif change == "run id":
                    payload["run"]["run_id"] = "private-run-value"
                else:
                    payload.pop("schema_version")
                verdict, diffs = org.compare_row(stamp, dict(row, RLM_Payload__c=json.dumps(payload)))
                self.assertEqual(verdict, "mismatch")
                self.assertTrue(any("payload: stored JSON differs" in d for d in diffs))
                self.assertNotIn("private-run-value", " ".join(diffs))

    def test_failed_collision_precheck_fails_closed_without_describe(self):
        runner = FakeRunner(sf={"data query": {"status": 1, "message": "query failed"}})
        with self.assertRaisesRegex(BuildStampError, "could not verify history record name"):
            org.write_stamp(make_stamp(), "u@example.com", "68.0", runner=runner)
        self.assertFalse([c for c in runner.sf_calls() if c[1:3] == ["sobject", "describe"]])
        self.assertFalse([c for c in runner.sf_calls() if c[1:4] == ["project", "deploy", "start"]])

    def test_unexpected_response_shapes_are_errors_not_tracebacks(self):
        for out in ({"status": 0, "result": None}, {"status": 0, "result": {"records": None}}, [1, 2]):
            with self.subTest(out=out):
                runner = FakeRunner(sf={"data query": out})
                with self.assertRaises(BuildStampError):
                    org.read_stamps("u@example.com", "all", runner=runner, check_org=False)
        row = dict(row_from_record_xml("v2_latest.md-meta.xml"), RLM_Payload__c='{"git": 5, "flags": 3, "run": "x"}')
        self.assertEqual(BuildStamp.from_record(row).flags, {})

    def test_history_only_leaves_latest_alone(self):
        stamp = make_stamp()
        name = record.history_name(stamp)
        recs, _ = record.build_records(stamp, [name])
        runner = FakeRunner(rows_after_deploy=[record.parse_record_xml(recs[name])])
        result = org.write_stamp(stamp, "u@example.com", "68.0", latest=False, runner=runner)
        self.assertEqual(result.record_names, [name])
        self.assertNotIn("RLM_Build_Info.Latest.md-meta.xml", runner.deployed)
        self.assertEqual(result.verdict, "match")  # Latest is not read back either

    def test_read_back_mismatch_and_missing_record(self):
        stamp = make_stamp()
        name = record.history_name(stamp)
        stale = make_stamp(commit=OTHER)
        recs, _ = record.build_records(stale, [name])
        runner = FakeRunner(rows_after_deploy=[record.parse_record_xml(recs[name])])
        result = org.write_stamp(stamp, "u@example.com", "68.0", runner=runner)
        self.assertEqual(result.verdict, "mismatch")
        self.assertTrue(any("Latest: record not found" in d for d in result.diffs))
        self.assertTrue(any(d.startswith(f"{name}: RLM_Commit__c") for d in result.diffs))

    def test_query_failure_after_deploy_is_unverified(self):
        backing = FakeRunner()

        def fail_readback(command, **kwargs):
            if command[1:3] == ["data", "query"] and backing.deployed:
                return completed(command, stdout=json.dumps({"status": 1, "message": "boom"}), returncode=1)
            return backing(command, **kwargs)

        result = org.write_stamp(make_stamp(), "u@example.com", "68.0", runner=fail_readback)
        self.assertEqual(result.verdict, "unverified")
        self.assertEqual(result.rows, {})
        self.assertTrue(result.deployed)

    def test_deploy_failures_raise(self):
        bad = json.dumps({"status": 0, "result": {"success": False, "details": {"componentFailures": {
            "fullName": "RLM_Build_Info.Latest", "problem": "Field RLM_Branch__c does not exist"}}}})
        with self.assertRaisesRegex(BuildStampError, r"Deploy failed: Component failures:\n  RLM_Build_Info\.Latest"):
            org.write_stamp(make_stamp(), "u@example.com", "68.0", runner=FakeRunner(deploy_stdout=bad))
        auth = json.dumps({"status": 1, "message": "INVALID_SESSION_ID"})
        with self.assertRaisesRegex(BuildStampError, "Deploy failed: INVALID_SESSION_ID"):
            org.write_stamp(make_stamp(), "u@example.com", "68.0",
                            runner=FakeRunner(deploy_stdout=auth, deploy_returncode=1))
        with self.assertRaisesRegex(BuildStampError, "invalid JSON"):
            org.write_stamp(make_stamp(), "u@example.com", "68.0",
                            runner=FakeRunner(deploy_stdout="nope", deploy_returncode=2))
        with self.assertRaisesRegex(BuildStampError, "Deploy failed: command failed"):
            org.write_stamp(make_stamp(), "u@example.com", "68.0", runner=FakeRunner(
                deploy_stdout=json.dumps({"message": "command failed"}), deploy_returncode=1))
        done_false = json.dumps({"status": 0, "result": {"success": True, "done": False}})
        with self.assertRaisesRegex(BuildStampError, "did not finish"):
            org.write_stamp(make_stamp(), "u@example.com", "68.0", runner=FakeRunner(deploy_stdout=done_false))

    def test_sf_missing_and_timeout(self):
        def missing(command, **kw):
            raise FileNotFoundError("sf")
        with self.assertRaisesRegex(BuildStampError, "sf not found"):
            org.write_stamp(make_stamp(), "u@example.com", "68.0", runner=missing)

        def slow(command, **kw):
            raise subprocess.TimeoutExpired(command, 300)
        with self.assertRaisesRegex(BuildStampError, "timed out"):
            org.write_stamp(make_stamp(), "u@example.com", "68.0", runner=slow)

    def test_temp_project_is_removed(self):
        runner = FakeRunner()
        org.write_stamp(make_stamp(), "u@example.com", "68.0", runner=runner)
        cwd = [k["cwd"] for c, k in runner.calls if "deploy" in c][0]
        self.assertFalse(os.path.exists(cwd))

    def test_read_stamps_orders_newest_first_and_flags_copies(self):
        old = make_stamp(stamped_at="2026-11-18T01:00:00Z", flow="prepare_ux", original_org_id=ORG_ID)
        new = make_stamp(stamped_at="2026-11-19T01:00:00Z", original_org_id="00DYY0000000009AAA")
        rows = []
        for s, n in ((old, "B20261118010000_abc1234d"), (new, "B20261119010000_abc1234d"), (new, "Latest")):
            recs, _ = record.build_records(s, [n])
            rows.append(record.parse_record_xml(recs[n]))
        runner = FakeRunner(org_rows=rows)
        stamps = org.read_stamps("u@example.com", "all", runner=runner)
        self.assertEqual([s.stamped_at for s in stamps],
                         ["2026-11-19T01:00:00Z", "2026-11-19T01:00:00Z", "2026-11-18T01:00:00Z"])
        self.assertEqual(stamps[0].record_name, "Latest")  # tie broken by name, descending
        self.assertEqual(stamps[-1].notes, [])             # same org id as the current org
        self.assertEqual(stamps[0].notes, ["snapshot/copy of build 00DYY0000000009AAA"])
        latest = org.read_stamps("u@example.com", runner=runner)
        self.assertEqual([s.record_name for s in latest], ["Latest"])
        with self.assertRaisesRegex(BuildStampError, "no RLM_Build_Info__mdt record named 'nope'"):
            org.read_stamps("u@example.com", "nope", runner=runner)

    def test_query_selects_only_the_fields_the_org_has(self):
        v1_only = list(bs.model.V1_FIELDS)
        runner = FakeRunner(fields=v1_only, org_rows=[row_from_record_xml("v1_record.md-meta.xml")])
        stamps = org.read_stamps("u@example.com", runner=runner, check_org=False)
        soql = [c[c.index("--query") + 1] for c in runner.sf_calls() if "RLM_Build_Info__mdt" in " ".join(c)
                and "data" in c][0]
        self.assertIn("RLM_Commit_Hash__c", soql)
        self.assertNotIn("RLM_Payload__c", soql)
        self.assertEqual(stamps[0].source_schema, 1)
        self.assertEqual(stamps[0].commit, FULL)

    def test_extract_deploy_error_shapes(self):
        ex = org.extract_deploy_error
        self.assertEqual(ex({"message": "top", "result": {"errorMessage": "inner"}}), "top")
        failures = [{"fullName": f"C{i}", "problem": f"p{i}"} for i in range(7)]
        msg = ex({"result": {"details": {"componentFailures": failures}}})
        self.assertEqual(len(msg.splitlines()), 6)
        self.assertNotIn("C5", msg)
        self.assertEqual(ex({"result": {"errorMessage": "em", "message": "m"}}), "em")
        self.assertTrue(ex({"status": 1, "result": None}).startswith("Unknown error. Full response:\n"))


class Cli(unittest.TestCase):
    def run_cli(self, argv, runner=None, cwd=None):
        out, err = io.StringIO(), io.StringIO()
        patches = [mock.patch.object(collect.subprocess, "run", runner or FakeRunner())]
        with patches[0], redirect_stdout(out), mock.patch("sys.stderr", err):
            code = cli.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_dry_run_makes_no_sf_call_and_prints_payload_and_xml(self):
        runner = FakeRunner()
        code, out, _ = self.run_cli(["write", "--target-org", "u@example.com", "--flow", "manual",
                                     "--dry-run", "--api-version", "68.0"], runner)
        self.assertEqual(code, 0)
        self.assertEqual(runner.sf_calls(), [])
        self.assertIn('"schema_version": 2', out)
        self.assertIn("--- Latest.md-meta.xml ---", out)
        self.assertRegex(out, r"--- B\d{14}_abc1234d\.md-meta\.xml ---")

    def test_dry_run_out_file_validates_against_the_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "stamp.json")
            code, _, _ = self.run_cli(["write", "--target-org", "u@example.com", "--dry-run",
                                       "--out", target, "--history-only"])
            self.assertEqual(code, 0)
            validate(json.loads(Path(target).read_text()))

    def test_write_exit_codes(self):
        argv = ["write", "--target-org", "u@example.com", "--flow", "f", "--api-version", "68.0"]
        # 1: deploy failed
        code, _, err = self.run_cli(argv, FakeRunner(
            deploy_stdout=json.dumps({"status": 1, "message": "nope"}), deploy_returncode=1))
        self.assertEqual(code, 1)
        self.assertIn("Deploy failed: nope", err)
        # 2: written, read-back could not run; 1 under --strict
        backing = FakeRunner()

        def fail_readback(command, **kwargs):
            if command[1:3] == ["data", "query"] and backing.deployed:
                return completed(command, stdout=json.dumps({"status": 1, "message": "boom"}), returncode=1)
            return backing(command, **kwargs)

        unverified = fail_readback
        self.assertEqual(self.run_cli(argv, unverified)[0], 2)
        backing = FakeRunner()
        unverified = fail_readback
        self.assertEqual(self.run_cli(argv + ["--strict"], unverified)[0], 1)
        # 1: read-back mismatch (org holds nothing)
        self.assertEqual(self.run_cli(argv, FakeRunner(org_rows=[]))[0], 1)

    def test_write_exit_zero_when_read_back_matches(self):
        # Capture what was deployed, then serve exactly that back as the org's rows.
        runner = FakeRunner()
        orig = runner.__call__

        def echo(command, **kw):
            res = orig(command, **kw)
            if command[1:4] == ["project", "deploy", "start"]:
                runner.rows = [record.parse_record_xml(x) for k, x in runner.deployed.items() if k.endswith(".xml")]
            return res
        code, out, _ = self.run_cli(["write", "--target-org", "u@example.com", "--api-version", "68.0"], echo)
        self.assertEqual(code, 0)
        self.assertIn("read-back: match", out)

    def test_read_json_object_and_all(self):
        recs, _ = record.build_records(make_stamp(flags={"pde": True}), ["B20261119023015_abc1234d", "Latest"])
        rows = [record.parse_record_xml(x) for x in recs.values()]
        code, out, _ = self.run_cli(["read", "--target-org", "u@example.com", "--json"], FakeRunner(org_rows=rows))
        self.assertEqual(code, 0)
        obj = json.loads(out)
        self.assertIs(obj["flags"]["pde"], True)
        self.assertEqual(obj["record_name"], "Latest")
        code, out, _ = self.run_cli(["read", "--target-org", "u@example.com", "--json", "--record", "all"],
                                    FakeRunner(org_rows=rows))
        self.assertEqual(len(json.loads(out)), 2)

    def test_read_table_on_a_v1_org(self):
        runner = FakeRunner(fields=list(bs.model.V1_FIELDS),
                            org_rows=[row_from_record_xml("v1_record.md-meta.xml")])
        code, out, _ = self.run_cli(["read", "--target-org", "u@example.com"], runner)
        self.assertEqual(code, 0)
        self.assertIn("v1", out)
        self.assertIn("prepare_rlm_org", out)
        self.assertIn("billing", out)

    def test_read_missing_record_exits_1(self):
        code, _, err = self.run_cli(["read", "--target-org", "u@example.com"], FakeRunner(org_rows=[]))
        self.assertEqual(code, 1)
        self.assertIn("no RLM_Build_Info__mdt record named 'Latest'", err)


class Hygiene(unittest.TestCase):
    def test_modules_import_no_cumulusci_and_use_no_access_token(self):
        for path in (REPO_ROOT / "scripts" / "build_stamp").glob("*.py"):
            text = path.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"^\s*(import|from)\s+cumulusci", text, re.M), path.name)
            self.assertNotIn("--access-token", text, path.name)
            self.assertNotIn(".access_token", text, path.name)

    def test_public_api_is_exported(self):
        for name in ("collect_stamp", "plan_write", "write_stamp", "read_stamps", "BuildStamp", "SCHEMA_VERSION"):
            self.assertTrue(hasattr(bs, name), name)


if __name__ == "__main__":
    unittest.main()
