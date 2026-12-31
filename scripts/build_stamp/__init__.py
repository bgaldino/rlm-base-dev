"""Build stamp v2: structured provenance for an org, stored in ``RLM_Build_Info__mdt``.

``sf``-CLI only, no CumulusCI import (like ``skills/context-service/scripts``). Used by the CCI task
``stamp_git_commit``, the build harness and the skills; run it by hand with
``python -m scripts.build_stamp read|write`` (see ``__main__``).

Public API (all raise ``BuildStampError`` on failure unless noted)::

    collect_stamp(repo_root, target_org=None, *, flow="manual", custom=None, org_shape=None,
                  api_version=None, env=None, runner=None, now=None, offline=False,
                  http_get=None) -> BuildStamp
        git is read with ``git -C repo_root``; org identity/release, toolchain and run context
        (env: RLM_BUILD_RUN_ID, RLM_BUILD_SCENARIO, RLM_BUILD_STARTED_AT,
        RLM_BUILD_START_COMMIT, RLM_BUILD_START_DIRTY, GITHUB_*) are best-effort and left empty
        when unresolved (the release reads ``unknown``). ``custom`` is ``project.custom``; only boolean feature flags are collected.

    write_stamp(stamp, target_org, api_version, *, latest=True, record_name=None,
                runner=None) -> WriteResult
        Refuses a history name already in the org, then one deploy carries the history record
        ``B<yyyymmddHHMMSS>_<sha8>`` and, unless ``latest=False``, ``Latest``. Then reads each
        record back, its stored fields and its payload separately. ``result.verdict`` is
        match | mismatch | unverified; ``result.payload`` is the intended payload (JSON-ready).

    read_stamps(target_org, record_name="Latest", runner=None, check_org=True) -> list[BuildStamp]
        ``"all"`` lists every record, newest first. Parses v1 and v2 records.

    plan_write(stamp, latest=True, record_name=None) -> WriteResult   # no org call (dry run)

``BuildStamp.to_payload()`` / ``from_payload()`` / ``from_record(row)`` are in ``model``.
"""
from .collect import collect_stamp
from .model import SCHEMA_VERSION, BuildStamp, BuildStampError
from .record import history_name
from .org import plan_write, read_stamps, write_stamp

__all__ = [
    "SCHEMA_VERSION", "BuildStamp", "BuildStampError", "collect_stamp", "write_stamp",
    "read_stamps", "history_name", "plan_write",
]
