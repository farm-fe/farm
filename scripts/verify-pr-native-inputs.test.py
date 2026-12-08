import hashlib
import importlib.util
from io import BytesIO
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
import unittest
import zipfile

SPEC = importlib.util.spec_from_file_location("bound_inputs", Path(__file__).with_name("verify-pr-native-inputs.py"))
BOUND = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BOUND)

SOURCE = "4cb2ee135904c412862c101b97347ae206756762"
RUN = 47940065452
ATTEMPT = 2
OLD_ID, CURRENT_ID = 16120853029, 16154653898
PLATFORM = "darwin-arm64"
ARTIFACT = SOURCE + "-" + PLATFORM
MEMBER = "farm.darwin-arm64.node"
PAYLOAD = b"fictional native payload"
ROUTE = {"artifact": ARTIFACT, "platform": PLATFORM, "member": MEMBER}


def archive(member=MEMBER, with_extra=False, mode=stat.S_IFREG | 0o644):
    out = BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zipped:
        info = zipfile.ZipInfo(member)
        info.external_attr = mode << 16
        zipped.writestr(info, PAYLOAD)
        if with_extra:
            zipped.writestr("extra", b"not a native artifact")
    return out.getvalue()


def selection(data, **patch):
    cohort = {"platform": PLATFORM, "sourceSHA": SOURCE, "runId": RUN, "runAttempt": ATTEMPT,
              "rows": [{"artifact": ARTIFACT, "artifactId": CURRENT_ID,
                        "artifactDigest": hashlib.sha256(data).hexdigest()}], **patch}
    return BOUND.select([ROUTE], {PLATFORM: cohort}, RUN, ATTEMPT, SOURCE)


def metadata(data, key=CURRENT_ID, **patch):
    return {"name": ARTIFACT, "id": key, "size_in_bytes": len(data), "expired": False,
            "workflow_run": {"id": RUN}, "digest": "sha256:" + hashlib.sha256(data).hexdigest(), **patch}


class Client:
    def __init__(self, data, rows):
        self.data, self.rows, self.downloads = data, rows, []

    def get(self, route):
        assert route == f"/actions/runs/{RUN}/artifacts?per_page=100&page=1"
        return {"artifacts": self.rows}

    def archive(self, key):
        self.downloads.append(key)
        return self.data


class ExactNativeInputsTest(unittest.TestCase):
    def materialize(self, client, selected):
        with TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as tmp:
            pool = Path(tmp) / "pool"
            result = BOUND.materialize(client, selected, RUN, ATTEMPT, SOURCE, pool)
            self.assertEqual((pool / ARTIFACT / MEMBER).read_bytes(), PAYLOAD)
            return result

    def test_duplicate_name_selects_only_the_explicit_new_id(self):
        data = archive()
        for reversed_rows in [False, True]:
            rows = [metadata(archive("previous.node"), OLD_ID), metadata(data)]
            client = Client(data, rows[::-1] if reversed_rows else rows)
            bindings, index = self.materialize(client, selection(data))
            self.assertEqual(client.downloads, [CURRENT_ID])
            self.assertEqual([row["id"] for row in index], [CURRENT_ID])
            self.assertEqual(bindings[ARTIFACT]["runAttempt"], ATTEMPT)
            self.assertEqual(bindings[ARTIFACT]["payloadSha256"], hashlib.sha256(PAYLOAD).hexdigest())

    def test_stale_or_foreign_candidate_fails_before_download(self):
        for key, bad in [("runAttempt", 1), ("runId", RUN + 1), ("sourceSHA", "a"*40),
                         ("platform", "darwin-x64"), ("rows", [])]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                selection(archive(), **{key:bad})

    def test_missing_or_repeated_id_never_falls_back_by_name(self):
        data = archive()
        for rows in [[metadata(data, OLD_ID)], [metadata(data), metadata(data)]]:
            client = Client(data, rows)
            with self.assertRaises(ValueError):
                self.materialize(client, selection(data))
            self.assertEqual(client.downloads, [])

    def test_wrong_expired_or_foreign_index_fails_before_download(self):
        data = archive()
        for patch in [{"name": "native-shadow"}, {"expired": True}, {"workflow_run": {"id": RUN + 1}},
                      {"digest": "sha256:" + "a" * 64}, {"size_in_bytes": 0}]:
            client = Client(data, [metadata(data, **patch)])
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.materialize(client, selection(data))
            self.assertEqual(client.downloads, [])

    def test_archive_tampering_or_wrong_zip_member_fails_closed(self):
        good = archive()
        tampered = bytearray(good)
        tampered[-5] ^= 1
        cases = [(good, bytes(tampered))]
        for data in [archive("../elsewhere.node"), archive(with_extra=True), archive(mode=stat.S_IFLNK | 0o777)]:
            cases.append((data, data))
        for expected, actual in cases:
            with self.assertRaises(ValueError):
                self.materialize(Client(actual, [metadata(expected)]), selection(expected))


if __name__ == "__main__":
    unittest.main()
