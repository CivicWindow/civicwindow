"""Lane files, their form and the clash check: H-13. Standard library only.

``cpu_socket``, ``memory_cap_gb`` and ``run_plan`` are checked for form only: the
harness applies none of them and does not limit memory.
"""

import tomllib
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ml.evaluation.checks import CheckError

REQUIRED_FIELDS = (
    "gpu",
    "cpu_socket",
    "memory_cap_gb",
    "start_utc",
    "hard_time_limit_min",
    "stop_rule",
    "run_plan",
)


def _parse_utc(text: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError as error:
        raise CheckError("H-13", f"start_utc is not an ISO time: {text!r}") from error
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def load_lane(path: str | Path) -> dict:
    """Read and validate a lane file; the lane id is the file's stem."""
    lane_path = Path(path)
    if not lane_path.exists():
        raise CheckError("H-13", f"lane file not found: {lane_path.name}")
    with lane_path.open("rb") as file:
        lane = tomllib.load(file)
    for name in REQUIRED_FIELDS:
        if name not in lane:
            raise CheckError("H-13", f"lane file lacks {name}")
    for name in ("gpu", "cpu_socket"):
        if lane[name] not in (0, 1, "none"):
            raise CheckError("H-13", f"{name} must be 0, 1 or 'none'")
    if lane["gpu"] == "none" and lane["cpu_socket"] == "none":
        raise CheckError("H-13", "a lane with no GPU and no CPU socket is refused")
    if not isinstance(lane["memory_cap_gb"], int | float) or lane["memory_cap_gb"] <= 0:
        raise CheckError("H-13", "memory_cap_gb must be a positive number")
    limit = lane["hard_time_limit_min"]
    if not isinstance(limit, int | float) or limit <= 0:
        raise CheckError("H-13", "hard_time_limit_min must be a positive number")
    if not isinstance(lane["stop_rule"], dict):
        raise CheckError("H-13", "stop_rule must be a table")
    plan = lane["run_plan"]
    if not isinstance(plan, dict) or not plan.get("path") or not plan.get("sha256"):
        raise CheckError("H-13", "run_plan needs a path and a sha256")
    _parse_utc(lane["start_utc"])
    lane["lane_id"] = lane_path.stem
    lane["lane_path"] = str(lane_path)
    return lane


def window(lane: dict) -> tuple[datetime, datetime]:
    """Return the lane's start and hard end."""
    start = _parse_utc(lane["start_utc"])
    return start, start + timedelta(minutes=lane["hard_time_limit_min"])


def check_clashes(lane: dict, lanes_dir: str | Path) -> None:
    """One job per GPU: refuse a window that overlaps another lane's on that GPU.

    Only the ``LANE-*.toml`` files in ``lanes_dir`` are looked at.
    """
    if lane["gpu"] == "none":
        return
    start, end = window(lane)
    for other_path in sorted(Path(lanes_dir).glob("LANE-*.toml")):
        if other_path.stem == lane["lane_id"]:
            continue
        other = load_lane(other_path)
        if other["gpu"] != lane["gpu"]:
            continue
        other_start, other_end = window(other)
        if start < other_end and other_start < end:
            raise CheckError(
                "H-13",
                f"GPU {lane['gpu']} is also claimed by {other['lane_id']} "
                "in that window",
            )
