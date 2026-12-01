# cspell:words importlib npmrc
"""Assemble a Docs retention subject and predicate after independent verification.

This is a pure adapter, not a runner or signer. The caller must enforce the
protected main push identity, and authenticate the two callbacks separately.
No committed receipt, npm credential or arbitrary signable subject is accepted.
"""
import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "docs_retention_policy", Path(__file__).with_name("docs-retained-attestation.py")
)
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)


def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")


def prepare_signing_request(*, expected, read_producer, read_public):
    source = {"sourceSHA": expected["originalSourceSHA"], "sourceTree": expected["originalSourceTree"]}
    artifact = expected["frozenArtifact"]
    original = read_producer(dict(artifact), **source)
    policy.require(
        original == {
            "schemaVersion": 1,
            "kind": "docs-frozen-pair-v1",
            **source,
            "packages": [
                {"name": name, "version": "2.0.0", **expected["originalArchives"][name]}
                for name in policy.PAIR
            ],
        },
        "Authenticated producer differs from the exact reviewed Docs pair",
    )
    # The caller re-resolves the exact two versions in a fresh install,
    # compares their public tarball bytes, and normalizes metadata fields.
    subject = canonical(read_public(original))
    policy.validate_receipt(subject, expected)
    predicate = canonical({"schemaVersion": 1, "kind": policy.KIND, "frozenArtifact": artifact})
    return subject, predicate


def require_main_push(environment, commit):
    workflow = ".github/workflows/docs-retained-proof.yaml"
    values = {
        "GITHUB_ACTIONS": "true",
        "GITHUB_EVENT_NAME": "push",
        "GITHUB_REPOSITORY": policy.REPOSITORY,
        "GITHUB_REPOSITORY_ID": str(policy.REPOSITORY_ID),
        "GITHUB_REF": policy.REF,
        "GITHUB_REF_PROTECTED": "true",
        "GITHUB_RUN_ATTEMPT": "1",
        "GITHUB_WORKFLOW_REF": policy.REPOSITORY + "/" + workflow + "@" + policy.REF,
        "GITHUB_WORKFLOW_SHA": commit,
        "GITHUB_SHA": commit,
        "RUNNER_ENVIRONMENT": "github-hosted",
    }
    policy.require(policy.hex_digest(commit, 40) and all(environment.get(k) == v for k, v in values.items()),
                   "Docs retention verification requires exact first-attempt protected main push")
    return workflow


def main():
    import os
    import subprocess
    import tempfile
    from types import SimpleNamespace

    def command(*args):
        return subprocess.check_output(args, text=True, timeout=20).strip()

    commit = command("git", "rev-parse", "HEAD")
    workflow = require_main_push(os.environ, commit)
    review = policy.strict_json(Path("docs/releases/v2-docs-retained-review.json").read_bytes())
    policy.require(review["kind"] == "docs-retained-baseline-review-v1"
                   and review["publicationAuthorized"] is False and review["retentionAttestation"] is None,
                   "Retain-only review required")
    writer_spec = importlib.util.spec_from_file_location("docs_original_writer", Path(__file__).with_name("temporary-new-packages.py"))
    writer = importlib.util.module_from_spec(writer_spec)
    writer_spec.loader.exec_module(writer)
    source = review["frozen"]
    artifact = review["producerArtifact"]
    signed = {
        "repositoryId": policy.REPOSITORY_ID,
        "signerWorkflow": workflow,
        "callerWorkflow": workflow,
        "signerSHA": commit,
        "originalSourceSHA": source["sourceSHA"],
        "originalSourceTree": source["sourceTree"],
        "runId": int(os.environ["GITHUB_RUN_ID"]),
        "attempt": 1,
        "frozenArtifact": artifact,
        "originalArchives": {
            row["name"]: {key: row[key] for key in policy.ARCHIVE_FIELDS} for row in source["packages"]
        },
    }
    policy.require(artifact["attempt"] == 1 and command("git", "rev-parse", source["sourceSHA"] + "^{tree}")
                   == source["sourceTree"], "Original Docs source tree differs")
    subprocess.run(["git", "merge-base", "--is-ancestor", source["sourceSHA"], commit], check=True, timeout=20)
    token = os.environ.pop("GH_TOKEN", "")
    transport = writer.entry.evidence.transport_module.GitHubReadOnly(policy.REPOSITORY, token, allow_archive=True)
    branch = transport.get("/branches/main")
    policy.require(branch["protected"] is True and branch["commit"]["sha"] == commit,
                   "Protected main changed before independent verification")
    checked = {}

    def read_producer(binding, **fixed_source):
        receipt, rows, archives = writer.read_docs_candidate(
            transport, binding["runId"], binding["artifactId"], binding["artifactSha256"],
            fixed_source["sourceSHA"], fixed_source["sourceTree"],
        )
        checked.update(rows=rows, archives=archives)
        return receipt

    def read_public(receipt):
        with tempfile.TemporaryDirectory(prefix="docs-retention-public-") as scratch:
            home = Path(scratch)
            global_config = home / "global.npmrc"
            global_config.write_text("", encoding="utf-8")
            # Construct only the read-only npm install inputs; never instantiate
            # a credential-bearing writer or inherit the GitHub token in npm.
            env = {"PATH": os.environ.get("PATH", os.defpath), "HOME": scratch,
                   # cspell:ignore GLOBALCONFIG
                   "NPM_CONFIG_GLOBALCONFIG": str(global_config), "npm_config_cache": str(home / "cache"),
                   "npm_config_ignore_scripts": "true", "npm_config_update_notifier": "false"}
            probe = ("import {resolveNpmCli} from './scripts/v2-npm-cli.mjs';"
                     "console.log(JSON.stringify({node:process.execPath,cli:resolveNpmCli()}));")
            result = subprocess.run(["node", "--input-type=module", "-e", probe], env=env,
                                    check=True, capture_output=True, text=True, timeout=15)
            npm = json.loads(result.stdout)
            public = SimpleNamespace(node=npm["node"], cli=npm["cli"], env=env, scratch=SimpleNamespace(name=scratch))
            installed = writer.NewPackageWriter.install_docs(public, checked["rows"], checked["archives"], midpoint=False)
        registry = writer.best.selector.Registry()
        proof = writer.docs.verify_pair(receipt, {**receipt, "kind": "docs-public-install-v1", "packages": installed},
                                        expected_source_sha=source["sourceSHA"],
                                        expected_source_tree=source["sourceTree"], lookup=registry.lookup)
        policy.require(proof == review["observedPublicInstall"], "Independent fresh npm proof differs from review")
        return proof

    subject, predicate = prepare_signing_request(expected=signed, read_producer=read_producer, read_public=read_public)
    output = Path("docs-retention-output")
    output.mkdir()
    (output / policy.SUBJECT).write_bytes(subject)
    (output / "predicate.json").write_bytes(predicate)


if __name__ == "__main__":
    main()
