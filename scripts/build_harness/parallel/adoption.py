"""Offline inspection of scratch-only prepare_rlm_org gates."""
from __future__ import annotations

from scripts.build_harness.harness.config import evaluate_when


def check_scratch_steps(cci: dict, flags: dict, alias: str, *, scratch: bool) -> list[str]:
    """Return enabled scratch-only task/flow names, validating critical auth gates.

    This is config analysis only; it does not inspect or contact an org.
    """
    if scratch is not True:
        raise ValueError("scratch must be exactly True")
    flows = cci.get("flows", {})
    if not isinstance(flows, dict) or "prepare_rlm_org" not in flows:
        raise ValueError("Missing prepare_rlm_org flow")

    found_guards = False
    enabled: list[str] = []
    required = {"fix_scratch_org_identity", "set_scratch_org_password"}
    seen_required: set[str] = set()
    visiting: set[str] = set()

    def visit(flow_name: str, inherited_scratch: bool = False) -> None:
        nonlocal found_guards
        if flow_name in visiting:
            return
        flow = flows.get(flow_name)
        if not isinstance(flow, dict):
            return
        visiting.add(flow_name)
        steps = flow.get("steps", {})
        if isinstance(steps, dict):
            for step in steps.values():
                if not isinstance(step, dict):
                    continue
                condition = step.get("when")
                scratch_guard = bool(condition and "org_config.scratch" in str(condition))
                if scratch_guard:
                    found_guards = True
                selected = evaluate_when(condition, flags, alias, org_is_scratch=True)
                non_scratch_selected = evaluate_when(condition, flags, alias, org_is_scratch=False)
                guarded = inherited_scratch or (scratch_guard and selected and not non_scratch_selected)
                if not selected:
                    continue
                target_type = "flow" if "flow" in step else "task" if "task" in step else None
                if target_type is None:
                    continue
                target = str(step[target_type])
                if target_type == "task":
                    if target in required and guarded and selected:
                        seen_required.add(target)
                    if guarded and selected and target not in enabled:
                        enabled.append(target)
                elif target_type == "flow":
                    if guarded and target not in enabled:
                        enabled.append(target)
                    visit(target, guarded)
        visiting.remove(flow_name)

    visit("prepare_rlm_org")
    if not found_guards:
        raise ValueError("No scratch guard recognized in prepare_rlm_org")
    missing = sorted(required - seen_required)
    if missing:
        raise ValueError("Missing enabled scratch identity/password gate(s): " + ", ".join(missing))
    return enabled
