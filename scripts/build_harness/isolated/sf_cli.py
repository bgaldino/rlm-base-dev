"""Shared process boundary for authenticated Salesforce CLI calls."""

import re
import subprocess


NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.@+-]*\Z")


def run_cli(command, *, label, error, timeout, input_text=None):
    """Capture private output without inheriting the caller's project or environment."""
    try:
        return subprocess.run(
            command, cwd="/", env={}, input=input_text,
            stdin=subprocess.DEVNULL if input_text is None else None,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            timeout=timeout, check=False,
        )
    except subprocess.TimeoutExpired:
        raise error(f"{label} timed out") from None
    except (OSError, ValueError, TypeError):
        raise error(f"{label} failed") from None
