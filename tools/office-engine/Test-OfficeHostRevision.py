"""Check authored host-revision correspondence without files, profiles, or engines."""

import copy
import importlib.util
import json
from pathlib import Path


TOOLS = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("office_host_revision_stage", TOOLS / "Stage-OfficePayload.py")
stage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stage)
POLICY_SHA256 = "A" * 64
TOOL_SHA256 = "B" * 64


def fixtures(revised=False, reduced=True):
    host = {"path": "ContextSuite.OfficeHost.exe", "bytes": 100, "sha256": "1" * 64,
            "sources": [{"path": "proprietary/src/ContextSuite.OfficeHost.Native/Host.cpp", "sha256": "2" * 64},
                        {"path": "proprietary/src/ContextSuite.OfficeHost.Native/EmbeddedOffice.h", "sha256": "3" * 64}]}
    base = {"engine": "authored fixture renderer", "scope": "historical full runtime",
            "host": host, "inventory": {"path": "runtime-files.txt", "bytes": 20,
            "sha256": "4" * 64, "files": 3, "runtimeBytes": 300},
            "hostDependencies": [{"path": "vcruntime140.dll", "bytes": 30, "sha256": "5" * 64}],
            "emptyDirectories": ["share/uno_packages"], "archiveSha256": "6" * 64}
    original = {"formatVersion": 1, "sourceCommit": "authored-commit", "pythonRuntime": "none",
                "archiveSha256": base["archiveSha256"], "inventorySha256": base["inventory"]["sha256"],
                "sourceKitManifestSha256": "7" * 64, "sourceKitArchiveSha256": "8" * 64,
                "host": {key: host[key] for key in ("path", "bytes", "sha256")},
                "runtime": {"files": 3, "bytes": 300}, "purpose": "fixture baseline", "derivation": "full build",
                "patches": {"original.patch": "9" * 64}, "build": {"result": "C" * 64}}
    excluded = [{"path": "sdk/bin/compiler.exe", "bytes": 100, "sha256": "D" * 64}]
    policy = {"baseSelection": copy.deepcopy(base), "baseSourceRecord": copy.deepcopy(original), "excludedFiles": excluded}
    record, upstream = copy.deepcopy(base), copy.deepcopy(original)
    for source in record["host"]["sources"]:
        source["path"] = source["path"].removeprefix("proprietary/")
    if reduced:
        record["archiveSha256"] = upstream["archiveSha256"] = "E" * 64
        record["inventory"].update(sha256="F" * 64, files=2, runtimeBytes=200)
        upstream["inventorySha256"] = "F" * 64
        upstream["runtime"] = {"files": 2, "bytes": 200}
        upstream["runtimeDerivation"] = {"formatVersion": 1, "baseArchiveSha256": base["archiveSha256"],
            "baseInventorySha256": base["inventory"]["sha256"], "policySha256": POLICY_SHA256,
            "toolSha256": TOOL_SHA256, "excludedFiles": copy.deepcopy(excluded), "retainedBinaryBytesUnchanged": True}
    if revised:
        record["host"].update(bytes=200, sha256="0" * 64)
        record["host"]["sources"][0]["sha256"] = "C" * 64
        upstream["host"] = {key: record["host"][key] for key in ("path", "bytes", "sha256")}
        upstream["hostRevision"] = {"formatVersion": 1, "baseHostSha256": base["host"]["sha256"],
            "runtimeArchiveSha256": upstream["archiveSha256"], "runtimeInventorySha256": upstream["inventorySha256"],
            "reductionPolicySha256": POLICY_SHA256, "host": copy.deepcopy(record["host"])}
    return record, upstream, policy


def main():
    checks = []
    for revised, reduced in ((False, False), (False, True), (True, False), (True, True)):
        records = fixtures(revised, reduced)
        before = copy.deepcopy(records)
        assert stage.validate_selection(*records, POLICY_SHA256, TOOL_SHA256) == records[0]
        assert records == before, "Validation mutated the immutable recipe or input records."
        checks.append(f"{'revised' if revised else 'baseline'} host with {'reduced' if reduced else 'full'} runtime accepted without input mutation")

    def refused(label, mutate, revised=True):
        record, upstream, policy = fixtures(revised)
        mutate(record, upstream, policy)
        before = copy.deepcopy((record, upstream, policy))
        try:
            stage.validate_selection(record, upstream, policy, POLICY_SHA256, TOOL_SHA256)
        except ValueError:
            checks.append(label)
        else:
            raise AssertionError("Expected refusal: " + label)
        assert (record, upstream, policy) == before, "Failed validation changed input records."

    refused("unrecorded host rebuild refused", lambda r, u, p: u.pop("hostRevision"))
    refused("null host revision refused", lambda r, u, p: u.update(hostRevision=None))
    refused("wrong original host refused", lambda r, u, p: u["hostRevision"].update(baseHostSha256="9" * 64))
    refused("wrong runtime archive link refused", lambda r, u, p: u["hostRevision"].update(runtimeArchiveSha256="9" * 64))
    refused("wrong runtime inventory link refused", lambda r, u, p: u["hostRevision"].update(runtimeInventorySha256="9" * 64))
    refused("wrong reduction recipe link refused", lambda r, u, p: u["hostRevision"].update(reductionPolicySha256="9" * 64))
    refused("current host bytes mismatch refused", lambda r, u, p: u["hostRevision"]["host"].update(bytes=201))
    refused("current host hash mismatch refused", lambda r, u, p: r["host"].update(sha256="9" * 64))
    refused("current source hash mismatch refused", lambda r, u, p: u["hostRevision"]["host"]["sources"][0].update(sha256="9" * 64))
    refused("extra revision fields refused", lambda r, u, p: u["hostRevision"].update(allowAnyHost=True))
    refused("boolean revision version refused", lambda r, u, p: u["hostRevision"].update(formatVersion=True))
    refused("source path escape refused", lambda r, u, p: r["host"]["sources"][0].update(path="../outside.cpp"))
    refused("coordinated source path escape refused", lambda r, u, p: (
        r["host"]["sources"][0].update(path="../outside.cpp"),
        u["hostRevision"]["host"]["sources"][0].update(path="../outside.cpp")))
    refused("coordinated executable path escape refused", lambda r, u, p: (
        r["host"].update(path="../outside.exe"), u["host"].update(path="../outside.exe"),
        u["hostRevision"]["host"].update(path="../outside.exe")))
    refused("missing source membership refused", lambda r, u, p: r["host"]["sources"].pop())
    refused("duplicate source membership refused", lambda r, u, p: r["host"]["sources"].append(copy.deepcopy(r["host"]["sources"][0])))
    refused("extra host fields refused", lambda r, u, p: r["host"].update(allowAnySource=True))
    refused("malformed current source hash refused", lambda r, u, p: r["host"]["sources"][0].update(sha256="invalid"))
    refused("changed source commit refused", lambda r, u, p: u.update(sourceCommit="another-commit"))
    refused("coordinated unrelated source change refused", lambda r, u, p: (
        u.update(sourceCommit="another-commit"), u["hostRevision"].update(sourceCommit="another-commit")))
    refused("changed source kit refused", lambda r, u, p: u.update(sourceKitManifestSha256="9" * 64))
    refused("changed source archive refused", lambda r, u, p: u.update(sourceKitArchiveSha256="9" * 64))
    refused("changed patches refused", lambda r, u, p: u["patches"].update({"original.patch": "0" * 64}))
    refused("changed build evidence refused", lambda r, u, p: u["build"].update(result="9" * 64))
    refused("extra source record fields refused", lambda r, u, p: u.update(unreviewedRuntime=True))
    refused("changed host dependencies refused", lambda r, u, p: r["hostDependencies"][0].update(sha256="9" * 64))
    refused("changed empty directories refused", lambda r, u, p: r["emptyDirectories"].append("extra"))
    refused("changed reduction exclusions refused", lambda r, u, p: u["runtimeDerivation"]["excludedFiles"].clear())
    refused("changed base archive refused", lambda r, u, p: u["runtimeDerivation"].update(baseArchiveSha256="9" * 64))
    refused("changed reduction tool refused", lambda r, u, p: u["runtimeDerivation"].update(toolSha256="9" * 64))
    refused("changed runtime count refused", lambda r, u, p: r["inventory"].update(files=1))
    refused("baseline source drift refused", lambda r, u, p: r["host"]["sources"][0].update(sha256="9" * 64), revised=False)
    refused("unchanged executable falsely relabelled refused", lambda r, u, p: (
        r["host"].update(sha256=p["baseSelection"]["host"]["sha256"]),
        u["host"].update(sha256=p["baseSelection"]["host"]["sha256"]),
        u["hostRevision"]["host"].update(sha256=p["baseSelection"]["host"]["sha256"])))
    print(json.dumps({"passed": True, "checks": len(checks), "results": checks}, indent=2))


if __name__ == "__main__":
    main()
