"""Prepare isolated jobs, rehearse handoffs and coordinate live scratch builds."""

# Keep the Docker wire format stable across checkouts. Older coordinators
# must count these workers and recognize their ownership during recovery.
WORKER_LABEL = "org.rlm-base.parallel"
