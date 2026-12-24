"""H-13 lane files and H-14 stop rules, with injected readers."""

import pytest

from ml.evaluation import lanes, stoprules
from ml.evaluation.checks import CheckError

GOOD = """gpu = {gpu}
cpu_socket = {socket}
memory_cap_gb = 64
start_utc = "{start}"
hard_time_limit_min = {limit}

[stop_rule]
gpu_temp_c = 80
min_free_gb = 40

[run_plan]
path = "made-up/plan.md"
sha256 = "{digest}"
"""


def write_lane(
    folder,
    name="LANE-001",
    gpu="0",
    socket='"none"',
    start="2026-12-02T00:00:00Z",
    limit=60,
):
    """Write a lane file into ``folder`` and return its path."""
    path = folder / f"{name}.toml"
    path.write_text(
        GOOD.format(gpu=gpu, socket=socket, start=start, limit=limit, digest="a" * 64),
        encoding="utf-8",
        newline="\n",
    )
    return path


def test_a_complete_lane_loads_and_takes_its_id_from_the_file(tmp_path) -> None:
    """Check that a complete lane loads and its id is the file's stem."""
    lane = lanes.load_lane(write_lane(tmp_path))
    assert lane["lane_id"] == "LANE-001"
    assert lane["gpu"] == 0


def test_a_cpu_only_lane_needs_the_lane_file_alone(tmp_path) -> None:
    """Check that a CPU-only lane loads and clashes with nothing."""
    lane = lanes.load_lane(write_lane(tmp_path, gpu='"none"', socket="0"))
    assert lane["gpu"] == "none"
    lanes.check_clashes(lane, tmp_path)


def test_a_lane_with_no_gpu_and_no_socket_is_refused(tmp_path) -> None:
    """Check that a lane with no GPU and no CPU socket is refused."""
    with pytest.raises(CheckError, match="no GPU and no CPU socket"):
        lanes.load_lane(write_lane(tmp_path, gpu='"none"', socket='"none"'))


@pytest.mark.parametrize("field", list(lanes.REQUIRED_FIELDS))
def test_each_missing_field_is_refused(tmp_path, field) -> None:
    """Check that a lane file missing any one required field is refused (H-13)."""
    path = write_lane(tmp_path)
    kept = []
    skipping = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if field in ("stop_rule", "run_plan") and line.startswith(f"[{field}]"):
            skipping = True
            continue
        if skipping and line.startswith("["):
            skipping = False
        if skipping or line.startswith(f"{field} ="):
            continue
        kept.append(line)
    path.write_text("\n".join(kept) + "\n", encoding="utf-8", newline="\n")
    with pytest.raises(CheckError) as caught:
        lanes.load_lane(path)
    assert caught.value.check_id == "H-13"


def test_a_missing_lane_file_is_refused(tmp_path) -> None:
    """Check that a missing lane file is refused."""
    with pytest.raises(CheckError, match="not found"):
        lanes.load_lane(tmp_path / "LANE-404.toml")


def test_two_lanes_on_one_gpu_with_overlapping_windows_clash(tmp_path) -> None:
    """Check that two lanes on one GPU with overlapping windows clash."""
    first = lanes.load_lane(
        write_lane(tmp_path, "LANE-001", start="2026-12-02T00:00:00Z", limit=60)
    )
    write_lane(tmp_path, "LANE-002", start="2026-12-02T00:30:00Z", limit=60)
    with pytest.raises(CheckError, match="LANE-002"):
        lanes.check_clashes(first, tmp_path)


def test_lanes_on_different_gpus_or_disjoint_windows_do_not_clash(tmp_path) -> None:
    """Check that other GPUs or disjoint windows do not clash."""
    first = lanes.load_lane(write_lane(tmp_path, "LANE-001", gpu="0"))
    write_lane(tmp_path, "LANE-002", gpu="1")
    write_lane(tmp_path, "LANE-003", gpu="0", start="2026-12-02T05:00:00Z")
    lanes.check_clashes(first, tmp_path)


def make_monitor(lane, clock_value=0.0, temp=50.0, free=500.0, tmp="."):
    """Return a monitor with fixed readers, and the clock that the test can move."""
    clock = {"now": clock_value}
    monitor = stoprules.Monitor(
        stoprules.StopRules.from_lane(lane),
        tmp,
        started=0.0,
        clock=lambda: clock["now"],
        temp_reader=lambda gpu: temp,
        disk_reader=lambda path: free,
    )
    return monitor, clock


def test_no_stop_when_everything_is_within_limits(tmp_path) -> None:
    """Check that nothing stops a run that is within its limits."""
    lane = lanes.load_lane(write_lane(tmp_path))
    monitor, _ = make_monitor(lane)
    assert monitor.reason_to_stop() is None


def test_the_time_limit_stops_the_run(tmp_path) -> None:
    """Check that the lane's time limit stops the run."""
    lane = lanes.load_lane(write_lane(tmp_path, limit=60))
    monitor, clock = make_monitor(lane)
    clock["now"] = 60 * 60
    assert "time limit" in monitor.reason_to_stop()


def test_a_hot_gpu_stops_the_run_at_the_lane_limit(tmp_path) -> None:
    """Check that a GPU at the lane's temperature limit stops the run."""
    lane = lanes.load_lane(write_lane(tmp_path))
    monitor, _ = make_monitor(lane, temp=80.0)
    assert "GPU 0" in monitor.reason_to_stop()


def test_low_disk_stops_the_run(tmp_path) -> None:
    """Check that too little free disk stops the run."""
    lane = lanes.load_lane(write_lane(tmp_path))
    monitor, _ = make_monitor(lane, free=39.0)
    assert "free disk" in monitor.reason_to_stop()


def test_a_cpu_lane_never_reads_a_gpu_temperature(tmp_path) -> None:
    """Check that a CPU lane reads no GPU temperature."""
    lane = lanes.load_lane(write_lane(tmp_path, gpu='"none"', socket="1"))

    def boom(gpu):
        raise AssertionError("nvidia-smi must not be read on a CPU lane")

    rules = stoprules.StopRules.from_lane(lane)
    monitor = stoprules.Monitor(
        rules, tmp_path, 0.0, lambda: 0.0, temp_reader=boom, disk_reader=lambda p: 500.0
    )
    assert monitor.reason_to_stop() is None


def test_missing_stop_values_fall_back_to_the_proposals_and_say_so(tmp_path) -> None:
    """Check that missing limits take the proposed values and are listed."""
    lane = lanes.load_lane(write_lane(tmp_path))
    lane["stop_rule"] = {}
    rules = stoprules.StopRules.from_lane(lane)
    assert rules.gpu_temp_c == stoprules.DEFAULT_GPU_TEMP_C
    assert rules.defaulted == ("gpu_temp_c", "min_free_gb")


def test_read_gpu_temp_uses_nvidia_smi_through_an_injected_runner() -> None:
    """Check that the temperature is read through nvidia-smi."""
    seen = {}

    class Done:
        stdout = "71\n"

    def runner(command, **kwargs):
        seen["command"] = command
        return Done()

    assert stoprules.read_gpu_temp(1, runner) == 71.0
    assert seen["command"][0] == "nvidia-smi"
    assert "--id=1" in seen["command"]


def test_read_free_gb_converts_bytes() -> None:
    """Check that free bytes are returned as GB."""

    class Usage:
        free = 50_000_000_000

    assert stoprules.read_free_gb(".", lambda path: Usage()) == pytest.approx(50.0)


def test_the_morning_report_lists_inputs_outputs_and_the_stop_reason() -> None:
    """Check that the report names inputs, outputs and the stop reason."""
    text = stoprules.morning_report(
        "LANE-001", "harness.py", {"in": "h1"}, {"out": "h2"}, "none", 12.0
    )
    for piece in ("LANE-001", "harness.py", "in h1", "out h2", "stop reason: none"):
        assert piece in text
