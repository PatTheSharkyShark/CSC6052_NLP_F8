"""Archive the freeze evidence and implementation without copying bulk raw traces."""
import subprocess
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

report=Path("reports/plan12c_final")
archive=Path("results/amd_feedback_12c_final_smoke_v1")
target=report.parent/"plan12c_final_report.zip"
paths=("src","tests","configs","prompts")
(report/"implementation.patch").write_bytes(
    subprocess.check_output(["git","diff","--binary","HEAD","--",*paths]))
new=subprocess.check_output(["git","ls-files","--others","--exclude-standard","-z","--",*paths]).decode().split("\0")
with ZipFile(target,"w",ZIP_DEFLATED) as bundle:
    bundle.writestr("README.md","# Plan 12c-Final\n\nStart with [the handoff](reports/plan12c_final/00_summary.md). "
                    "The patch represents tracked workspace changes against HEAD, including preceding uncommitted Plan 12 work. "
                    "Untracked source files are bundled at their repository paths. Raw hardware traces stay in the original archive.\n")
    bundle.write("12c_final_work_guide.md")
    for path in sorted(report.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts and "historical-dashboard" not in path.parts:
            bundle.write(path)
    for name in filter(None,new):
        bundle.write(name)
    for pattern in ("comparison.*","round0_snapshot.json","*/*/advisor_rounds/[0-9][0-9].json",
                    "*/*/analysis/feedback*.json","*/*/run.log.md"):
        for path in sorted(archive.glob(pattern)):
            bundle.write(path)
with ZipFile(target) as bundle:
    failure=bundle.testzip()
    if failure:
        raise ValueError(failure)
    print(f"{target}: {len(bundle.namelist())} entries verified")
