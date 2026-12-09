"""Offline Firefox checks for the fresh Plan 12c archive."""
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
    page = Path(sys.argv[1]).resolve().as_uri()
    decision = json.loads(Path(sys.argv[2]).read_text())
    call(prefix + "/url", {"url": page + "#view=Feedback"})
    js("""document.querySelector('g[aria-label="Round 1 · LLM"]')
          .dispatchEvent(new MouseEvent("click",{bubbles:true}));""")
    for label in ("Observations", "Bottleneck hypotheses", "Conclusions", "Uncertainties",
                  "Expected improvement", "Validation focus", "Diagnostics submitted to the Advisor",
                  "Attached CPU", "Analyzer ranking", "Incumbent score & weights", "Resolved evidence"):
        assert js('return document.getElementById("inspector").innerText.includes(arguments[0])', label), label
    rationales = [proposal["rationale"] for request in decision["requests"] if "reply" in request
                  for proposal in request["reply"]["proposals"]]
    assert any(len(text) > 160 for text in rationales)
    for text in rationales:
        assert js('return [...document.querySelectorAll("#inspector p")].some(e=>e.textContent===arguments[0])', text)
    assert js('return [...document.querySelectorAll("#inspector pre")].some(e=>e.closest("details")&&!e.closest("details").open&&e.textContent.includes("finish_reason"))')
    capture("advisor-analysis.png")
    print("PASS full archived rationales, analysis fields and collapsed raw generation metadata")
    if "--both" in sys.argv:
        js("""document.querySelector('g[aria-label="Round 1 · Basic"]')
              .dispatchEvent(new MouseEvent("click",{bubbles:true}));""")
        for label in ("How Basic selected", "Proposal decisions", "Incumbent score & weights"):
            assert js('return document.getElementById("inspector").innerText.includes(arguments[0])', label), label
        capture("basic-round1.png")
        print("PASS Basic Round 1 shows archived score and proposal lineage")
        call(prefix + "/url", {"url": page + "?viewcheck=impact#view=Resources"})
        assert js('return [...document.querySelectorAll("a")].some(a=>a.textContent==="Deterministic impact report" && a.href.endsWith("configuration_impact_report.md"))')
        print("PASS Resource & Impact links to deterministic report")
finally:
    call(prefix, method="DELETE")
