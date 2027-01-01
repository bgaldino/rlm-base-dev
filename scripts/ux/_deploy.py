"""Deploy assembled UX metadata with ``sf project deploy start``.

The target is an sf CLI alias or username (``--target-org``), never a CCI
alias and never an access token. The CCI wrapper passes
``org_config.username``.
"""
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from scripts.ux._context import UxError, UxOptionError
from scripts.ux._sf import cli_error, run_sf_json

#: Minutes sf waits for the deploy to finish. The subprocess timeout adds a
#: grace minute, so sf always reports the outcome before it is killed.
DEPLOY_WAIT_MINUTES = 30


def deploy(
    output_path: Path,
    target_org: str,
    logger: Optional[logging.Logger] = None,
    wait_minutes: int = DEPLOY_WAIT_MINUTES,
    cwd: Optional[Path] = None,
    source_paths: Optional[List[Path]] = None,
) -> Dict[str, Any]:
    """Deploy ``output_path`` to ``target_org``; return the sf ``result`` payload.

    ``source_paths`` limits the deploy to those files under ``output_path``
    (a filtered assembly), instead of everything in it.

    ``cwd`` is the sf project root (the directory holding sfdx-project.json);
    sf resolves ``--source-dir`` against the project there.
    """
    logger = logger or logging.getLogger("rlm_ux")
    if not target_org:
        raise UxOptionError("No target org given. Cannot deploy without a target org.")
    if not Path(output_path).is_dir():
        raise UxOptionError(f"Nothing to deploy: {output_path} does not exist.")

    sources = [str(p) for p in source_paths] if source_paths else [str(output_path)]
    # No org identifier: the name can be a username, an email address, and a build log is kept.
    logger.info(f"Deploying {', '.join(sources)} for the target org")
    output = run_sf_json(
        [
            "project", "deploy", "start",
            *[arg for src in sources for arg in ("--source-dir", src)],
            "--target-org", target_org,
            "--ignore-conflicts",
            "--wait", str(wait_minutes),
        ],
        cwd=cwd,
        timeout=wait_minutes * 60 + 60,
        logger=logger,
    )

    status = output.get("status", -1)
    deploy_result = output.get("result", {}) or {}
    deploy_status = deploy_result.get("status", "Unknown")

    # SucceededPartial means some components failed: treat it as a failure.
    if status != 0 or deploy_status != "Succeeded":
        # Surface CLI-level errors (e.g. MissingPackageDirectoryError) that
        # occur before a deploy job is created — result will be empty.
        cli_message = cli_error(output)

        errors = deploy_result.get("details", {}).get("componentFailures", [])
        if isinstance(errors, dict):
            errors = [errors]

        err_msgs = [
            f"  {e.get('componentType')}/{e.get('fullName')}: {e.get('problem')}"
            for e in errors[:20]
        ]

        if cli_message and not err_msgs:
            err_msgs = [f"  {cli_message}"]

        raise UxError(
            f"Deployment failed (status={deploy_status}).\n"
            + "\n".join(err_msgs)
        )

    deployed_count = deploy_result.get("numberComponentsDeployed", 0)
    logger.info(
        f"Deployment succeeded: {deployed_count} component(s) deployed (status={deploy_status})"
    )
    return deploy_result
