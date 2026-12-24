"""The stop rules of a run that nobody watches: H-14.

This is the only module that may import ``subprocess``, and it runs only ``nvidia-smi``.
The harness never cuts or restores the network, downloads, changes a lock or pushes.
"""

import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ml.evaluation.constants import (  # noqa: F401  (GPU_POLL_SECONDS is re-exported)
    DEFAULT_GPU_TEMP_C,
    DEFAULT_MIN_FREE_GB,
    GPU_POLL_SECONDS,
)


@dataclass
class StopRules:
    """Limits for one run, from the lane file and its ``stop_rule`` table."""

    gpu: int | str
    hard_time_limit_min: float
    gpu_temp_c: float = DEFAULT_GPU_TEMP_C
    min_free_gb: float = DEFAULT_MIN_FREE_GB
    defaulted: tuple[str, ...] = ()

    @classmethod
    def from_lane(cls, lane: dict) -> "StopRules":
        """Build the rules from a lane and note which limits took the defaults."""
        rule = lane["stop_rule"]
        defaulted = tuple(k for k in ("gpu_temp_c", "min_free_gb") if k not in rule)
        return cls(
            gpu=lane["gpu"],
            hard_time_limit_min=lane["hard_time_limit_min"],
            gpu_temp_c=float(rule.get("gpu_temp_c", DEFAULT_GPU_TEMP_C)),
            min_free_gb=float(rule.get("min_free_gb", DEFAULT_MIN_FREE_GB)),
            defaulted=defaulted,
        )


def read_gpu_temp(gpu: int, runner: Callable = subprocess.run) -> float:
    """Read one GPU's temperature in Celsius through ``nvidia-smi``."""
    command = [
        "nvidia-smi",
        f"--id={gpu}",
        "--query-gpu=temperature.gpu",
        "--format=csv,noheader,nounits",
    ]
    done = runner(command, capture_output=True, text=True, check=True, timeout=30)
    return float(done.stdout.strip().splitlines()[0])


def read_free_gb(path: str | Path, usage: Callable = shutil.disk_usage) -> float:
    """Free space in GB on the disk holding ``path``."""
    return usage(path).free / 1e9


class Monitor:
    """Decides whether a run must stop. Readers and the clock are injected for tests."""

    def __init__(
        self,
        rules: StopRules,
        target_path: str | Path,
        started: float,
        clock: Callable[[], float],
        temp_reader: Callable[[int], float] = read_gpu_temp,
        disk_reader: Callable[[str | Path], float] = read_free_gb,
    ) -> None:
        """Keep the rules, the clock and the two readers."""
        self.rules = rules
        self.target_path = target_path
        self.started = started
        self.clock = clock
        self.temp_reader = temp_reader
        self.disk_reader = disk_reader

    def reason_to_stop(self) -> str | None:
        """Return why the run must stop now, or None."""
        elapsed_min = (self.clock() - self.started) / 60
        if elapsed_min >= self.rules.hard_time_limit_min:
            return f"time limit {self.rules.hard_time_limit_min} min reached"
        free = self.disk_reader(self.target_path)
        if free < self.rules.min_free_gb:
            return f"free disk {free:.1f} GB under {self.rules.min_free_gb} GB"
        if self.rules.gpu != "none":
            temp = self.temp_reader(self.rules.gpu)
            if temp >= self.rules.gpu_temp_c:
                return (
                    f"GPU {self.rules.gpu} at {temp} C, limit {self.rules.gpu_temp_c} C"
                )
        return None


def morning_report(
    lane_id: str,
    command: str,
    inputs: dict[str, str],
    outputs: dict[str, str],
    stop_reason: str,
    seconds: float,
) -> str:
    """Build the morning report block of an unattended run.

    It lists the inputs with hashes, the command, the lane, the time and the results.
    """
    lines = [
        "## Morning report",
        "",
        f"- lane: {lane_id}",
        f"- command: {command}",
        f"- time used: {seconds:.0f} s",
        f"- stop reason: {stop_reason}",
        "- inputs (name, sha256):",
    ]
    lines += [f"  - {path} {digest}" for path, digest in sorted(inputs.items())]
    lines.append("- results (name, sha256):")
    lines += [f"  - {path} {digest}" for path, digest in sorted(outputs.items())]
    return "\n".join(lines) + "\n"
