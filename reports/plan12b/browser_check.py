"""Offline Firefox checks for the Plan 12 archive projections."""
import base64
import json
import sys
from pathlib import Path
from urllib.request import Request, urlopen

out = Path(__file__).resolve().parent
base = "http://127.0.0.1:45263"


def call(path, body=None, method=None):
    data = json.dumps(body).encode() if body is not None else None
    request = Request(base + path, data=data, method=method, headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=35) as response:
        return json.load(response)["value"]


session = call("/session", {"capabilities": {"alwaysMatch": {
    "browserName": "firefox", "moz:firefoxOptions": {"args": ["-headless"], "prefs": {
        "browser.offline": True, "network.proxy.type": 0, "layout.css.devPixelsPerPx": "1.0"}}
}}})["sessionId"]
prefix = f"/session/{session}"


def js(script, *args):
    return call(prefix + "/execute/sync", {"script": script, "args": args})


def capture(file):
    (out / file).write_bytes(base64.b64decode(call(prefix + "/screenshot")))


try:
    call(prefix + "/window/rect", {"width": 1440, "height": 986})
    page = Path(sys.argv[1]).resolve().as_uri()
    call(prefix + "/url", {"url": page + "#view=Feedback"})
    assert js("""const node=document.querySelector('g[aria-label="Round 1 · LLM"]');
        if(!node)return false;
        node.dispatchEvent(new MouseEvent("click",{bubbles:true}));
        return true"""), "No LLM Round 1 in exported graph"
    for label in ("Archived LLM response", "Diagnostics submitted to the Advisor",
                  "Capture-local", "Post-request snapshot", "Proposal decisions"):
        assert js('return document.getElementById("inspector").innerText.includes(arguments[0])', label), label
    if "--require-cpu" in sys.argv:
        assert js('return document.getElementById("inspector").innerText.includes("Process scope")')
    assert js('return [...document.querySelectorAll("#inspector pre")].every(e=>e.closest("details")&&!e.closest("details").open)')
    capture("dashboard-llm-feedback.png")
    print("PASS rendered LLM response, diagnostics, proposal decisions and collapsed archive")
    if "--require-basic" in sys.argv:
        assert js("""const node=document.querySelector('g[aria-label="Round 1 · Basic"]');
            if(!node)return false;
            node.dispatchEvent(new MouseEvent("click",{bubbles:true}));
            return true"""), "No Basic Round 1 in exported graph"
        for label in ("How Basic selected", "Proposal decisions", "Incumbent score & weights"):
            assert js('return document.getElementById("inspector").innerText.includes(arguments[0])', label), label
        capture("dashboard-basic-feedback.png")
        print("PASS Basic decision rationale, proposal lineage entry points and archived scores")
finally:
    call(prefix, method="DELETE")
