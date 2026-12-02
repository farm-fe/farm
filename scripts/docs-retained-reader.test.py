# cspell:words importlib sigstore
import hashlib
import importlib.util
import json
import io
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

def load(file):
    spec = importlib.util.spec_from_file_location("test_module", Path(__file__).with_name(file))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

reader = load("docs-retained-reader.py")
fixtures = load("docs-retained-attestation.test.py")

class ReaderContracts(unittest.TestCase):
    def setUp(self):
        fake = fixtures.SignerPolicy()
        fake.setUp()
        fake.expected["signerWorkflow"] = fake.expected["callerWorkflow"] = reader.WORKFLOW
        fake.expected["attempt"] = 1
        self.fake = fake
        self.body = json.dumps(fake.receipt).encode()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cli = Path(directory.name) / "gh"
        self.cli.write_bytes(b"fixture cli bytes")
        self.digest = hashlib.sha256(self.cli.read_bytes()).hexdigest()
        self.calls = []

    def invoke(self, args, *, env, **options):
        self.calls.append(args)
        self.assertNotIn("GH_TOKEN", env)
        self.assertNotIn("NODE_AUTH_TOKEN", env)
        self.assertEqual(args[1:3], ["attestation", "verify"])
        self.assertEqual(Path(args[3]).name, reader.policy.SUBJECT)
        self.assertEqual(Path(args[3]).read_bytes(), self.body)
        self.assertEqual(Path(args[args.index("--bundle") + 1]).read_bytes(), b"sigstore fixture")
        result = self.fake.cli(self.body, b"sigstore fixture", args)
        cert = result[0]["verificationResult"]["signature"]["certificate"]
        for key in ("subjectAlternativeName", "buildSignerURI", "buildConfigURI"):
            cert[key] = reader.policy.cert_uri(reader.WORKFLOW)
        cert["runInvocationURI"] = "https://github.com/farm-fe/farm/actions/runs/1234/attempts/1"
        return SimpleNamespace(returncode=0, stdout=json.dumps(result).encode())

    def verify(self, invoke=None):
        return reader.verify_retained_body(self.body, b"sigstore fixture", expected=self.fake.expected,
            provision=lambda call: call(self.cli, self.digest), invoke=invoke or self.invoke)

    def test_executes_fresh_verifier_with_local_exact_subject_and_bundle(self):
        self.assertEqual(self.verify(), self.fake.receipt)
        self.assertEqual(len(self.calls), 1)

    def test_unreviewed_binary_is_rejected_before_subprocess(self):
        self.cli.write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "executable differs"):
            self.verify()
        self.assertEqual(self.calls, [])

    def test_untrusted_signer_and_cryptographic_error_fail_closed(self):
        self.fake.expected["callerWorkflow"] = ".github/workflows/other.yaml"
        with self.assertRaisesRegex(ValueError, "Exact reviewed"):
            self.verify()
        self.fake.expected["callerWorkflow"] = reader.WORKFLOW
        with self.assertRaisesRegex(ValueError, "Cryptographic"):
            self.verify(lambda *args, **kwargs: SimpleNamespace(returncode=1, stdout=b"[]"))

    def test_reviewed_archive_rejects_wrong_digest_and_non_regular_members(self):
        def make_archive(symlink=False):
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w") as archive:
                archive.writestr(reader.policy.SUBJECT, self.body)
                bundle = zipfile.ZipInfo(reader.BUNDLE)
                bundle.create_system = 3
                if symlink:
                    bundle.external_attr = 0o120777 << 16
                archive.writestr(bundle, b"signed bundle")
            return buffer.getvalue()

        regular = make_archive()
        with self.assertRaisesRegex(ValueError, "archive digest differs"):
            reader.reviewed_archive(regular)
        with patch.object(reader, "SIGNER_ARCHIVE_SHA", hashlib.sha256(regular).hexdigest()):
            self.assertEqual(reader.reviewed_archive(regular), (self.body, b"signed bundle"))
        symlink = make_archive(symlink=True)
        with patch.object(reader, "SIGNER_ARCHIVE_SHA", hashlib.sha256(symlink).hexdigest()):
            with self.assertRaisesRegex(ValueError, "Invalid protected Docs archive member"):
                reader.reviewed_archive(symlink)

    def test_durable_archive_matches_independently_reviewed_proof_bytes(self):
        root = Path(__file__).resolve().parent.parent
        calls = []
        # This offline contract only checks exact fixture routing and bytes.
        # In production, verify_archived_proof uses the real pinned CLI.
        def verify(subject, bundle, *, expected):
            calls.append(expected)
            report = reader.policy.validate_receipt(subject, expected)
            self.assertEqual(hashlib.sha256(subject).hexdigest(),
                             "0277f5d43fda6efce20124d9307b215528c73090199f24be76c6dc30ed5e1777")
            self.assertEqual(hashlib.sha256(bundle).hexdigest(),
                             "afc4f934d277d4c4b9a9eb777377cca0f4144f27085345fe5b05ff60b8a63891")
            return report
        proof = reader.verify_archived_proof(root, verify=verify)
        self.assertEqual(calls[0]["runId"], reader.SIGNER_RUN)
        self.assertEqual(proof["kind"], reader.policy.KIND)

if __name__ == "__main__":
    unittest.main()
