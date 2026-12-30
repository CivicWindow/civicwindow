"""The one place for the harness's module-level numeric constants, each with its reason.

No decision threshold belongs here: the round file gives it, with no default. It is to
be chosen from validation figures; the harness applies the round file's value and does
not check how it was chosen. ``test_eval_stats.py`` scans every other core module for a
numeric module-level constant and requires this file to define exactly ``WHITELIST``.
"""

# The held-out set: a held-out score needs exactly this many records, each once
HELD_OUT_SIZE = 100

# One checkpoint, or one for each of five training seeds, to show the spread between
# seeds
SEEDED_CHECKPOINTS = 5

# Two-sided 95%
Z_975 = 1.96

# Proposals for the unattended stop rules. A run that nobody watches needs such limits;
# the values are this team's own. A lane file that omits one of the first two gets it.
# The harness does not use GPU_POLL_SECONDS: it asks the stop rules between runs only
DEFAULT_GPU_TEMP_C = 83.0
DEFAULT_MIN_FREE_GB = 50.0
GPU_POLL_SECONDS = 60

WHITELIST = frozenset(
    {
        "HELD_OUT_SIZE",
        "SEEDED_CHECKPOINTS",
        "Z_975",
        "DEFAULT_GPU_TEMP_C",
        "DEFAULT_MIN_FREE_GB",
        "GPU_POLL_SECONDS",
    }
)
