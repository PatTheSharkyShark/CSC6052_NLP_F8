from types import SimpleNamespace

from edgellm.explorer.guided import LLMGuidedSearch


def test_resource_feedback_excludes_uncalibrated_request_kernel_windows():
    traces = {"requests": [{"rocprof_windows": {"kernel": {"request": {"count": 5}}}},
                            {"rocprof_clock": "monotonic", "rocprof_windows": {"kernel": {}}}]}
    policy = LLMGuidedSearch.__new__(LLMGuidedSearch)
    policy.settings = SimpleNamespace(resource_feedback=False)
    assert policy._prompt_diagnostics(traces) is traces
    policy.settings.resource_feedback = True
    projected = policy._prompt_diagnostics(traces)
    assert "rocprof_windows" not in projected["requests"][0]
    assert projected["requests"][1] == traces["requests"][1]
    assert "rocprof_windows" in traces["requests"][0]
