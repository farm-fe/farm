"""Materialize only the current PR-validation run's explicit producer ZIP IDs."""
import argparse
import hashlib
import importlib.util
from io import BytesIO
import json
import os
from pathlib import Path
import re
import stat
import zipfile

MAX_ARCHIVE = 512 * 1024 * 1024


def check(condition, why):
    if not condition:
        raise ValueError(why)


def digest(value):
    check(isinstance(value, str) and re.fullmatch(r"(?:sha256:)?[a-f0-9]{64}", value), "Invalid ZIP digest")
    return value.removeprefix("sha256:")


def positive(n):
    return type(n) is int and 0 < n < 2**53


def select(expected, cohorts, run, attempt, source):
    check(positive(run) and positive(attempt) and re.fullmatch(r"[a-f0-9]{40}", source), "Invalid candidate context")
    routes = {}
    for route in expected:
        name, abi, member = (route[key] for key in ("artifact", "platform", "member"))
        check(re.fullmatch(r"(?:(?:linux|darwin|win32)-[a-z0-9-]+)", abi), "Invalid native platform")
        check(re.fullmatch(source + "-" + re.escape(abi) + r"(?:(?:-create-farm)|(?:-plugin-[a-z0-9-]+))?", name), "Invalid native route")
        check(re.fullmatch(r"[A-Za-z0-9_.-]+\.(node|farm)", member) is not None, "Invalid ZIP member")
        check(name not in routes, "Duplicate expected target")
        routes[name] = route
    platforms = {row["platform"] for row in routes.values()}
    check(routes and set(cohorts) == platforms, "Producer platform inventory differs")
    selected, ids = {}, set()
    for abi, cohort in cohorts.items():
        check(cohort["platform"] == abi and cohort["sourceSHA"] == source and
              positive(cohort["runId"]) and cohort["runId"] == run and
              positive(cohort["runAttempt"]) and cohort["runAttempt"] == attempt, "Stale or foreign native cohort: " + abi)
        for row in cohort["rows"]:
            name, artifact_id = row["artifact"], row["artifactId"]
            check(name in routes and routes[name]["platform"] == abi and name not in selected, "Wrong or repeated native target")
            check(positive(artifact_id) and artifact_id not in ids, "Invalid or duplicate native upload ID")
            ids.add(artifact_id)
            selected[name] = (artifact_id, digest(row["artifactDigest"]), routes[name]["member"])
    check(set(routes) == set(selected), "Missing exact producer ZIP ID")
    return selected


def indexed_metadata(client, run, selected):
    expected_ids = {entry[0] for entry in selected.values()}
    exact = {}
    # Read only the current run index. Other same-name attempts are not eligible.
    for page in range(1, 31):
        response = client.get(f"/actions/runs/{run}/artifacts?per_page=100&page={page}")
        rows = response["artifacts"]
        check(isinstance(rows, list) and len(rows) <= 100, "Invalid GitHub ZIP index page")
        for item in rows:
            key = item.get("id")
            if key in expected_ids:
                check(key not in exact, "Repeated explicit ZIP identity in run index")
                exact[key] = item
        if len(rows) < 100:
            check(set(exact) == expected_ids, "Explicit ZIP identity not present in the current run")
            return exact
    raise ValueError("Current run ZIP index exceeded page bound")


def materialize(client, selected, run, attempt, source, pool):
    metadata_by_id = indexed_metadata(client, run, selected)
    pool.mkdir()
    bindings, index = {}, []
    for name, (artifact_id, expected_digest, member) in sorted(selected.items()):
        metadata = metadata_by_id[artifact_id]
        check(type(metadata.get("id")) is int and metadata["id"] == artifact_id and
              metadata.get("name") == name and metadata.get("workflow_run", {}).get("id") == run
              and metadata.get("expired") is False, "Wrong native ZIP identity: " + name)
        archive_size = metadata.get("size_in_bytes")
        check(positive(archive_size) and archive_size <= MAX_ARCHIVE and digest(metadata.get("digest")) == expected_digest,
              "Native ZIP size or digest differs: " + name)
        archive = client.archive(artifact_id)
        archive_hash = hashlib.sha256(archive).hexdigest()
        check(len(archive) == archive_size and archive_hash == expected_digest, "Downloaded native ZIP differs: " + name)
        with zipfile.ZipFile(BytesIO(archive)) as zipped:
            members = zipped.infolist()
            check(len(members) == 1 and members[0].filename == member and members[0].orig_filename == member
                  and stat.S_IFMT(members[0].external_attr >> 16) in [0, stat.S_IFREG]
                  and not members[0].is_dir() and 0 < members[0].file_size <= MAX_ARCHIVE,
                  "Unexpected member in native ZIP: " + name)
            target = pool / name
            target.mkdir()
            payload_hash = hashlib.sha256()
            with zipped.open(members[0]) as src, (target / member).open("xb") as dst:
                while chunk := src.read(1024 * 1024):
                    payload_hash.update(chunk)
                    dst.write(chunk)
        bindings[name] = {"runId": run, "runAttempt": attempt, "sourceSHA": source,
                          "artifactId": artifact_id, "artifactDigest": expected_digest,
                          "downloadArchiveSha256": archive_hash, "payloadSha256": payload_hash.hexdigest()}
        index.append(metadata)
    return bindings, index


def main():
    parser = argparse.ArgumentParser()
    for argument in ["expected", "pool", "bindings", "index"]:
        parser.add_argument(argument, type=Path)
    args = parser.parse_args()
    run, attempt, source = int(os.environ["GITHUB_RUN_ID"]), int(os.environ["GITHUB_RUN_ATTEMPT"]), os.environ["GITHUB_SHA"]
    check(os.environ.get("GITHUB_EVENT_NAME") in ["pull_request", "workflow_dispatch"], "Only PR candidate validation may read bound ZIPs")
    selected = select(json.loads(args.expected.read_text()), json.loads(os.environ["FARM_NATIVE_COHORTS"]), run, attempt, source)
    spec = importlib.util.spec_from_file_location("transport", Path(__file__).with_name("ci-native-evidence.py"))
    transport = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(transport)
    client = transport.GitHubReadOnly(os.environ["GITHUB_REPOSITORY"], os.environ["GH_TOKEN"], allow_archive=True)
    bindings, index = materialize(client, selected, run, attempt, source, args.pool)
    with args.bindings.open("x") as output:
        json.dump(bindings, output)
    with args.index.open("x") as output:
        json.dump({"artifacts": index}, output)
    print(f"Verified {len(bindings)} exact current-attempt native ZIPs")


if __name__ == "__main__":
    main()
