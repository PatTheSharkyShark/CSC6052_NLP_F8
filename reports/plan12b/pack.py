"""Build and integrity-check a portable review pack from the repository root."""
import argparse
import subprocess
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

parser = argparse.ArgumentParser()
parser.add_argument("output", type=Path)
args = parser.parse_args()
report = Path("reports/plan12b")
archive = Path("results/amd_feedback_12b_verified_v2")
tracked_diff = subprocess.check_output(["git", "diff", "HEAD", "--", "src", "configs", "tests"])
new_sources = subprocess.check_output(
    ["git", "ls-files", "--others", "--exclude-standard", "-z", "--", "src", "configs", "tests"]
).decode().split("\0")
with ZipFile(args.output, "w", ZIP_DEFLATED) as bundle:
    bundle.writestr("README.md", "# Plan 12b review pack\n\n"
                    "Start with [acceptance and reproduction](reports/plan12b/index.md). "
                    "The patch includes tracked edits against HEAD. Untracked source files are under source/. "
                    "Selected decision receipts are included. Raw profiler data and runtime outputs remain at the repository paths cited in the receipts.\n")
    for path in sorted(report.rglob("*")):
        if path.is_file() and path.resolve() != args.output.resolve() and "__pycache__" not in path.parts:
            bundle.write(path)
    for path in sorted(archive.glob("*/*/advisor_rounds/[0-9][0-9].json")):
        bundle.write(path)
    for name in ("comparison.md", "comparison.json", "round0_snapshot.json"):
        bundle.write(archive / name)
    for path in sorted(archive.glob("*/*/run.log.md")):
        bundle.write(path)
    historical = Path("reports/plan12_overnight_20261207")
    for name in ("paired_comparison.csv", "replay/configuration_impact.json"):
        bundle.write(historical / name)
    bundle.writestr("implementation.patch", tracked_diff)
    for name in sorted(filter(None, new_sources)):
        bundle.write(name, "source/" + name)
with ZipFile(args.output) as bundle:
    damaged = bundle.testzip()
    if damaged:
        raise ValueError(f"Bad CRC for {damaged}")
    print(f"{args.output}: verified {len(bundle.namelist())} entries")
