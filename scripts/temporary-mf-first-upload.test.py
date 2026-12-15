"""Offline contract for the fixed-scope MF first upload; synthetic data only, no credentials or registry writes."""
# cspell:words importlib packument tarfile oidc kwdefaults
import copy
import gzip
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import urllib.error
import zipfile

spec = importlib.util.spec_from_file_location('mf_first_upload_tests', Path(__file__).with_name('temporary-mf-first-upload.py'))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

SOURCE, TREE = 'a' * 40, 'b' * 40
LATER, LATER_TREE = 'c' * 40, 'd' * 40  # synthetic later handoff commit on main
PRODUCER, CURRENT, ARTIFACT, BUNDLE_JOB = 10, 20, 30, 200
PROVENANCE = {'dist': {'attestations': {'provenance': {'predicateType': m.PROVENANCE_PREDICATE}}}}


def tgz(**fields):
    metadata = {'name': m.NAME, 'version': m.VERSION, 'license': 'MIT',
                'repository': {'type': 'git', 'url': 'https://github.com/farm-fe/farm',
                               'directory': 'rust-plugins/module-federation'}, **fields}
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode='w', format=tarfile.USTAR_FORMAT) as output:
        body = json.dumps(metadata).encode()
        member = tarfile.TarInfo('package/package.json')
        member.size = len(body)
        output.addfile(member, io.BytesIO(body))
    return gzip.compress(stream.getvalue(), mtime=0)


class Fixture(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(); self.addCleanup(scratch.cleanup)
        self.output = Path(scratch.name) / 'results.json'
        self.tgz = tgz()
        self.legal = {abi: json.dumps({'abi': abi}).encode() for abi in m.ABIS}
        self.receipt = {'schemaVersion': 1, 'name': m.NAME, 'version': m.VERSION, 'file': m.TARBALL,
            'sha256': hashlib.sha256(self.tgz).hexdigest(), 'size': len(self.tgz), 'sourceCommit': SOURCE,
            'sourceTree': TREE, 'run': {'runId': str(PRODUCER), 'runAttempt': '1'}, 'toolchainSha256': 'c' * 64,
            'lockSha256': 'd' * 64, 'unpackedSize': 1, 'licenseReviewComplete': False,
            'publicationAuthorized': False, 'published': False,
            'native': [{'abi': abi, 'sourceCommit': SOURCE, 'sourceTree': TREE,
                        'legalInputsSha256': hashlib.sha256(self.legal[abi]).hexdigest()} for abi in m.ABIS]}
        self.extra = {}
        self.current = (SOURCE, TREE)
        self.build_zip()
        self.runs =[{'id': CURRENT, 'run_attempt': 1, 'head_sha': SOURCE, 'status': 'in_progress', 'display_title': m.DRY_TITLE}]
        self.routes = {
            '/git/commits/' + SOURCE: {'sha': SOURCE, 'tree': {'sha': TREE}},
            '/branches/main': {'name': 'main', 'protected': True, 'commit': {'sha': SOURCE}},
            '/actions/workflows/mf-first-upload-publish.yaml/runs?branch=main&event=workflow_dispatch&per_page=100':
                {'total_count': 1, 'workflow_runs': self.runs},
        }
        self.producer_attempts(1)
        self.proofs, self.provided = 1, []
        self.env = {'GITHUB_ACTIONS': 'true', 'GITHUB_REPOSITORY': 'farm-fe/farm', 'GITHUB_REPOSITORY_ID': '507542208',
            'GITHUB_REF': 'refs/heads/main', 'GITHUB_REF_PROTECTED': 'true', 'GITHUB_EVENT_NAME': 'workflow_dispatch',
            'GITHUB_WORKFLOW_REF': 'farm-fe/farm/' + m.WORKFLOW + '@refs/heads/main', 'GITHUB_WORKFLOW_SHA': SOURCE,
            'GITHUB_SHA': SOURCE, 'GITHUB_RUN_ATTEMPT': '1', 'RUNNER_ENVIRONMENT': 'github-hosted', 'GITHUB_JOB': 'publish-mf',
            'GITHUB_RUN_ID': str(CURRENT), 'MF_PRODUCER_RUN': str(PRODUCER), 'MF_PRODUCER_ATTEMPT': '1',
            'MF_ARTIFACT_ID': str(ARTIFACT)}
        self.sync_digest()
        self.registry = {'name': m.NAME, 'dist-tags': {'latest': m.PREVIOUS},
                         'versions': {m.PREVIOUS: copy.deepcopy(PROVENANCE)}}
        self.registry['versions'][m.PREVIOUS]['dist']['integrity'] = m.PREVIOUS_INTEGRITY
        self.public_sha = None
        self.transport = SimpleNamespace(get=self.get, archive=lambda _: self.zipped)
        self.reader = SimpleNamespace(json=self.packument)

    def build_zip(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, 'w') as zipped:
            zipped.writestr(m.TARBALL, self.tgz)
            zipped.writestr('receipt.json', json.dumps(self.receipt))
            for abi, body in self.legal.items():
                zipped.writestr('legal-inputs-' + abi + '.json', body)
            for name, body in self.extra.items():
                zipped.writestr(name, body)
        self.zipped = data.getvalue()

    def producer_attempts(self, latest, origin=1):
        """A main push run of the MF producer; the bundle uploaded in `origin` and is carried to `latest`."""
        repo = {'id': 507542208, 'full_name': 'farm-fe/farm'}
        def run(attempt):
            return {'id': PRODUCER, 'run_attempt': attempt, 'path': m.PRODUCER, 'event': 'push', 'head_sha': SOURCE,
                    'head_branch': 'main', 'status': 'completed', 'conclusion': 'success',
                    'repository': repo, 'head_repository': {'id': 507542208}}
        for attempt in range(1, latest + 1):
            bundle = {'id': BUNDLE_JOB, 'run_id': PRODUCER, 'run_attempt': attempt, 'head_sha': SOURCE, 'name': 'bundle',
                      'status': 'completed', 'conclusion': 'success',
                      'steps': [{'name': 'Upload MF one-package candidate', 'status': 'completed', 'conclusion': 'success'}]}
            jobs = [bundle] + [{'name': name, 'status': 'completed', 'conclusion': 'success'} for name in m.CONSUMER_JOBS]
            self.routes[f'/actions/runs/{PRODUCER}/attempts/{attempt}'] = run(attempt)
            self.routes[f'/actions/runs/{PRODUCER}/attempts/{attempt}/jobs?per_page=100&page=1'] = {'jobs': jobs}
        self.routes[f'/actions/runs/{PRODUCER}'] = run(latest)
        self.origin = origin

    def sync_digest(self):
        digest = hashlib.sha256(self.zipped).hexdigest()
        name = f'mf-one-package-candidate-{SOURCE}-{self.origin}'
        self.env['MF_ARTIFACT_SHA256'] = digest
        self.routes[f'/actions/artifacts/{ARTIFACT}'] = {'id': ARTIFACT, 'name': name,
            'digest': 'sha256:' + digest, 'expired': False, 'size_in_bytes': len(self.zipped),
            'workflow_run': {'id': PRODUCER, 'head_sha': SOURCE, 'head_branch': 'main',
                             'repository_id': 507542208, 'head_repository_id': 507542208}}
        # The row the existing signer would have signed (shape of build_manifest_from_fixed_outputs).
        self.signed = {'cell': 'bundle', 'producer': 'bundle', 'jobId': BUNDLE_JOB, 'originAttempt': self.origin,
                       'uploadStep': 'Upload MF one-package candidate', 'artifactId': ARTIFACT,
                       'artifactDigest': 'sha256:' + digest, 'artifactName': name}

    def get(self, route):
        if '/artifacts?' in route:
            rows = [{'id': 400, 'name': route.rsplit('name=', 1)[1]}] * self.proofs
            return {'total_count': len(rows), 'artifacts': rows}
        return copy.deepcopy(self.routes[route])

    def provider(self, transport, run, source, scope):
        # Offline stand-in for verified_run's pinned-CLI signature check only (as in release-provenance-mf.test.py);
        # the expected policy, run identity, producer job, upload step and artifact checks all stay real.
        self.provided.append((scope, source, run['run_attempt']))
        return m.provenance.expected_policy(run, source, scope), {'bundle': copy.deepcopy(self.signed)}

    def packument(self, url):
        if self.registry is None:
            raise urllib.error.HTTPError(url, 404, 'Not Found', {}, None)
        return copy.deepcopy(self.registry)

    def publish_registry(self):
        self.registry = {'name': m.NAME, 'versions': {m.VERSION: copy.deepcopy(PROVENANCE)}}
        self.public_sha = hashlib.sha256(self.tgz).hexdigest()

    def submit_mode(self):
        self.runs[0]['display_title'] = m.SUBMIT_TITLE
        self.env.update(GITHUB_ACTOR_ID='8372439', CONFIRM_PUBLICATION='true', ACTIONS_ID_TOKEN_REQUEST_URL='https://token.invalid', ACTIONS_ID_TOKEN_REQUEST_TOKEN='synthetic-oidc')

    def pin(self, **changes):
        """A clearly synthetic reviewed pin of the fixture's one build."""
        return {'sourceSHA': SOURCE, 'sourceTree': TREE, 'run': PRODUCER, 'attempt': self.origin, 'artifactId': ARTIFACT,
                'artifactSha256': self.env['MF_ARTIFACT_SHA256'], **changes}

    def advance_main(self, files=('scripts/temporary-mf-first-upload.py',)):
        """A later reviewed handoff commit is now protected main; the one build stays at SOURCE."""
        self.current = (LATER, LATER_TREE)
        self.env.update(GITHUB_SHA=LATER, GITHUB_WORKFLOW_SHA=LATER)
        self.runs[0]['head_sha'] = LATER
        self.routes['/git/commits/' + LATER] = {'sha': LATER, 'tree': {'sha': LATER_TREE}}
        self.routes['/branches/main']['commit']['sha'] = LATER
        self.routes[f'/compare/{SOURCE}...{LATER}'] = {'status': 'ahead', 'ahead_by': 1, 'behind_by': 0,
            'base_commit': {'sha': SOURCE}, 'merge_base_commit': {'sha': SOURCE},
            'files': [{'filename': name, 'status': 'modified'} for name in files]}

    def go(self, token=None, *, submit=False, make_writer=None, pin=None):
        def no_writer(*_):
            raise AssertionError('No writer may be constructed')
        return m.run(self.env, self.output, token, submit=submit, git=lambda: list(self.current), transport=self.transport,
                     reader=self.reader, verify=lambda row: self.public_sha == row['archiveSha256'],
                     make_writer=make_writer or no_writer, sleep=lambda _: None,
                     proof_provider=self.provider, pin=pin)


class MfFirstUpload(Fixture):
    def test_dry_run_verifies_everything_and_never_constructs_a_writer(self):
        report = self.go()
        self.assertEqual(report['package']['status'], 'eligible')
        self.assertIn('--provenance', report['wouldRun'])
        self.assertNotIn('--provenance=false', report['wouldRun'])
        self.assertEqual(report['trustedPublisherBinding']['workflow'], '.github/workflows/mf-first-upload-publish.yaml')
        self.assertEqual(json.loads(self.output.read_text())['success'], True)

    def test_dry_run_refuses_a_token(self):
        with self.assertRaises(ValueError):
            self.go('synthetic')

    def test_submit_publishes_once_with_provenance_through_the_token_writer(self):
        self.submit_mode()
        calls = []
        def fake_run(argv, **options):
            if '--input-type=module' in argv:
                return SimpleNamespace(stdout=json.dumps({'node': '/fake/node', 'cli': '/fake/npm-cli.js'}), returncode=0)
            calls.append((list(argv), options))
            self.publish_registry()
            return SimpleNamespace(returncode=0, stdout=b'', stderr=b'')
        # Isolation only: the writer's registry reader is replaced (no socket, no Actions environment),
        # and every external command goes through fake_run.
        with mock.patch.object(m.entry.evidence.registry_module, 'RegistryReadOnly', lambda *_, **__: SimpleNamespace()), \
             mock.patch('subprocess.run', fake_run):
            report = self.go('synthetic', submit=True, make_writer=m.ProvenanceWriter)
        self.assertEqual(report['package']['status'], 'published')
        self.assertEqual(len(calls), 1)
        argv, options = calls[0]
        self.assertEqual(argv[:3], ['/fake/node', '/fake/npm-cli.js', 'publish'])
        self.assertIn('--provenance', argv)
        self.assertNotIn('--provenance=false', argv)
        self.assertEqual(argv[argv.index('--tag') + 1], 'latest')
        self.assertEqual(options['env']['NODE_AUTH_TOKEN'], 'synthetic')
        self.assertEqual(options['env']['ACTIONS_ID_TOKEN_REQUEST_TOKEN'], 'synthetic-oidc')
        self.assertNotIn('GH_TOKEN', options['env'])

    def test_submit_without_oidc_request_refuses_before_any_writer(self):
        self.submit_mode()
        del self.env['ACTIONS_ID_TOKEN_REQUEST_TOKEN']
        with self.assertRaises(ValueError):
            self.go('synthetic', submit=True)

    def test_existing_exact_version_with_provenance_is_already_published_without_upload(self):
        self.publish_registry()
        self.submit_mode()
        report = self.go('synthetic', submit=True)
        self.assertEqual(report['package']['status'], 'already-published')

    def test_existing_name_without_version_wrong_bytes_or_provenance_is_refused(self):
        cases = {'name only': lambda: setattr(self, 'registry', {'name': m.NAME, 'versions': {'1.0.0': {}}}),
                 'different bytes': lambda: (self.publish_registry(), setattr(self, 'public_sha', 'e' * 64)),
                 'no provenance': lambda: (self.publish_registry(),
                                           self.registry['versions'].__setitem__(m.VERSION, {'dist': {}}))}
        for label, arrange in cases.items():
            with self.subTest(label):
                self.registry, self.public_sha = None, None
                arrange()
                with self.assertRaises(ValueError):
                    self.go()

    def test_reads_the_signed_bundle_of_the_exact_main_push_by_run_attempt_id_and_role(self):
        report = self.go()
        self.assertEqual(self.provided, [('mf', {'sha': SOURCE, 'tree': TREE}, 1)])
        self.assertEqual((report['producerRun'], report['producerAttempt'], report['artifactId']), (PRODUCER, 1, ARTIFACT))
        self.assertEqual(report['artifactSHA256'], self.signed['artifactDigest'].removeprefix('sha256:'))

    def test_rerun_keeps_the_original_signed_upload_attempt(self):
        self.producer_attempts(2, origin=1); self.sync_digest()
        report = self.go()
        self.assertEqual(self.provided, [('mf', {'sha': SOURCE, 'tree': TREE}, 2)])
        self.assertEqual(report['producerAttempt'], 1)

    def test_producer_must_be_a_completed_successful_main_push_of_the_mf_workflow(self):
        identity = {'event': 'workflow_dispatch', 'head_branch': 'topic', 'path': '.github/workflows/ci.yaml', 'head_sha': 'f' * 40}
        latest_only = {'conclusion': 'failure', 'status': 'in_progress'}  # overall outcome is read from the latest run view
        for key, value in {**identity, **latest_only}.items():
            for route in (f'/actions/runs/{PRODUCER}', *([f'/actions/runs/{PRODUCER}/attempts/1'] if key in identity else [])):
                with self.subTest(key=key, route=route):
                    self.setUp()
                    self.routes[route][key] = value
                    with self.assertRaises(ValueError):
                        self.go()

    def test_manual_dispatch_build_is_never_accepted_even_if_otherwise_exact(self):
        for route in (f'/actions/runs/{PRODUCER}', f'/actions/runs/{PRODUCER}/attempts/1'):
            self.routes[route]['event'] = 'workflow_dispatch'
        with self.assertRaises(ValueError):
            self.go()
        self.assertEqual(self.provided, [])

    def test_seal_negatives_refuse_before_reading_bytes(self):
        jobs = lambda: self.routes[f'/actions/runs/{PRODUCER}/attempts/1/jobs?per_page=100&page=1']['jobs']
        cases = {
            'no signed MF proof': (lambda: setattr(self, 'proofs', 0), 'no trusted signed producer'),
            'ambiguous proof': (lambda: setattr(self, 'proofs', 2), 'ambiguous'),
            'proof binds another artifact': (lambda: self.signed.update(artifactId=ARTIFACT + 1), 'replacement bytes'),
            'proof binds another digest': (lambda: self.signed.update(artifactDigest='sha256:' + '0' * 64), 'differs'),
            'proof names another producer job': (lambda: self.signed.update(producer='clean-consumers'), None),
            'proof names another upload step': (lambda: self.signed.update(uploadStep='Upload candidate'), None),
            'proof names another job id': (lambda: self.signed.update(jobId=BUNDLE_JOB + 1), 'producer differs'),
            'upload step failed': (lambda: jobs()[0]['steps'][0].update(conclusion='failure'), None),
            'bundle job failed': (lambda: jobs()[0].update(conclusion='failure'), None),
            'a clean consumer failed': (lambda: jobs()[1].update(conclusion='failure'), None),
            'artifact from another source': (lambda: self.routes[f'/actions/artifacts/{ARTIFACT}'].update(
                name='mf-one-package-candidate-' + 'f' * 40 + '-1'), None),
            'artifact expired': (lambda: self.routes[f'/actions/artifacts/{ARTIFACT}'].update(expired=True), None),
            'attempt input differs from signed origin': (lambda: self.env.update(MF_PRODUCER_ATTEMPT='2'), None),
            'attempt input missing': (lambda: self.env.pop('MF_PRODUCER_ATTEMPT'), None),
        }
        for label, (arrange, message) in cases.items():
            with self.subTest(label):
                self.setUp()
                archived = []
                self.transport.archive = lambda identity: archived.append(identity) or self.zipped
                arrange()
                with self.assertRaisesRegex(ValueError, message or ''):
                    self.go()
                self.assertEqual(archived, [], 'no artifact bytes may be read before the seal is accepted')

    def test_later_attempt_input_with_an_earlier_signed_origin_is_refused(self):
        self.producer_attempts(2, origin=1); self.sync_digest()
        self.env['MF_PRODUCER_ATTEMPT'] = '2'
        with self.assertRaisesRegex(ValueError, 'Signed MF producer attempt differs'):
            self.go()

    def test_production_reader_uses_the_pinned_signature_verifier_not_a_seam(self):
        calls = []
        def verified_run(transport, run, source, scope, **_):
            calls.append(scope); raise ValueError('pinned verifier reached')
        with mock.patch.object(m.provenance, 'verified_run', verified_run):
            with self.assertRaisesRegex(ValueError, 'pinned verifier reached'):
                m.read_producer(self.transport, PRODUCER, 1, ARTIFACT, self.env['MF_ARTIFACT_SHA256'], SOURCE, TREE)
        self.assertEqual(calls, ['mf'])
        self.assertIsNone(m.run.__kwdefaults__['proof_provider'])

    def test_artifact_and_receipt_tampering_is_refused(self):
        cases = {'extra member': lambda: self.extra.update({'extra.txt': b'x'}),
                 'receipt archive digest': lambda: self.receipt.update(sha256='0' * 64),
                 'receipt producer run': lambda: self.receipt.update(run={'runId': '11', 'runAttempt': '1'}),
                 'receipt source tree': lambda: self.receipt.update(sourceTree='0' * 40),
                 'legal input swapped': lambda: self.legal.update({'linux-x64-gnu': b'{}'}),
                 'private manifest': lambda: setattr(self, 'tgz', tgz(private=True))}
        for label, arrange in cases.items():
            with self.subTest(label):
                self.setUp()
                arrange()
                if label == 'private manifest':
                    self.receipt.update(sha256=hashlib.sha256(self.tgz).hexdigest(), size=len(self.tgz))
                self.build_zip(); self.sync_digest()
                with self.assertRaises(ValueError):
                    self.go()
        with self.subTest('digest input differs'):
            self.setUp()
            self.env['MF_ARTIFACT_SHA256'] = '0' * 64
            with self.assertRaises(ValueError):
                self.go()

    def test_current_run_and_main_guards(self):
        cases = {'workflow ref': lambda: self.env.update(GITHUB_WORKFLOW_REF='farm-fe/farm/' + m.WORKFLOW + '@refs/heads/topic'),
                 'rerun': lambda: self.env.update(GITHUB_RUN_ATTEMPT='2'),
                 'unprotected': lambda: self.env.update(GITHUB_REF_PROTECTED='false'),
                 'main moved': lambda: self.routes['/branches/main']['commit'].update(sha='f' * 40),
                 'previous submission': lambda: (self.submit_mode(), self.runs.append(
                     {'id': 19, 'display_title': m.SUBMIT_TITLE}),
                     self.routes[next(r for r in self.routes if r.startswith('/actions/workflows/'))].update(total_count=2))}
        for label, arrange in cases.items():
            with self.subTest(label):
                self.setUp()
                arrange()
                token, submit = ('synthetic', True) if label == 'previous submission' else (None, False)
                with self.assertRaises(ValueError):
                    self.go(token, submit=submit)

    def test_failure_after_upload_started_is_unconfirmed_and_not_retried(self):
        self.submit_mode()
        attempts = []
        class Writer:
            def __init__(self, *_): pass
            def publish_with_provenance(self, row, body, oidc, before_submit):
                before_submit(); attempts.append(1); raise RuntimeError('lost response')
            def close(self): pass
        with self.assertRaisesRegex(ValueError, 'never retry'):
            self.go('synthetic', submit=True, make_writer=Writer)
        self.assertEqual(attempts, [1])
        self.assertEqual(json.loads(self.output.read_text())['package']['status'], 'upload-outcome-unconfirmed')

    def test_legacy_no_provenance_publish_is_unavailable(self):
        writer = object.__new__(m.ProvenanceWriter)
        with self.assertRaises(ValueError):
            writer.publish({'name': m.NAME}, b'')

    def test_workflow_publication_is_owner_only_with_explicit_opt_in(self):
        workflow = (Path(__file__).parent.parent / m.WORKFLOW).read_text()
        self.assertIn('workflow_dispatch:', workflow)
        self.assertIn('MF_PRODUCER_ATTEMPT: ${{ inputs.producer_attempt }}', workflow)
        self.assertNotIn('PRODUCER_GUARD', (Path(__file__).parent / 'temporary-mf-first-upload.py').read_text())
        self.assertNotIn('pull_request', workflow)
        self.assertNotIn('\n  push:', workflow)
        self.assertIn('id-token: write', workflow)
        self.assertEqual(workflow.count('secrets.'), 1)
        self.assertIn("inputs.confirm_publication && secrets.NPM_BYPASS_2FA_TOKEN || ''", workflow)
        self.assertIn("github.actor_id == '8372439'", workflow)
        self.assertIn("github.ref_protected && github.run_attempt == 1", workflow)
        self.assertIn('default: false', workflow)
        self.assertIn(m.SUBMIT_TITLE, workflow)
        self.assertNotIn("default: '", workflow)
        self.assertIn(m.VERSION, workflow)
        self.assertIn('permissions: {}', workflow)
        self.assertNotIn('contents: write', workflow)
        self.assertNotIn('--provenance=false', workflow)
        self.assertNotIn('environment:', workflow)
        self.assertIn('group: farm-independent-release', workflow)
        self.assertIn('persist-credentials: false', workflow)
        self.assertIn(m.DRY_TITLE, workflow)
        self.assertIn('\n  publish-mf:\n', workflow)
    def test_other_actor_or_missing_confirmation_refused_before_reading_producer(self):
        for key, value in [('GITHUB_ACTOR_ID', '0'), ('CONFIRM_PUBLICATION', 'false')]:
            self.submit_mode()
            self.env[key] = value
            with self.assertRaisesRegex(ValueError, 'designated owner'):
                self.go('synthetic', submit=True)
            self.assertEqual(self.provided, [])


class MfPinnedBuild(Fixture):
    """The one signed build at SOURCE stays usable after a reviewed handoff commit LATER advances main."""

    def test_patch_requires_exact_predecessor(self):
        original = self.registry
        for bad in [None, {'name': m.NAME}, {**original, 'dist-tags': {'latest': '2.0.2'}},
                    {**original, 'versions': {m.PREVIOUS: PROVENANCE}}]:
            self.registry = bad
            with self.assertRaises(ValueError):
                self.go()

    def test_current_main_artifact_selected_without_old_release_defaults(self):
        self.assertIsNone(m.run.__kwdefaults__['pin'])
        self.assertEqual(m.VERSION, '2.0.1')
        self.assertEqual(self.go()['buildSourceSHA'], SOURCE)

    def test_unpinned_run_never_accepts_a_build_of_an_older_commit(self):
        self.advance_main()
        with self.assertRaises(ValueError):
            self.go()
        self.assertEqual(self.provided, [])

    def test_exact_pinned_build_is_used_after_main_advances_without_a_second_build(self):
        self.advance_main()
        seen = []
        get = self.transport.get
        self.transport.get = lambda route: seen.append(route) or get(route)
        report = self.go(pin=self.pin())
        self.assertEqual((report['sourceSHA'], report['buildSourceSHA'], report['buildSourceTree'], report['pinned']),
                         (LATER, SOURCE, TREE, True))
        self.assertEqual(self.provided, [('mf', {'sha': SOURCE, 'tree': TREE}, 1)])
        self.assertIn(f'/compare/{SOURCE}...{LATER}', seen)
        # Only the pinned run is read: no discovery of other or newer producer runs.
        runs = {route.split('/')[3] for route in seen if route.startswith('/actions/runs/')}
        self.assertEqual(runs, {str(PRODUCER)})
        self.assertFalse(any('/actions/workflows/mf-bundle-candidate' in route for route in seen))

    def test_current_main_waits_for_replication_without_a_second_upload(self):
        self.submit_mode()
        calls = []
        class Writer:
            def __init__(self, *_): pass
            def publish_with_provenance(inner, row, body, oidc, before_submit):
                before_submit()
                calls.append(row['version'])
            def close(inner): pass
        observations = []
        def delayed_read(url):
            if calls:
                observations.append(url)
                if len(observations) == 9:
                    self.publish_registry()
            return self.packument(url)
        self.reader.json = delayed_read
        report = self.go('synthetic', submit=True, make_writer=Writer)
        self.assertEqual(report['package']['status'], 'published')
        self.assertEqual(calls, ['2.0.1'])
        self.assertEqual(len(observations), 9)

    def test_pinned_submit_publishes_the_original_bytes_once(self):
        self.advance_main()
        self.submit_mode()
        calls = []
        class Writer:
            def __init__(self, *_): pass
            def publish_with_provenance(inner, row, body, oidc, before_submit):
                before_submit(); calls.append(hashlib.sha256(body).hexdigest()); self.publish_registry()
            def close(inner): pass
        report = self.go('synthetic', submit=True, make_writer=Writer, pin=self.pin())
        self.assertEqual(report['package']['status'], 'published')
        self.assertEqual(calls, [hashlib.sha256(self.tgz).hexdigest()])

    def test_selected_build_must_equal_the_reviewed_pin(self):
        self.advance_main()
        replacements = {'other run': {'MF_PRODUCER_RUN': '11'}, 'other attempt': {'MF_PRODUCER_ATTEMPT': '2'},
                        'other artifact': {'MF_ARTIFACT_ID': str(ARTIFACT + 1)}, 'other digest': {'MF_ARTIFACT_SHA256': 'e' * 64}}
        for label, change in replacements.items():
            with self.subTest(label):
                pin = self.pin()
                self.env.update(change)
                with self.assertRaisesRegex(ValueError, 'differs from the reviewed pin'):
                    self.go(pin=pin)
                self.assertEqual(self.provided, [])
                self.setUp(); self.advance_main()

    def test_unapproved_or_malformed_pins_are_refused(self):
        self.advance_main()
        pins = {'pin of a newer commit': self.pin(sourceSHA=LATER, sourceTree=LATER_TREE),
                'unknown older commit': self.pin(sourceSHA='e' * 40),
                'wrong tree': self.pin(sourceTree='f' * 40),
                'extra key': {**self.pin(), 'note': 'x'},
                'missing key': {key: value for key, value in self.pin().items() if key != 'artifactSha256'},
                'string run': self.pin(run=str(PRODUCER)),
                'uppercase sha': self.pin(sourceSHA=SOURCE.upper())}
        self.routes['/git/commits/' + 'e' * 40] = {'sha': 'e' * 40, 'tree': {'sha': 'f' * 40}}
        for label, pin in pins.items():
            with self.subTest(label), self.assertRaises(ValueError):
                self.go(pin=pin)
        self.assertEqual(self.provided, [])

    def test_pinned_build_off_main_history_or_stale_is_refused(self):
        compare = f'/compare/{SOURCE}...{LATER}'
        cases = {
            'diverged': lambda: self.routes[compare].update(status='diverged'),
            'behind': lambda: self.routes[compare].update(status='behind', behind_by=1),
            'identical yet different commits': lambda: self.routes[compare].update(status='identical'),
            'other merge base': lambda: self.routes[compare]['merge_base_commit'].update(sha='e' * 40),
            'other base': lambda: self.routes[compare]['base_commit'].update(sha='e' * 40),
            'truncated diff': lambda: self.routes[compare].update(files=[{'filename': f'docs/{i}.md'} for i in range(300)]),
            'missing diff': lambda: self.routes[compare].pop('files'),
            'MF source changed': lambda: self.advance_main(('rust-plugins/module-federation/src/lib.rs',)),
            'lockfile changed': lambda: self.advance_main(('Cargo.lock',)),
            'producer workflow changed': lambda: self.advance_main(('.github/workflows/mf-bundle-candidate.yaml',)),
            'core crate changed': lambda: self.advance_main(('crates/core/src/lib.rs',)),
            'patched serde changed': lambda: self.advance_main(('patches/serde/src/lib.rs',)),
            'toolchain changed': lambda: self.advance_main(('rust-toolchain.toml',)),
            'native input workflow changed': lambda: self.advance_main(('.github/workflows/mf-bundle-native-input.yaml',)),
            'build input renamed away': lambda: self.routes[compare].update(files=[
                {'filename': 'docs/moved.mjs', 'previous_filename': 'scripts/release-archive.mjs', 'status': 'renamed'}]),
            'pinned commit tree differs': lambda: self.routes['/git/commits/' + SOURCE]['tree'].update(sha='f' * 40),
            'main moved again': lambda: self.routes['/branches/main']['commit'].update(sha='e' * 40),
        }
        for label, arrange in cases.items():
            with self.subTest(label):
                self.setUp(); self.advance_main()
                arrange()
                with self.assertRaises(ValueError):
                    self.go(pin=self.pin())
                self.assertEqual(self.provided, [], 'no signed build is read before the pin is proven current')

    def test_build_inputs_are_exactly_the_producer_push_paths(self):
        text = (Path(__file__).parent.parent / '.github/workflows/mf-bundle-candidate.yaml').read_text()
        block = text.split('\n  push:\n', 1)[1].split('\n  workflow_dispatch:', 1)[0]
        paths = tuple(line.strip()[3:-1] for line in block.splitlines() if line.strip().startswith("- '"))
        self.assertEqual(paths, m.BUILD_INPUTS)
        for name, stale in {'scripts/temporary-mf-first-upload.py': False, 'docs/x.md': False,
                            'scripts/prepare-mf-single-package.mjs': True, '.cargo/config.toml': True,
                            'rust-plugins/module-federation-x/a': False, 'xCargo.lock': False}.items():
            self.assertEqual(bool(m.BUILD_INPUT.fullmatch(name)), stale, name)


if __name__ == '__main__':
    unittest.main()
