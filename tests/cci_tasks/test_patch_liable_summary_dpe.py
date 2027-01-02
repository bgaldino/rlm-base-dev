"""patch_liable_summary_dpe: patch, skip and restore paths against a scripted `sf` (todo 047)."""
import logging
import os
import subprocess
import sys
import types
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent.parent
# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.path.insert(0, str(REPO))

# Import repo `tasks.*` modules before cumulusci (see rlm_manage_flows).
import tasks.rlm_patch_liable_summary_dpe as mod  # noqa: E402

USER = "user@example.test"


def definition(expression=mod.STOCK, status="Active"):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<BatchCalcJobDefinition>\n'
        f"    <status>{status}</status>\n"
        f"    <transforms><expressionFields><expression>{expression}</expression></expressionFields></transforms>\n"
        "</BatchCalcJobDefinition>\n"
    )


class FakeOrg:
    """Plays `sf project retrieve/deploy` against one stored definition.

    deploy_fail: the 1-based deploy calls that fail (the org keeps its definition).
    """

    def __init__(self, text, deploy_fail=(), present=True, retrieve_fail=()):
        self.text = text
        self.present = present
        self.deploy_fail = set(deploy_fail)
        self.retrieve_fail, self.retrieves = set(retrieve_fail), 0  # 1-based, as deploy_fail
        self.deploys = []  # the definition text each deploy sent
        self.argvs = []

    def run(self, argv, **_kw):
        self.argvs.append(argv)
        if argv[1:3] == ["project", "retrieve"]:
            self.retrieves += 1
            if self.retrieves in self.retrieve_fail:
                return subprocess.CompletedProcess(argv, 1, '{"message": "retrieve refused"}', "")
            target = Path(argv[argv.index("--target-metadata-dir") + 1])
            if self.present:
                bundle = target / "unpackaged" / "unpackaged"
                (bundle / "batchCalcJobDefinitions").mkdir(parents=True)
                (bundle / "package.xml").write_text("<Package/>")
                mod.PatchLiableSummaryDpe._definition_file(bundle).write_text(self.text)
            return subprocess.CompletedProcess(argv, 0, "{}", "")
        if argv[1:3] == ["project", "deploy"]:
            bundle = Path(argv[argv.index("--metadata-dir") + 1])
            sent = mod.PatchLiableSummaryDpe._definition_file(bundle).read_text()
            self.deploys.append(sent)
            if len(self.deploys) in self.deploy_fail:
                return subprocess.CompletedProcess(argv, 1, '{"message": "deploy refused"}', "")
            # Like the org: an active definition cannot be edited, only deactivated.
            if "<status>Active</status>" in self.text and sent.replace("Inactive", "Active") != self.text:
                return subprocess.CompletedProcess(argv, 1, '{"message": "You can\'t edit an active DPE"}', "")
            self.text = sent
            return subprocess.CompletedProcess(argv, 0, "{}", "")
        raise AssertionError(f"unexpected sf call {argv}")


class Capture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.messages = []

    def emit(self, record):
        self.messages.append((record.levelname, record.getMessage()))


def run(org, options=None, username=USER):
    task = mod.PatchLiableSummaryDpe.__new__(mod.PatchLiableSummaryDpe)
    task.org_config = types.SimpleNamespace(username=username, access_token="00Dxx0000000001!TOKEN")
    task.options = options or {}
    task.logger = logging.getLogger(f"t{id(task)}")
    task.logger.setLevel(logging.INFO)
    capture = Capture()
    task.logger.addHandler(capture)
    error = None
    with mock.patch.object(subprocess, "run", side_effect=org.run):
        try:
            task._run_task()
        except Exception as exc:  # noqa: BLE001
            error = exc
    return error, capture.messages


def test_active_stock_definition_is_deactivated_patched_and_reactivated():
    org = FakeOrg(definition())
    error, _ = run(org)
    assert error is None, error
    assert len(org.deploys) == 2
    assert "<status>Inactive</status>" in org.deploys[0] and mod.STOCK in org.deploys[0]
    assert "<status>Active</status>" in org.deploys[1] and mod.PATCHED in org.deploys[1]
    assert org.text == definition(mod.PATCHED)
    assert all(argv[argv.index("--target-org") + 1] == USER for argv in org.argvs)


def test_inactive_stock_definition_is_patched_and_activated_in_one_deploy():
    # What a run whose patch and restore both failed leaves behind: a rerun must repair it.
    org = FakeOrg(definition(status="Inactive"))
    error, _ = run(org)
    assert error is None, error
    assert org.deploys == [definition(mod.PATCHED)]


def test_patched_but_inactive_definition_is_activated():
    # What a run whose patch landed but whose activation did not leaves behind.
    org = FakeOrg(definition(mod.PATCHED, "Inactive"))
    error, messages = run(org)
    assert error is None, error
    assert org.deploys == [definition(mod.PATCHED)]
    assert not any("already" in m for _, m in messages)


def test_rerun_after_a_failed_restore_ends_patched_and_active():
    org = FakeOrg(definition(), deploy_fail={2, 3})
    assert run(org)[0] is not None
    org.deploy_fail = set()
    error, _ = run(org)
    assert error is None, error
    assert org.text == definition(mod.PATCHED)


def test_failed_deactivate_raises_without_a_restore():
    org = FakeOrg(definition(), deploy_fail={1})
    error, _ = run(org)
    assert isinstance(error, mod.CommandException) and "deactivate deploy failed" in str(error)
    assert len(org.deploys) == 1 and org.text == definition()


def test_already_patched_deploys_nothing():
    org = FakeOrg(definition(mod.PATCHED))
    error, messages = run(org)
    assert error is None and org.deploys == []
    assert any("already" in m for _, m in messages)


def test_changed_expression_warns_and_deploys_nothing():
    org = FakeOrg(definition("{OverageUnits} * {NetUnitRate}"))
    error, messages = run(org)
    assert error is None and org.deploys == []
    assert any(level == "WARNING" and "todo 047" in m for level, m in messages)


def test_missing_definition_warns_and_deploys_nothing():
    org = FakeOrg(definition(), present=False)
    error, messages = run(org)
    assert error is None and org.deploys == []
    assert any(level == "WARNING" and "not on this org" in m for level, m in messages)


def test_dry_run_deploys_nothing():
    org = FakeOrg(definition())
    error, messages = run(org, {"dry_run": "true"})
    assert error is None and org.deploys == []
    assert any("dry run" in m for _, m in messages)


def test_a_failing_retrieve_raises_and_deploys_nothing():
    org = FakeOrg(definition(), retrieve_fail={1})
    error, messages = run(org)
    assert isinstance(error, mod.CommandException) and "retrieve refused" in str(error), error
    assert org.deploys == [] and org.text == definition() and not any("not on this org" in m for _, m in messages)


def test_a_failing_retrieve_after_the_patch_raises():
    org = FakeOrg(definition(), retrieve_fail={2})
    error, _ = run(org)
    assert isinstance(error, mod.CommandException) and "retrieve refused" in str(error), error
    assert org.text == definition(mod.PATCHED)


def test_failed_patch_restores_the_active_stock_definition_and_raises():
    org = FakeOrg(definition(), deploy_fail={2})
    error, _ = run(org)
    assert isinstance(error, mod.CommandException) and "patch deploy failed" in str(error)
    assert org.deploys[-1] == definition()  # the restore sent the original, active
    assert org.text == definition()


def test_failed_restore_says_the_definition_is_left_inactive():
    org = FakeOrg(definition(), deploy_fail={2, 3})
    error, messages = run(org)
    assert isinstance(error, mod.CommandException)
    assert any(level == "ERROR" and "INACTIVE" in m for level, m in messages)


def test_readback_without_the_patch_fails():
    org = FakeOrg(definition())
    real = org.run

    def drop_patch(argv, **kw):
        result = real(argv, **kw)
        if argv[1:3] == ["project", "deploy"] and len(org.deploys) == 2:
            org.text = definition()  # the deploy reported success but the org kept the stock expression
        return result

    org.run = drop_patch
    error, _ = run(org)
    assert isinstance(error, mod.CommandException) and "read back" in str(error) and "Inactive" in str(error)


def test_readback_still_inactive_fails():
    org = FakeOrg(definition())
    real = org.run

    def keep_inactive(argv, **kw):
        result = real(argv, **kw)
        if argv[1:3] == ["project", "deploy"] and len(org.deploys) == 2:
            org.text = definition(mod.PATCHED, "Inactive")  # the patch landed, the activation did not
        return result

    org.run = keep_inactive
    error, _ = run(org)
    assert isinstance(error, mod.CommandException) and "Inactive" in str(error)


def test_missing_username_is_refused_before_any_sf_call():
    org = FakeOrg(definition())
    error, _ = run(org, username=None)
    assert isinstance(error, mod.TaskOptionsError) and org.argvs == []


def test_bad_dry_run_value_is_refused_before_any_sf_call():
    org = FakeOrg(definition())
    error, _ = run(org, {"dry_run": "maybe"})
    assert isinstance(error, mod.TaskOptionsError) and org.argvs == []


from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

if __name__ == "__main__":
    sys.exit(Harness("patch liable summary dpe").run_tests(globals()))
