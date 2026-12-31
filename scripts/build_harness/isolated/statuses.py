"""Isolated status vocabulary. Lifecycle phases include internal admission events."""

ACTIVE = {"queued", "starting", "running", "verifying"}
FINISHED = {"passed", "failed", "paused", "recoverable", "cleanup_failed"}
LIVE = ACTIVE | FINISHED
TERMINAL = FINISHED | {"cancelled", "not_started", "detached", "interrupted", "submission_failed", "prepared"}
VISIBLE = ACTIVE | TERMINAL
RECOVERY = {"recoverable", "cleanup_failed", "detached"}


def signup_rejected(state):
    """The coordinator recorded definitive rejection before any worker dispatch."""
    return (state.get("host_create") is True and not state.get("dispatched")
            and not state.get("identity") and not state.get("host_verified")
            and (state.get("no_creation") is True or state.get("signup_rejected_remote") is True))
