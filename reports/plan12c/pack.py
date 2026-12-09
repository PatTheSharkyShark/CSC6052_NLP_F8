"""Package review and exact decision receipts without copying multi-GB raw traces."""
from pathlib import Path
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile

root = Path("results/amd_feedback_plan12c_v2")
report = Path("reports/plan12c")
output = Path("reports/report.zip")
tracked = subprocess.check_output(["git", "diff", "--binary", "HEAD", "--", "src", "tests", "configs"])
(report / "implementation.patch").write_bytes(tracked)
new = subprocess.check_output(["git", "ls-files", "--others", "--exclude-standard", "-z",
                               "--", "src", "tests", "configs"]).decode().split("\0")
with ZipFile(output, "w", ZIP_DEFLATED) as bundle:
    bundle.writestr("README.md", "# Plan 12c review pack\n\nStart with [the summary](reports/plan12c/00_summary.md). "
                    "Comparison and decisions are included. Bulk raw data are referenced by project path.\n")
    for path in sorted(report.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            bundle.write(path)
    for name in filter(None, new):
        bundle.write(name)
    for name in ("START_HERE.md", "12c_coding_plan.md", "12c_technical_spec.md", "advisor_prompt_guide.md"):
        bundle.write(name)
    for pattern in ("comparison.*", "round0_snapshot.json", "*/*/advisor_rounds/[0-9][0-9].json",
                    "*/*/analysis/feedback*.json", "*/*/run.log.md"):
        for path in sorted(root.glob(pattern)):
            bundle.write(path)
with ZipFile(output) as bundle:
    failure = bundle.testzip()
    if failure:
        raise ValueError(failure)
    print(f"{output}: {len(bundle.namelist())} files verified")
