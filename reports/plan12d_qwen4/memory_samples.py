"""Sample owned Advisor PIDs during the qualification run."""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import time

owner = Path("/proc")/sys.argv[1]
while owner.is_dir():
    try:
        children = (owner/"task"/owner.name/"children").read_text().split()
    except FileNotFoundError:
        break
    for child in children:
        process=Path("/proc")/child
        try:
            argv=(process/"cmdline").read_bytes().split(b"\0")
            if not argv or not argv[0].endswith(b"/llama-server"):
                continue
            status=(process/"status").read_text().splitlines()
        except FileNotFoundError:
            continue
        rows = subprocess.check_output(["/opt/venvs/rocm102-venv/bin/amd-smi","process","--json"],timeout=10)
        data={"utc":datetime.now(timezone.utc).isoformat(),"pid":int(child),
              "proc":[row for row in status if row.startswith(("VmHWM:","VmRSS:"))],
              "amd_smi": [p for device in json.loads(rows) for p in device["process_list"]
                          if isinstance(p.get("process_info"),dict) and p["process_info"].get("pid")==int(child)]}
        print(json.dumps(data),flush=True)
    time.sleep(2)
