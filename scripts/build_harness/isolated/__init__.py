"""Prepare and run isolated Docker builds with host-created scratch orgs."""

WORKER_LABEL = "org.rlm-base.isolated"
# Read-only compatibility for existing workers. New workers use WORKER_LABEL.
LEGACY_WORKER_LABEL = "org.rlm-base.parallel"
