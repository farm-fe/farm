"""Read and authenticate a signed run-produced Docs retention receipt."""
# cspell:words importlib sigstore
import hashlib
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(file))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


policy = load("docs_read_policy", "docs-retained-attestation.py")
pinned = load("docs_pinned_cli", "ci-pinned-attestation-cli.py")
WORKFLOW = ".github/workflows/docs-retained-proof.yaml"


def verify_retained_body(body, bundle, *, expected, provision=pinned.with_pinned_cli, invoke=subprocess.run):
    """Verify using a fresh pinned CLI execution, not a stored verifier result."""
    policy.require(expected.get("signerWorkflow") == expected.get("callerWorkflow") == WORKFLOW
                   and expected.get("attempt") == 1, "Exact reviewed Docs retention signer required")

    def verify(raw, signed, flags):
        def call(cli, cli_sha256):
            policy.require(Path(cli).is_file() and not Path(cli).is_symlink()
                           and policy.hex_digest(cli_sha256, 64)
                           and hashlib.sha256(Path(cli).read_bytes()).hexdigest() == cli_sha256,
                           "Verification executable differs")
            with tempfile.TemporaryDirectory(prefix="farm-docs-verifier-home-") as scratch:
                home = Path(scratch)
                subject_file = home / policy.SUBJECT
                bundle_file = home / "docs-pair-retained.sigstore.json"
                subject_file.write_bytes(raw)
                bundle_file.write_bytes(signed)
                env = {"PATH": os.defpath, "HOME": scratch, "GH_CONFIG_DIR": str(home / "config"),
                       "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1", "LANG": "C.UTF-8"}
                command = [str(Path(cli).resolve()), "attestation", "verify", str(subject_file),
                           "--bundle", str(bundle_file), *flags]
                result = invoke(command, capture_output=True, timeout=120, check=False, env=env)
                policy.require(result.returncode == 0 and subject_file.read_bytes() == raw
                               and bundle_file.read_bytes() == signed, "Cryptographic Docs verification failed")
                policy.require(type(result.stdout) is bytes and 0 < len(result.stdout) <= 16 * 1024 * 1024,
                               "Invalid pinned verifier result")
                return policy.strict_json(result.stdout)
        return provision(call)

    return policy.verify_retained_attestation(body, bundle, expected=expected, verify=verify)


# Independently reviewed first protected-main signer execution, not taken
# from the subject, bundle, workflow output, or a saved verification verdict.
SIGNER_SHA = "82e116e9898f5349f7c0b883cf8871d166c4f1d6"
SIGNER_RUN = 46611626322
SIGNER_ARTIFACT = 15469125776
SIGNER_ARCHIVE_SHA = "60f9b49e00b83e86fffb2088aef6c272d2cd32613635182cb0ddb29958ae9103"
BUNDLE = "docs-pair-retained.sigstore.json"


def reviewed_archive(raw):
    """Read only the expected regular ZIP members; never extract to disk."""
    import io
    import stat
    import zipfile
    policy.require(type(raw) is bytes and 0 < len(raw) <= 16 * 1024 * 1024
                   and hashlib.sha256(raw).hexdigest() == SIGNER_ARCHIVE_SHA,
                   "Reviewed protected Docs archive digest differs")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        rows = archive.infolist()
        limits = {policy.SUBJECT: 32768, BUNDLE: 16 * 1024 * 1024}
        policy.require(len(rows) == len(limits) and {row.filename for row in rows} == set(limits),
                       "Unexpected protected Docs archive members")
        for row in rows:
            policy.require(not row.is_dir() and not row.flag_bits & 1
                           and stat.S_IFMT(row.external_attr >> 16) in (0, stat.S_IFREG)
                           and 0 < row.file_size <= limits[row.filename],
                           "Invalid protected Docs archive member")
        return archive.read(policy.SUBJECT), archive.read(BUNDLE)


def reviewed_signing_policy(review):
    frozen = review["frozen"]
    return {"repositoryId": policy.REPOSITORY_ID, "signerWorkflow": WORKFLOW, "callerWorkflow": WORKFLOW,
            "signerSHA": SIGNER_SHA, "runId": SIGNER_RUN, "attempt": 1,
            "originalSourceSHA": frozen["sourceSHA"], "originalSourceTree": frozen["sourceTree"],
            "frozenArtifact": review["producerArtifact"],
            "originalArchives": {row["name"]: {key: row[key] for key in policy.ARCHIVE_FIELDS}
                                 for row in frozen["packages"]}}


def verify_archived_proof(root, *, verify=verify_retained_body):
    """Verify the reviewed signed evidence without admitting any release."""
    releases = root / "docs/releases"
    review = policy.strict_json((releases / "v2-docs-retained-review.json").read_bytes())
    archive = releases / "retained-docs-2.0.0/retained-proof.zip"
    policy.require(archive.is_file() and not archive.is_symlink() and archive.stat().st_size <= 16 * 1024 * 1024,
                   "Missing or invalid durable Docs proof archive")
    subject, bundle = reviewed_archive(archive.read_bytes())
    receipt = verify(subject, bundle, expected=reviewed_signing_policy(review))
    policy.require(receipt == review["observedPublicInstall"], "Signed Docs proof differs from reviewed registry evidence")
    return receipt


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    verify_archived_proof(root)
    print("Verified signed retain-only Docs proof; no release or tag authorization")
