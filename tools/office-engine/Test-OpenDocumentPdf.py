"""Run authored OpenDocument PDF workflows with an existing isolated worker.

No build, engine copy, installation, or automatic evidence cleanup is performed.
The explicit profile opt-in permits only the harness's disposable native profiles.
"""

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import stat
import subprocess
import sys
import time
import uuid


ROOT = Path(__file__).resolve().parents[2]
SCRATCH = ROOT / ".codex-temp"
HARNESS = ROOT / "artifacts/managed/bin/ContextSuite.Core.ContractTests/Release/net10.0-windows/ContextSuite.Core.ContractTests.dll"


def ordinary(path):
    info = path.lstat()
    if (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT or
            stat.S_ISLNK(info.st_mode) or not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode))):
        raise ValueError("Use ordinary paths without links or reparse points: " + str(path))
    return info


def checked_path(value, scratch=False, exists=True):
    candidate = Path(value)
    if ".." in candidate.parts:
        raise ValueError("Parent traversal is not allowed in evidence or input paths.")
    path = candidate.absolute()
    if scratch and (path == SCRATCH or not path.is_relative_to(SCRATCH)):
        raise ValueError("Worker and evidence must stay inside repository .codex-temp.")
    for parent in reversed((path, *path.parents)):
        if os.path.lexists(parent):
            ordinary(parent)
    if exists and not path.exists():
        raise FileNotFoundError(path)
    return path


def digest(path):
    if not stat.S_ISREG(ordinary(path).st_mode):
        raise ValueError("Expected an ordinary input file: " + str(path))
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest().upper()


def source_inputs():
    paths = {Path(__file__).resolve()}
    for relative in ("src/ContextSuite.Core", "src/ContextSuite.Application", "src/ContextSuite.Private",
                     "src/ContextSuite.Worker", "src/Shared", "tests/ContextSuite.Core.ContractTests"):
        for current, folders, files in os.walk(checked_path(ROOT / relative), followlinks=False):
            folders[:] = [name for name in folders if name not in {"bin", "obj"}]
            for name in folders:
                ordinary(Path(current) / name)
            paths.update(Path(current) / name for name in files if Path(name).suffix in {".cs", ".csproj"})
    for project in ("src/ContextSuite.Core/ContextSuite.Core.csproj", "src/ContextSuite.Application/ContextSuite.Application.csproj",
                    "src/ContextSuite.Private/ContextSuite.Private.csproj", "src/ContextSuite.Worker/ContextSuite.Worker.csproj",
                    "tests/ContextSuite.Core.ContractTests/ContextSuite.Core.ContractTests.csproj"):
        paths.add(checked_path(ROOT / project))
    for relative in ("Directory.Build.props", "Directory.Build.targets", "Directory.Packages.props", "Version.props", "global.json"):
        path = ROOT / relative
        if os.path.lexists(path):
            paths.add(checked_path(path))
    for relative in ("tools/office-engine/Stage-OfficePayload.py", "tools/office-engine/payload-candidate.json",
                     "tools/office-engine/source-runtime-candidate.json", "tools/office-engine/runtime-reduction-policy.json",
                     "tools/office-engine/Derive-ReducedRuntime.py"):
        path = checked_path(ROOT / relative)
        paths.add(path)
    return {str(path): digest(path) for path in sorted(paths)}


def binary_inputs(worker):
    required = [worker, worker.with_suffix(".dll"), worker.parent / "ContextSuite.Core.dll",
                worker.parent / "ContextSuite.Private.dll", HARNESS]
    for path in required:
        checked_path(path)
        digest(path)
    paths = set(required)
    for directory in (worker.parent, HARNESS.parent):
        for path in directory.iterdir():
            info = ordinary(path)
            if stat.S_ISREG(info.st_mode) and path.suffix.lower() in {".dll", ".exe", ".json"}:
                paths.add(path)
    return {str(path): digest(path) for path in sorted(paths)}


def verify_unchanged(groups):
    for group in groups:
        for name, expected in group.items():
            path = checked_path(name)
            if digest(path) != expected:
                raise ValueError("Input changed during verification or execution: " + name)


def inventory(folder):
    count = total = 0
    if not folder.exists():
        return {"Files": 0, "Bytes": 0}
    for current, folders, files in os.walk(folder, followlinks=False):
        for name in folders:
            ordinary(Path(current) / name)
        for name in files:
            info = ordinary(Path(current) / name)
            count += 1
            total += info.st_size
    return {"Files": count, "Bytes": total}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", type=Path, required=True, help="Existing task-staged ContextSuite.Worker.exe inside repository .codex-temp.")
    parser.add_argument("--evidence", type=Path, required=True, help="New repository .codex-temp directory created by the workflow harness.")
    parser.add_argument("--disposable-profiles", action="store_true", help="Explicitly acknowledge disposable native AppContainer profiles; no installation is authorized.")
    args = parser.parse_args()
    if not args.disposable_profiles:
        parser.error("--disposable-profiles is required before runtime verification or native execution.")
    worker = checked_path(args.worker, scratch=True)
    evidence = checked_path(args.evidence, scratch=True, exists=False)
    if worker.name != "ContextSuite.Worker.exe" or not worker.is_file():
        parser.error("Choose the existing ContextSuite.Worker.exe.")
    if os.path.lexists(evidence) or evidence.is_relative_to(worker.parent) or worker.parent.is_relative_to(evidence):
        parser.error("Evidence must be new and separate from the existing worker directory.")
    dotnet = shutil.which("dotnet")
    if not dotnet:
        parser.error("The existing .NET runtime is required; this runner does not install or build it.")
    checked_path(HARNESS)
    runner = checked_path(SCRATCH / "opendocument-pdf-runner" / uuid.uuid4().hex, scratch=True, exists=False)
    runner.mkdir(parents=True, exist_ok=False)
    checked_path(runner, scratch=True)
    command = [dotnet, str(HARNESS), "--opendocument-workflow", str(worker), str(evidence)]
    reproduction = [sys.executable, "-B", str(Path(__file__).resolve()), "--worker", str(worker),
                    "--evidence", str(evidence), "--disposable-profiles"]
    receipt = {"FormatVersion": 1, "Passed": False, "Worker": str(worker), "Evidence": str(evidence),
               "RunnerEvidence": str(runner), "Command": command, "ReproductionCommand": subprocess.list2cmdline(reproduction),
               "ReproductionNote": "Choose another new --evidence path for a replay; this retained evidence is never overwritten.",
               "RetentionReason": "Authored bounded ODF/OOXML/image inputs, PDFs, snapshots, checks, and native-profile cleanup evidence for this source/engine identity.",
               "Scope": "Local authored actual-worker acceptance only; no installation, signing, publication, or broad document fidelity claim.",
               "Platform": platform.platform(), "ExitCode": None}
    started = time.monotonic()
    stdout = runner / "stdout.log"
    stderr = runner / "stderr.log"
    stdout.touch(exist_ok=False)
    stderr.touch(exist_ok=False)
    try:
        spec = importlib.util.spec_from_file_location("opendocument_pdf_office_stage", ROOT / "tools/office-engine/Stage-OfficePayload.py")
        stage = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(stage)
        selected = stage.selection()
        host_sources = {}
        for source in selected["host"]["sources"]:
            path = checked_path(ROOT / source["path"])
            actual = digest(path)
            if actual != source["sha256"]:
                raise ValueError("Native host raw source differs from its reviewed pin: " + source["path"])
            host_sources[str(path)] = actual
        office = checked_path(worker.parent / "office-engine", scratch=True)
        print("Verifying existing Office runtime and host without copying engines.", flush=True)
        stage.verify(office)
        sources = source_inputs()
        binaries = binary_inputs(worker)
        receipt.update(Sources=sources, HostSources=host_sources, Binaries=binaries, OfficeSelection=selected)
        (runner / "inputs.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        verify_unchanged((sources, binaries, host_sources))
        print("OpenDocument workflow evidence:", evidence, "Runner receipt/logs:", runner, flush=True)
        with stdout.open("wb") as output, stderr.open("wb") as error:
            process = subprocess.run(command, cwd=ROOT, stdout=output, stderr=error)
        receipt["ExitCode"] = process.returncode
        verify_unchanged((sources, binaries, host_sources))
        stage.verify(office)
        receipt["InputsUnchanged"] = True
        if process.returncode:
            raise RuntimeError("Workflow failed; inspect retained logs, ownership journals, and profile cleanup before retrying.")
        report_path = checked_path(evidence / "results.json", scratch=True)
        if report_path.stat().st_size > 4 * 1024 * 1024:
            raise ValueError("Workflow result exceeds its inspection limit.")
        report = json.loads(report_path.read_text(encoding="utf-8-sig"))
        profiles = report.get("Profiles", [])
        if (report.get("Passed") is not True or not report.get("Checks") or not profiles or
                not all(profile.get("Removed") is True and profile.get("ContextRetired") is True for profile in profiles)):
            raise ValueError("Workflow report lacks successful validation and disposable-profile cleanup evidence.")
        receipt.update(Passed=True, ResultSha256=digest(report_path), Checks=len(report["Checks"]), Profiles=len(profiles))
    except Exception as error:
        receipt["Failure"] = str(error)
        print(str(error), file=sys.stderr, flush=True)
    finally:
        receipt["ElapsedSeconds"] = time.monotonic() - started
        try:
            checked_path(evidence, scratch=True, exists=False)
            receipt["RetainedWorkflowEvidence"] = inventory(evidence)
        except Exception as error:
            receipt.update(Passed=False, EvidenceInspectionFailure=str(error))
        receipt["StdoutSha256"] = digest(stdout)
        receipt["StderrSha256"] = digest(stderr)
        (runner / "results.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        print("Retained runner receipt:", runner / "results.json", flush=True)
    return 0 if receipt["Passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
