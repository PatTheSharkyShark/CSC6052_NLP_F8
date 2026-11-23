#!/usr/bin/env python3
"""Build the greedy replay fix alongside the existing pinned Ninja build."""

import json
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path


BASE_REVISION = "b1b770d90d94cad9e9ea5b993bdbc383a522fb28"
UPSTREAM_FIX = "https://github.com/mitchmindtree/llama.cpp/commit/ed82c707801158200bd21178d9e6b8097d500357"
ORIGINAL_CONDITION = "else if (slot.spec_is_replay && slot.use_spec_rejection())"
FIXED_CONDITION = "else if (slot.spec_is_replay)"


def link(build, target, output, stage, install, archive):
    commands = subprocess.check_output(["ninja", "-t", "commands", target], cwd=build, text=True)
    command = shlex.split(commands.splitlines()[-1].strip().removeprefix(": && ").removesuffix(" && :"))
    links = {
        target: str(output),
        "tools/server/libserver-context.a": str(archive),
        "bin/libllama-server-impl.so": str(stage / "bin/libllama-server-impl.so"),
        f"-Wl,-rpath,{build / 'bin'}:": f"-Wl,-rpath,{install / 'bin'}",
    }
    replacement = [links.get(arg, arg) for arg in command if not arg.startswith("-Wl,--dependency-file=")]
    subprocess.run(replacement, cwd=build, check=True)


def main():
    source = Path(__file__).resolve().parents[1] / "third_party/llama.cpp"
    build = source / "build-feedback"
    install = source / "build-feedback-replay-fix"
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=source, text=True).strip()
    if revision != BASE_REVISION or install.exists():
        raise SystemExit(f"Expected the pinned source {BASE_REVISION} and an unused output path {install}")
    commands = json.loads((build / "compile_commands.json").read_text())
    compile_entry, = (entry for entry in commands if Path(entry["file"]).name == "server-context.cpp")
    text = Path(compile_entry["file"]).read_text()
    if text.count(ORIGINAL_CONDITION) != 1:
        raise SystemExit("The pinned server no longer matches the greedy replay patch")
    with tempfile.TemporaryDirectory(prefix=".replay-fix-", dir=source) as temporary:
        stage = Path(temporary) / "build"
        stage.mkdir()
        shutil.copytree(build / "bin", stage / "bin", symlinks=True)
        shutil.copy2(build / "CMakeCache.txt", stage / "CMakeCache.txt")
        patch_source = Path(temporary) / "server-context.cpp"
        patch_source.write_text(text.replace(ORIGINAL_CONDITION, FIXED_CONDITION), encoding="utf-8")
        obj = Path(temporary) / "server-context.cpp.o"
        command = shlex.split(compile_entry["command"])
        command[command.index("-o") + 1] = str(obj)
        command[command.index("-c") + 1] = str(patch_source)
        subprocess.run(command, cwd=compile_entry["directory"], check=True)
        archive = Path(temporary) / "libserver-context.a"
        shutil.copy2(build / "tools/server/libserver-context.a", archive)
        subprocess.run(["ar", "rcs", str(archive), str(obj)], check=True)
        for filename in ("libllama-server-impl.so", "llama-server"):
            link(build, f"bin/{filename}", stage / "bin" / filename, stage, install, archive)
        (stage / "replay-fix.json").write_text(json.dumps({
            "base_revision": revision, "patch": UPSTREAM_FIX,
        }, indent=2) + "\n")
        stage.rename(install)
    print(install / "bin/llama-server")


if __name__ == "__main__":
    main()
