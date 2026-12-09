"""Inventory and verify cold copies of the three specifically approved experiment trees."""
import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "reports/plan13a"
RESULTS = ROOT / "results"
IDS = ("amd_feedback_09a_formal_v2", "amd_feedback_10_formal_v1", "amd_feedback_10_weighted_v1")
COLD = RESULTS / ".cold/plan13a"


def write(name, value):
    path = REPORT / name
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n")
    temporary.replace(path)


def add(table, key, stat):
    row = table.setdefault(key, {"files": 0, "bytes": 0, "allocated_bytes": 0})
    row["files"] += 1
    row["bytes"] += stat.st_size
    row["allocated_bytes"] += stat.st_blocks * 512


def inventory():
    tables, candidates = {}, []
    for name in IDS:
        root = RESULTS / name
        rows = {}
        snapshot = json.loads((root / "round0_snapshot.json").read_text())["raw_runs"]
        for item in sorted(root.rglob("*")):
            if item.is_symlink() or not item.is_file():
                continue
            relative = item.relative_to(root)
            stat = item.stat()
            extension = relative.suffix.lower() or "(none)"
            add(rows, (".", extension), stat)
            if len(relative.parts) > 1:
                add(rows, (relative.parts[0], extension), stat)
            if tuple(relative.parts[4:7]) != ("traces", "native", "rocm_trace"):
                continue
            if not re.fullmatch(r"\d+_(?:results\.db|[a-zA-Z0-9_]+\.csv)", item.name) or stat.st_size == 0:
                continue
            rid = relative.parts[3]
            member = Path(*relative.parts[4:]).as_posix()
            pinned = snapshot.get(rid, {}).get(member)
            candidates.append({
                "original": item.relative_to(ROOT).as_posix(), "experiment": name,
                "bytes": stat.st_size, "allocated_bytes": stat.st_blocks * 512,
                "nlink": stat.st_nlink, "mtime_ns": stat.st_mtime_ns,
                "snapshot_sha256": pinned,
                "restore_for": (["GPU timeline and exact raw CSV evidence"] if extension == ".csv"
                                else ["Native ROCprof SQLite analysis"]) +
                               (["Shared Round 0 checksum verification/resume"] if pinned else []),
            })
        tables[name] = [{"directory": directory, "type": kind, **size}
                        for (directory, kind), size in sorted(rows.items())]
    write("breakdown.json", tables)
    write("candidates.json", candidates)
    lines = ["# Storage breakdown", "", "| Experiment | Directory | Type | Files | Bytes | Allocated bytes |",
             "|---|---|---|---:|---:|---:|"]
    for name, rows in tables.items():
        lines.extend(f"| {name} | {row['directory']} | {row['type']} | {row['files']} | "
                     f"{row['bytes']} | {row['allocated_bytes']} |" for row in rows)
    (REPORT / "breakdown.md").write_text("\n".join(lines) + "\n")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def restore(archive, destination, expected, mode, mtime_ns):
    """Verify a same-directory temporary file before publishing it without overwrite."""
    with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".restore-", delete=False) as stream:
        temporary = Path(stream.name)
    try:
        subprocess.run(["zstd", "-qdf", str(archive), "-o", str(temporary)], check=True)
        actual = digest(temporary)
        if actual != expected:
            raise ValueError(f"Restoration checksum mismatch for {destination}")
        temporary.chmod(mode)
        os.utime(temporary, ns=(mtime_ns, mtime_ns))
        subprocess.run(["mv", "-T", "--no-clobber", "--", str(temporary), str(destination)], check=True)
        if temporary.exists():
            raise FileExistsError(destination)
        return actual
    finally:
        temporary.unlink(missing_ok=True)


def cold_copy(row, *, pilot=False):
    original = ROOT / row["original"]
    info = original.stat()
    if (info.st_size, info.st_mtime_ns) != (row["bytes"], row["mtime_ns"]):
        raise ValueError(f"Inventory is stale for {original}")
    archive = (COLD / ("pilot" if pilot else "archive") / row["original"]).with_suffix(original.suffix + ".zst")
    archive.parent.mkdir(parents=True, exist_ok=True)
    if not archive.exists():
        temp = archive.with_suffix(".tmp")
        subprocess.run(["zstd", "-q", "-T1", "-3", "-f", str(original), "-o", str(temp)], check=True)
        temp.replace(archive)
    original_sha = digest(original)
    if row["snapshot_sha256"] and original_sha != row["snapshot_sha256"]:
        raise ValueError(f"Round 0 snapshot mismatch for {original}")
    mode = stat.S_IMODE(info.st_mode)
    if pilot:
        with tempfile.TemporaryDirectory(dir=archive.parent) as scratch:
            restored = Path(scratch) / original.name
            restored_sha = restore(archive, restored, original_sha, mode, info.st_mtime_ns)
    else:
        with subprocess.Popen(["zstd", "-qdc", str(archive)], stdout=subprocess.PIPE) as proc:
            restored_sha = hashlib.file_digest(proc.stdout, "sha256").hexdigest()
            if proc.wait() != 0:
                raise ValueError(f"zstd verification failed for {archive}")
    if original_sha != restored_sha:
        raise ValueError(f"Restoration checksum mismatch for {original}")
    command = shlex.join(["flock", "-n", str(RESULTS / ".scheduler.lock"),
                          sys.executable, str(Path(__file__).resolve()), "restore", str(archive),
                          str(original), original_sha, oct(mode), str(info.st_mtime_ns)])
    return {**row, "archive": str(archive), "archive_bytes": archive.stat().st_size,
            "archive_allocated_bytes": archive.stat().st_blocks * 512, "sha256": original_sha,
            "archive_sha256": digest(archive), "restored_sha256": restored_sha,
            "original_mode": oct(mode), "restore_command": command}


def archive_all():
    rows = json.loads((REPORT / "candidates.json").read_text())
    groups = defaultdict(list)
    for row in rows:
        groups[(row["experiment"], Path(row["original"]).suffix)].append(row)
    if len(groups) != 2 * len(IDS):
        raise ValueError(f"Expected database and CSV samples across all experiments, got {list(groups)}")
    pilot = [cold_copy(sorted(group, key=lambda row: row["bytes"])[len(group) // 2], pilot=True)
             for group in groups.values()]
    write("pilot.json", pilot)
    if any(row["archive_bytes"] >= row["bytes"] for row in pilot):
        raise ValueError("At least one pilot file did not compress")
    if shutil.disk_usage(COLD).free < sum(row["bytes"] for row in rows):
        raise ValueError("Insufficient space for conservative cold archive bound")
    manifest = [cold_copy(row) for row in rows]
    write("relocation-for-approval.json", manifest)
    original = sum(row["allocated_bytes"] for row in manifest if row["nlink"] == 1)
    compressed = sum(row["archive_allocated_bytes"] for row in manifest)
    write("verified-summary.json", {
        "files": len(manifest), "original_bytes": sum(row["bytes"] for row in manifest),
        "archive_bytes": sum(row["archive_bytes"] for row in manifest),
        "original_allocated_bytes_eligible_for_reclaim": original,
        "archive_allocated_bytes": compressed,
        "pilot_allocated_bytes": sum(row["archive_allocated_bytes"] for row in pilot),
        "net_reclaimable_bytes_if_same_filesystem": original - compressed -
            sum(row["archive_allocated_bytes"] for row in pilot),
        "originals_removed": 0,
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("inventory")
    actions.add_parser("archive")
    restore_parser = actions.add_parser("restore")
    restore_parser.add_argument("archive", type=Path)
    restore_parser.add_argument("destination", type=Path)
    restore_parser.add_argument("sha256")
    restore_parser.add_argument("mode", type=lambda value: int(value, 8))
    restore_parser.add_argument("mtime_ns", type=int)
    args = parser.parse_args()
    if args.action == "restore":
        restore(args.archive, args.destination, args.sha256, args.mode, args.mtime_ns)
    elif args.action == "inventory":
        inventory()
    else:
        archive_all()
