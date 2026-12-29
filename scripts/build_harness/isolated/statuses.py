"""Isolated status vocabulary. Lifecycle phases include internal admission events."""

ACTIVE = {"queued", "starting", "running", "verifying"}
FINISHED = {"passed", "failed", "paused", "recoverable", "cleanup_failed"}
LIVE = ACTIVE | FINISHED
TERMINAL = FINISHED | {"cancelled", "not_started", "detached", "interrupted", "submission_failed", "prepared"}
VISIBLE = ACTIVE | TERMINAL
RECOVERY = {"recoverable", "cleanup_failed", "detached"}
