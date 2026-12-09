"""Offline Firefox checks for the Plan 12 archive projections."""
import base64
import json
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
    for width, height in ((1440, 900), (1920, 1080)):
        call(prefix + "/window/rect", {"width": width, "height": height + 86})
        for _ in range(3):
            iw, ih, ow, oh = js("return [innerWidth,innerHeight,outerWidth,outerHeight]")
            if (iw,ih) == (width,height):
                break
            call(prefix + "/window/rect", {"width": ow + width - iw, "height": oh + height - ih})
        tag = f"{width}x{height}"
        call(prefix + "/url", {"url": (out / "replay/dashboard.html").as_uri() + f"?view={tag}#view=Feedback"})
        assert js("return [innerWidth,innerHeight]") == [width, height]
        assert js('return [...document.querySelectorAll("#graph-scroll g[role=button]")].length > 5')
        js('document.querySelector("g[aria-label=\'Round 1 · LLM\']").dispatchEvent(new MouseEvent("click",{bubbles:true}))')
        assert js('return document.getElementById("inspector").innerText.includes("Archived LLM response")')
        assert js('return [...document.querySelectorAll("#inspector pre")].every(e=>e.closest("details")&&!e.closest("details").open)')
        assert js('return Object.values(document.querySelector(".graph-audit").dataset).every(x=>x==="0")')
        assert js('return document.documentElement.scrollWidth<=innerWidth && performance.getEntriesByType("resource").length===0')
        capture(f"feedback-{tag}.png")
        call(prefix + "/url", {"url": (out / "smoke-dashboard/dashboard.html").as_uri() + f"?view={tag}#view=Resources"})
        assert js('return document.querySelector("main").innerText.includes("Kernel families")')
        assert js('return document.querySelector("main").innerText.includes("process_pss")')
        assert js('return document.querySelector("main").innerText.includes("attached_server_process")')
        refs = js('return [...document.querySelectorAll("main a")].filter(x=>x.textContent==="Raw dispatch CSV"||x.textContent==="Raw perf stat").map(x=>x.href)')
        assert len(refs) >= 2
        from urllib.parse import unquote, urlsplit
        assert all(Path(unquote(urlsplit(ref).path)).is_file() for ref in refs)
        js('const title=[...document.querySelectorAll("main h2")].find(x=>x.textContent==="Kernel families");title.scrollIntoView()')
        assert js('return document.documentElement.scrollWidth<=innerWidth && performance.getEntriesByType("resource").length===0')
        capture(f"resources-{tag}.png")
        js('const s=document.querySelector("[aria-label=Run]"); s.value=[...s.options].find(x=>x.textContent.includes("package_energy")).value; s.dispatchEvent(new Event("change"))')
        assert js('return document.querySelector("main").innerText.includes("Independent package energy")')
        print(tag, "PASS archived reply collapsed, graph geometry, smoke GPU/CPU/memory/energy, raw links, offline")
finally:
    call(prefix, method="DELETE")
