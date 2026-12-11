import pytest

from edgellm.analysis.dispatch import dispatch_breakdown, kernel_family, trace_rows
from edgellm.analysis.energy import integrate_power
from edgellm.analysis.resources import perf_counters
from edgellm.collectors.perf import process_memory_bytes


def test_dispatch_scope_and_clock_guard(tmp_path):
    path = tmp_path / "kernel.csv"
    path.write_text("Kernel_Name,Start_Timestamp,End_Timestamp\n"
                    "fused_gemm,10,20\nunknown,15,25\nmatmul_gemm,25,30\nbad,11,1\n")
    groups = {}
    rejected = []
    for a, b, name, _, _ in trace_rows(path, rejected):
        groups.setdefault(kernel_family(name), []).append((a, b))
    whole = dispatch_breakdown(groups)
    assert rejected == [5]
    assert set(whole["families"]) == {"Fused or composite", "Other or fused", "Matrix multiply"}
    assert whole["dispatch_count"] == 3 and whole["duration_sum_ns"] == 25
    assert whole["active_union_ms"] == pytest.approx(20 / 1e6)
    assert all(row["ms_per_output_token"] is None for row in whole["families"].values())
    request = dispatch_breakdown(groups, request_bounds=(18, 25), output_tokens=2)
    assert request["duration_sum_ns"] == 9
    assert request["families"]["Fused or composite"]["ms_per_output_token"] == 1e-6
    assert dispatch_breakdown(groups, request_bounds=(18, 25), output_tokens=0)["families"]["Other or fused"]["ms_per_output_token"] is None
    with pytest.raises(ValueError):
        dispatch_breakdown(groups, request_bounds=(25, 18))


def test_memory_domains_and_perf_validity(tmp_path):
    (tmp_path / "smaps_rollup").write_text("Rss: 10 kB\nPss: 8 kB\nSwap: 3 kB\n")
    (tmp_path / "status").write_text("VmHWM: 12 kB\n")
    readings = process_memory_bytes(tmp_path)
    assert {name: row["bytes"] for name, row in readings.items()} == {
        "process_rss": 10240, "process_pss": 8192, "process_rss_high_water": 12288,
    }
    path = tmp_path / "perf.csv"
    path.write_text("10,,cycles,20,100.00\n9,,instructions,20,50.00\n<not counted>,,faults,0,0.00\n")
    assert [row["value"] for row in perf_counters(path)] == [10, None, None]


def test_existing_package_energy_integration_and_gap_guards():
    constant = [(0, 20), (1_000_000_000, 20), (2_000_000_000, 20)]
    assert integrate_power(constant, 100_000_000, 1_200_000_000, 1_000_000_001) == (22, 20)
    assert integrate_power(constant, 100_000_000, 1_200_000_000, 999_999_999) is None
    assert integrate_power(constant, 100_000_000, 2_200_000_000, 1_000_000_001) is None
