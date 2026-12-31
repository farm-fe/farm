# cspell:words retagged readback nonterminal
"""Offline temporary publication contracts; no real credentials or registry writes."""
# cspell:words importlib npmjs USERCONFIG GLOBALCONFIG ENEEDAUTH
import base64
import copy
import gzip
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import shutil
import sys
import subprocess
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import urllib.error
import zipfile

spec = importlib.util.spec_from_file_location('temporary_publication_tests', Path(__file__).with_name('temporary-new-packages.py'))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def archive(name, **fields):
    metadata = {'name': name, 'version': '0.0.1', 'repository': 'https://github.com/farm-fe/farm', **fields}
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode='w', format=tarfile.USTAR_FORMAT) as output:
        body = json.dumps(metadata).encode()
        member = tarfile.TarInfo('package/package.json')
        member.size = len(body)
        output.addfile(member, io.BytesIO(body))
    return gzip.compress(stream.getvalue(), mtime=0)


class RegistryVisibility(unittest.TestCase):
    def test_publication_readback_polls_without_republishing(self):
        writer = mock.Mock()
        writer.verify.side_effect = [False, False, True]
        delays = []
        self.assertTrue(module.wait_for_registry(writer, {'name': 'test'}, delays.append))
        self.assertEqual(delays, [1, 2])
        writer.publish.assert_not_called()

    def test_polling_is_bounded_and_propagates_lookup_errors(self):
        writer = mock.Mock()
        writer.verify.return_value = False
        delays = []
        self.assertFalse(module.wait_for_registry(writer, {'name': 'test'}, delays.append))
        self.assertEqual(delays, [1, 2, 4, 8, 15])
        writer.verify.side_effect = OSError('registry unavailable')
        with self.assertRaises(OSError):
            module.wait_for_registry(writer, {'name': 'test'}, delays.append)
        writer.publish.assert_not_called()


class FakeRegistry:
    def __init__(self, bodies):
        self.bodies = bodies
        self.existing = set()
        self.writes, self.reads = [], []
        self.failed, self.lost, self.read_fail, self.race, self.conflicts = set(), set(), set(), set(), set()
        self.calls = {}

    def exists(self, row):
        name = row['name']
        self.calls[name] = self.calls.get(name, 0) + 1
        if name in self.read_fail:
            raise OSError('private-sentinel')
        if name in self.race and self.calls[name] == 2:
            self.existing.add(name)
        return name in self.existing

    def publish(self, row, body):
        name = row['name']
        assert body == self.bodies[name]
        assert name not in self.existing
        self.writes.append(name)
        if name in self.failed:
            raise module.publisher.npm_failure('publish', row, code=1,
                stderr='npm error code ENEEDAUTH\nprivate-sentinel')
        self.existing.add(name)
        if name in self.lost:
            raise TimeoutError('private-sentinel')

    def verify(self, row):
        self.reads.append(row['name'])
        if row['name'] in self.conflicts:
            raise ValueError('Immutable registry version has different bytes')
        return row['name'] in self.existing


class PublicationContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='farm-temporary-publish-test-')
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        (self.directory / 'archives').mkdir()
        self.bodies, rows = {}, []
        for index, name in enumerate(sorted(module.ALLOWLIST)):
            body = archive(name)
            self.bodies[name] = body
            row = {'kind': 'npm', 'name': name, 'version': '0.0.1', 'archive': str(index) + '.tgz',
                   'archiveBytes': len(body), 'archiveSha256': hashlib.sha256(body).hexdigest()}
            rows.append(row)
            (self.directory / 'archives' / row['archive']).write_bytes(body)
        self.manifest = {'sourceSHA': 'a' * 40, 'packages': rows}
        self.registry = FakeRegistry(self.bodies)
        self.history = []

    def execute(self, manifest=None):
        report = module.publish_new_packages(self.manifest if manifest is None else manifest,
            self.directory, self.registry, lambda value: self.history.append(copy.deepcopy(value)))
        self.assertFalse(any(row.get('success') for row in self.history[:-1]))
        return report, {row['name']: row for row in report['packages']}

    def test_allowlist_is_exactly_48_fixed_new_names(self):
        platforms = ['darwin-arm64', 'darwin-x64', 'linux-arm64-gnu', 'linux-x64-gnu', 'win32-x64-msvc']
        plugins = ['docs', 'docs-seo', 'docs-snapshot', 'docs-snippets', 'ssr-css', 'syntax-highlight']
        expected = {'@farmfe/docs', '@farmfe/docs-theme-default'}
        expected |= {'@farmfe/plugin-' + plugin + suffix for plugin in plugins
                     for suffix in [''] + ['-' + platform for platform in platforms]}
        expected |= {'@farmfe/plugin-vue-jsx' + suffix for suffix in [''] + ['-' + platform for platform in
                     platforms + ['linux-arm64-musl', 'linux-x64-musl', 'win32-arm64-msvc', 'win32-ia32-msvc']]}
        self.assertEqual(module.ALLOWLIST, expected)
        self.assertEqual(len(expected), 48)

    def test_only_allowlisted_missing_names_publish_original_bytes(self):
        self.manifest['packages'].append({'kind': 'npm', 'name': '@farmfe/core', 'version': '2.0.0'})
        report, rows = self.execute()
        self.assertTrue(report['success'])
        self.assertEqual(set(self.registry.writes), module.ALLOWLIST)
        self.assertEqual(len(self.registry.writes), 48)
        self.assertTrue(all(row['registryBytesVerified'] for row in rows.values()))

    def test_existing_names_are_never_republished_or_retagged(self):
        self.registry.existing.update(module.ALLOWLIST)
        report, rows = self.execute()
        self.assertTrue(report['success'])
        self.assertEqual(self.registry.writes, [])
        self.assertTrue(all(row['status'] == 'already-published' for row in rows.values()))

    def test_name_created_between_checks_is_skipped(self):
        self.registry.race.update(module.ALLOWLIST)
        report, _ = self.execute()
        self.assertTrue(report['success'])
        self.assertEqual(self.registry.writes, [])
        self.assertTrue(all(count == 2 for count in self.registry.calls.values()))

    def test_existing_conflicting_bytes_are_not_overwritten_or_counted_as_success(self):
        name = sorted(module.ALLOWLIST)[0]
        self.registry.existing.add(name)
        self.registry.conflicts.add(name)
        report, rows = self.execute()
        self.assertFalse(report['success'])
        self.assertEqual(rows[name]['status'], 'failed')
        self.assertFalse(rows[name]['uploadAttempted'])
        self.assertNotIn(name, self.registry.writes)

    def test_read_errors_are_not_absence_and_independent_names_continue(self):
        name = sorted(module.ALLOWLIST)[0]
        self.registry.read_fail.add(name)
        report, rows = self.execute()
        self.assertFalse(report['success'])
        self.assertEqual(rows[name]['status'], 'failed')
        self.assertFalse(rows[name]['uploadAttempted'])
        self.assertEqual(len(self.registry.writes), 47)
        self.assertNotIn('private-sentinel', json.dumps(report))

    def test_failed_upload_is_not_retried_and_diagnostic_is_redacted(self):
        name = sorted(module.ALLOWLIST)[0]
        self.registry.failed.add(name)
        report, rows = self.execute()
        self.assertFalse(report['success'])
        self.assertEqual(self.registry.writes.count(name), 1)
        self.assertTrue(rows[name]['outcomeUncertain'])
        self.assertIn('ENEEDAUTH', json.dumps(report))
        self.assertNotIn('private-sentinel', json.dumps(report))

    def test_lost_response_reads_back_bytes_but_does_not_claim_call_success(self):
        name = sorted(module.ALLOWLIST)[0]
        self.registry.lost.add(name)
        report, rows = self.execute()
        self.assertFalse(report['success'])
        self.assertEqual(self.registry.writes.count(name), 1)
        self.assertEqual(rows[name]['status'], 'failed')
        self.assertFalse(rows[name]['outcomeUncertain'])
        self.assertTrue(rows[name]['registryBytesVerified'])
        self.assertNotIn('private-sentinel', json.dumps(report))

    def test_partial_set_duplicates_and_wrong_versions_reject_before_writes(self):
        variants = []
        missing = copy.deepcopy(self.manifest)
        missing['packages'].pop()
        variants.append(missing)
        duplicate = copy.deepcopy(self.manifest)
        duplicate['packages'].append(copy.deepcopy(duplicate['packages'][0]))
        variants.append(duplicate)
        version = copy.deepcopy(self.manifest)
        version['packages'][0]['version'] = '0.0.2'
        variants.append(version)
        for candidate in variants:
            with self.subTest(candidate=candidate['packages'][0]['version']), self.assertRaises(ValueError):
                self.execute(candidate)
        self.assertEqual(self.registry.writes, [])

    def test_changed_local_archive_never_reaches_writer(self):
        row = self.manifest['packages'][0]
        (self.directory / 'archives' / row['archive']).write_bytes(b'changed')
        report, rows = self.execute()
        self.assertFalse(report['success'])
        self.assertFalse(rows[row['name']]['uploadAttempted'])
        self.assertNotIn(row['name'], self.registry.writes)


class CredentialContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='farm-temporary-auth-test-')
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.node, self.cli = self.directory / 'node', self.directory / 'npm-cli.js'
        for path in [self.node, self.cli]:
            path.write_text('offline executable fixture')
        self.calls = []
        self.token = 'private-bypass-token-fixture'
        self.name = sorted(module.ALLOWLIST)[0]
        self.body = archive(self.name)
        self.row = {'kind': 'npm', 'name': self.name, 'version': '0.0.1', 'archive': 'fixture.tgz',
                    'archiveBytes': len(self.body), 'archiveSha256': hashlib.sha256(self.body).hexdigest()}
        self.environment = {'GITHUB_ACTIONS': 'true', 'PATH': os.defpath,
            'NODE_AUTH_TOKEN': 'private-ambient-fixture', 'NODE_OPTIONS': '--require /bad/loader',
            'NODE_PATH': '/bad/modules', 'GH_TOKEN': 'private-github-fixture',
            'NPM_TOKEN': 'private-old-token', 'ACTIONS_ID_TOKEN_REQUEST_TOKEN': 'private-oidc-fixture',
            'ACTIONS_ID_TOKEN_REQUEST_URL': 'https://example.invalid/oidc',
            'NPM_CONFIG_USERCONFIG': '/bad/config', 'npm_config_registry': 'https://example.invalid/npm'}

    def command(self, argv, **options):
        env = options['env']
        self.calls.append((list(argv), {**options, 'env': dict(env)}))
        config = Path(env['NPM_CONFIG_USERCONFIG'])
        self.assertEqual(stat.S_IMODE(config.stat().st_mode), 0o600)
        self.assertNotIn(self.token, config.read_text())
        self.assertEqual(Path(env['NPM_CONFIG_GLOBALCONFIG']).read_text(), '')
        self.assertFalse(options.get('shell', False))
        for key in ['GH_TOKEN', 'NPM_TOKEN', 'NODE_OPTIONS', 'NODE_PATH', 'ACTIONS_ID_TOKEN_REQUEST_TOKEN',
                    'ACTIONS_ID_TOKEN_REQUEST_URL', 'npm_config_registry']:
            self.assertNotIn(key, env)
        self.assertNotIn(self.token, repr(argv))
        if '--input-type=module' in argv:
            self.assertNotIn('NODE_AUTH_TOKEN', env)
            return SimpleNamespace(returncode=0, stdout=json.dumps({'node': str(self.node), 'cli': str(self.cli)}))
        self.assertEqual(env['NODE_AUTH_TOKEN'], self.token)
        self.assertEqual(argv[:3], [str(self.node), str(self.cli), 'publish'])
        self.assertEqual(Path(argv[3]).read_bytes(), self.body)
        self.assertIn('--ignore-scripts', argv)
        self.assertIn('--registry=https://registry.npmjs.org', argv)
        self.assertNotIn('--provenance', argv)
        self.assertIn('--provenance=false', argv)
        self.assertEqual(argv[argv.index('--tag') + 1], 'farm-release-0.0.1')
        self.assertNotIn('dist-tag', argv)
        self.assertNotEqual(options['cwd'], str(Path.cwd()))
        return SimpleNamespace(returncode=0, stdout=b'', stderr=b'')

    def writer(self):
        return module.NewPackageWriter(self.token, self.directory)

    def test_secret_only_reaches_npm_publish_and_scratch_is_removed(self):
        with mock.patch.dict(os.environ, self.environment, clear=True), \
             mock.patch.object(module.subprocess, 'run', side_effect=self.command):
            writer = self.writer()
            scratch = Path(writer.scratch.name)
            try:
                writer.publish(self.row, self.body)
            finally:
                writer.close()
        self.assertFalse(scratch.exists())
        self.assertIsNone(writer.token)
        self.assertEqual(len(self.calls), 2)

    def test_real_readback_constructor_preserves_actions_read_authority(self):
        # Mock only the external lookup; keep the constructor's Actions gate real.
        with mock.patch.dict(os.environ, self.environment, clear=True), \
             mock.patch.object(module.subprocess, 'run', side_effect=self.command), \
             mock.patch.object(module.publisher.RegistryWriter, 'lookup', return_value=self.row['archiveSha256']):
            writer = self.writer()
            try:
                self.assertTrue(writer.verify(self.row))
            finally:
                writer.close()

    def test_archive_requiring_provenance_is_rejected_without_token_subprocess(self):
        body = archive(self.name, publishConfig={'provenance': True})
        row = {**self.row, 'archiveBytes': len(body), 'archiveSha256': hashlib.sha256(body).hexdigest()}
        with mock.patch.dict(os.environ, self.environment, clear=True), \
             mock.patch.object(module.subprocess, 'run', side_effect=self.command):
            writer = self.writer()
            try:
                with self.assertRaises(ValueError):
                    writer.publish(row, body)
            finally:
                writer.close()
        self.assertEqual(len(self.calls), 1)

    def test_npm_timeout_is_redacted_without_retry(self):
        with mock.patch.dict(os.environ, self.environment, clear=True), \
             mock.patch.object(module.subprocess, 'run', side_effect=self.command):
            writer = self.writer()
            try:
                with mock.patch.object(module.subprocess, 'run', side_effect=subprocess.TimeoutExpired(
                        ['npm'], 120, output=b'private-sentinel', stderr=b'npm error code ENEEDAUTH\nprivate-sentinel')) as command:
                    with self.assertRaises(module.publisher.NpmCommandFailure) as caught:
                        writer.publish(self.row, self.body)
                    self.assertEqual(command.call_count, 1)
                    self.assertIn('timeout', str(caught.exception))
                    self.assertNotIn('private-sentinel', str(caught.exception))
            finally:
                writer.close()

    def test_name_absence_requires_404_and_matching_name_is_required(self):
        writer = object.__new__(module.NewPackageWriter)
        writer.reader = SimpleNamespace(json=mock.Mock())
        writer.reader.json.return_value = {'name': self.name}
        self.assertTrue(writer.exists(self.row))
        writer.reader.json.return_value = {'name': '@farmfe/other'}
        with self.assertRaises(ValueError):
            writer.exists(self.row)
        for code in [404, 401, 403, 429, 500]:
            writer.reader.json.side_effect = urllib.error.HTTPError('https://registry.npmjs.org/', code, 'fixture', {}, None)
            if code == 404:
                self.assertFalse(writer.exists(self.row))
            else:
                with self.assertRaises(ValueError):
                    writer.exists(self.row)

    def test_missing_and_multiline_tokens_reject_before_subprocess(self):
        with mock.patch.object(module.subprocess, 'run') as command:
            for token in [None, '', 'token\nsecret', 'token\rsecret', 'token\0secret']:
                with self.subTest(token=repr(token)), self.assertRaises(ValueError):
                    module.NewPackageWriter(token, self.directory)
            command.assert_not_called()


class ScopeContracts(unittest.TestCase):
    def test_wrong_manual_runtime_rejects_before_candidate_read(self):
        env = {'GITHUB_ACTIONS': 'true', 'GITHUB_REPOSITORY': 'farm-fe/farm',
               'GITHUB_EVENT_NAME': 'workflow_dispatch', 'GITHUB_REF': 'refs/heads/main',
               'GITHUB_WORKFLOW_REF': 'farm-fe/farm/' + module.WORKFLOW + '@refs/heads/main',
               'GITHUB_SHA': 'a' * 40, 'GITHUB_WORKFLOW_SHA': 'a' * 40}
        for key, value in [('GITHUB_ACTIONS', 'false'), ('GITHUB_REPOSITORY', 'fork/farm'),
                           ('GITHUB_EVENT_NAME', 'push'), ('GITHUB_REF', 'refs/heads/other'),
                           ('GITHUB_WORKFLOW_REF', 'farm-fe/farm/.github/workflows/other.yaml@refs/heads/main'),
                           ('GITHUB_WORKFLOW_SHA', 'b' * 40)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                module.verify_candidate(Path('/nonexistent/offline-candidate'), {**env, key: value})

    def test_workflow_is_dispatch_only_read_only_and_serialized_with_automatic_release(self):
        workflow = (Path(__file__).parent.parent / module.WORKFLOW).read_text()
        self.assertIn('workflow_dispatch:', workflow)
        self.assertNotIn('\n  push:', workflow)
        self.assertNotIn('pull_request', workflow)
        self.assertNotIn('id-token:', workflow)
        self.assertNotIn('contents: write', workflow)
        self.assertNotIn('actions: write', workflow)
        self.assertIn('group: farm-independent-release', workflow)
        self.assertIn('cancel-in-progress: false', workflow)
        self.assertIn('persist-credentials: false', workflow)
        self.assertEqual(workflow.count('secrets.NPM_BYPASS_2FA_TOKEN'), 1)
        self.assertIn('if: always()', workflow)
        self.assertIn('artifact-ids: ' + str(module.CANDIDATE_ARTIFACT), workflow)
        self.assertIn('run-id: ' + str(module.PRODUCER_RUN), workflow)
        self.assertIn('merge-multiple: true', workflow)
        self.assertIn('default: new-names', workflow)
        self.assertEqual(workflow.count("if: inputs.publication == 'new-names'"), 2)
        self.assertIn('Manual Docs pair 2.0.0', workflow)
        self.assertNotIn('environment:', workflow)


class DocsManualEntry(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.output = self.root / 'results.json'
        self.theme, self.docs = module.docs.ORDER
        self.source, self.tree = 'a' * 40, 'b' * 40
        self.writes, self.trace, self.public = [], [], set()
        self.uncertain, self.late_move, self.theme_drift, self.bad_lock = False, False, False, False
        self.receipt = {'schemaVersion': 1, 'kind': 'docs-frozen-pair-v1', 'sourceSHA': self.source,
                        'sourceTree': self.tree, 'packages': []}
        self.body = {}
        data = io.BytesIO()
        with zipfile.ZipFile(data, 'w') as zipped:
            for name in module.docs.ORDER:
                deps = {'dependencies': {self.theme: '2.0.0'}} if name == self.docs else {
                    'peerDependencies': {self.docs: '2.0.0'}}
                body = self.body[name] = archive(name, version='2.0.0', **deps)
                zipped.writestr(module.DOCS_TARS[name], body)
                self.receipt['packages'].append({'name': name, 'version': '2.0.0', 'archiveBytes': len(body),
                    'archiveSha256': hashlib.sha256(body).hexdigest(),
                    'integrity': 'sha512-' + base64.b64encode(hashlib.sha512(body).digest()).decode()})
            zipped.writestr('frozen-pair.json', json.dumps(self.receipt))
        self.zipped = data.getvalue()
        digest = hashlib.sha256(self.zipped).hexdigest()
        self.history = {'total_count': 2, 'workflow_runs': [
            {'id': 20, 'run_attempt': 1, 'head_sha': self.source, 'status': 'in_progress', 'display_title': module.DOCS_TITLE},
            {'id': 12, 'display_title': 'Temporary manual new npm packages'}]}
        step = {'name': 'Upload exact original Docs archives', 'status': 'completed', 'conclusion': 'success'}
        self.job = {'name': 'Build and verify frozen Docs pair', 'status': 'completed', 'conclusion': 'success',
                    'steps': [step], 'head_sha': self.source, 'run_id': 10}
        repo = {'id': 507542208}
        self.branch = {'name': 'main', 'protected': True, 'commit': {'sha': self.source}}
        self.reader = SimpleNamespace(json=self.tags)
        self.routes = {
            '/branches/main': self.branch, '/git/commits/' + self.source: {'sha': self.source, 'tree': {'sha': self.tree}},
            '/actions/runs/10/attempts/1': {'id': 10, 'run_attempt': 1, 'workflow_id': 428986974,
                'path': module.DOCS_PRODUCER, 'event': 'workflow_dispatch', 'head_sha': self.source, 'head_branch': 'main',
                'status': 'completed', 'conclusion': 'success', 'repository': repo, 'head_repository': repo},
            '/actions/runs/10/attempts/1/jobs?per_page=100&page=1': {'jobs': [self.job]},
            '/actions/artifacts/30': {'id': 30, 'name': f'farm-docs-pair-{self.source}-1',
                'expired': False, 'size_in_bytes': len(self.zipped), 'digest': 'sha256:' + digest,
                'workflow_run': {'id': 10, 'head_sha': self.source, 'head_branch': 'main',
                                 'repository_id': 507542208, 'head_repository_id': 507542208}},
            '/actions/workflows/temporary-new-packages.yaml/runs?branch=main&event=workflow_dispatch&per_page=100': self.history}
        self.env = {'PUBLICATION': module.DOCS_MODE, 'CONFIRM_PUBLICATION': 'true',
                    'NPM_BYPASS_2FA_TOKEN': 'synthetic', 'NPM_TOKEN': 'wrong', 'GH_TOKEN': 'synthetic-read',
                    'GITHUB_ACTIONS': 'true', 'GITHUB_REPOSITORY': 'farm-fe/farm', 'GITHUB_REPOSITORY_ID': '507542208',
                    'GITHUB_REF': 'refs/heads/main', 'GITHUB_REF_PROTECTED': 'true', 'GITHUB_EVENT_NAME': 'workflow_dispatch',
                    'GITHUB_RUN_ATTEMPT': '1', 'RUNNER_ENVIRONMENT': 'github-hosted', 'GITHUB_JOB': 'publish-new',
                    'GITHUB_WORKFLOW_REF': 'farm-fe/farm/' + module.WORKFLOW + '@refs/heads/main',
                    'GITHUB_SHA': self.source, 'GITHUB_WORKFLOW_SHA': self.source, 'GITHUB_RUN_ID': '20',
                    'DOCS_PRODUCER_RUN': '10', 'DOCS_ARTIFACT_ID': '30', 'DOCS_ARTIFACT_SHA256': digest}

    def tags(self, url):
        name = urllib.parse.unquote(url.removeprefix(module.REGISTRY + '/'))
        tags = {'latest': '0.0.1'}
        if name in self.public:
            tags[module.DOCS_TAG] = '2.0.0' if self.theme_drift != 'after-midpoint' or name != self.theme else '1.0.0'
        return {'name': name, 'dist-tags': tags}

    def lookup(self, row, *, verify_archive=False):
        name = row['name']
        if name not in self.public:
            return {'status': 'missing'}
        metadata = {field: {} for field in module.docs.DEP_FIELDS}
        if name == self.theme:
            metadata['peerDependencies'][self.docs] = '2.0.0'
        else:
            metadata['dependencies'][self.theme] = '2.0.0'
        exact = next(item for item in self.receipt['packages'] if item['name'] == name)
        return {**{k: v for k, v in exact.items() if verify_archive or not k.startswith('archive')},
                'status': 'published', 'metadata': metadata, 'tarballURL': self.url(name),
                'evidenceKind': 'registry-archive' if verify_archive else 'registry-metadata'}

    def url(self, name):
        return module.REGISTRY + '/' + name + '/-/' + name.split('/')[1] + '-2.0.0.tgz'

    def command(self, argv, **kwargs):
        if argv[0] == 'git':
            self.assertNotIn('GH_TOKEN', kwargs['env'])
            return self.source + '\n' + self.tree + '\n'
        self.assertNotIn('GH_TOKEN', kwargs['env'])
        if '--input-type=module' in argv:
            return SimpleNamespace(stdout=json.dumps({'node': '/test/node', 'cli': '/test/npm'}))
        mode = argv[2]
        self.trace.append(mode)
        self.assertIn('--ignore-scripts', argv)
        self.assertIn('--fetch-retries=0', argv)
        if mode == 'publish':
            self.assertEqual(kwargs['env']['NODE_AUTH_TOKEN'], 'synthetic')
            self.assertEqual(argv[argv.index('--tag') + 1], module.DOCS_TAG)
            body = Path(argv[3]).read_bytes()
            name = next(name for name in self.body if self.body[name] == body)
            self.assertEqual(json.loads(self.output.read_text())['packages'][len(self.writes)]['status'], 'upload-started')
            self.writes.append(name)
            self.public.add(name)
            return SimpleNamespace(returncode=int(self.uncertain), stdout=b'', stderr=b'')
        self.assertNotIn('NODE_AUTH_TOKEN', kwargs['env'])
        self.assertNotIn('_authToken', Path(kwargs['env']['NPM_CONFIG_USERCONFIG']).read_text())
        cwd = Path(kwargs['cwd'])
        deps = json.loads((cwd / 'package.json').read_text())['dependencies']
        self.assertEqual(deps[self.theme], '2.0.0')
        if mode == 'install':
            packages = {'': {'dependencies': deps}}
            for row in self.receipt['packages']:
                name = row['name']
                location = self.url(name)
                if deps[name].startswith('file:'):
                    self.assertEqual(name, self.docs)
                    self.assertEqual((cwd / deps[name][5:]).read_bytes(), self.body[name])
                    location = deps[name]
                if self.bad_lock and name == self.theme:
                    location = 'https://outside.invalid/not-a-registry.tgz'
                packages['node_modules/' + name] = {'version': '2.0.0', 'integrity': row['integrity'], 'resolved': location}
            (cwd / 'package-lock.json').write_text(json.dumps({'lockfileVersion': 3, 'packages': packages}))
        elif mode == 'ci':
            for name in module.docs.ORDER:
                directory = cwd / 'node_modules' / name
                directory.mkdir(parents=True)
                metadata = self.lookup({'name': name}, verify_archive=True).get('metadata') if name in self.public else {
                    'dependencies': {self.theme: '2.0.0'}}
                (directory / 'package.json').write_text(json.dumps({'name': name, 'version': '2.0.0', **metadata}))
            if self.docs not in self.public and self.theme_drift is True:
                self.theme_drift = 'after-midpoint'
        return SimpleNamespace(returncode=0)

    def execute(self):
        def lookup(row, **options):
            value = self.lookup(row, **options)
            if self.late_move and row['name'] == self.theme and self.route_reads.count('/branches/main') == 1:
                # Last registry guard, after initial public lookup.
                self.late_move -= 1
                if self.late_move == 0:
                    self.branch['commit']['sha'] = 'c' * 40
            return value
        self.route_reads = []
        def get(route):
            self.route_reads.append(route)
            return self.routes[route]
        transport = SimpleNamespace(get=get, archive=lambda artifact: self.zipped)
        registry = SimpleNamespace(reader=self.reader, lookup=lookup)
        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch.object(sys, 'argv',
                ['temporary-new-packages.py', '--candidate', 'unused', '--output', str(self.output)]), \
             mock.patch.object(module.entry.evidence.transport_module, 'GitHubReadOnly', return_value=transport), \
             mock.patch.object(module.best.selector, 'Registry', return_value=registry), \
             mock.patch.object(module.subprocess, 'run', side_effect=self.command), \
             mock.patch.object(module.subprocess, 'check_output', side_effect=self.command):
            return module.main()

    def test_actual_entry_reuses_npm_and_exact_legacy_workflow_without_moving_latest(self):
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.writes, [self.theme, self.docs])
        self.assertEqual(self.trace, ['publish', 'install', 'ci', 'publish', 'install', 'ci'])
        self.assertEqual(json.loads(self.output.read_text())['publicProof']['kind'], 'docs-public-retain-only-v1')

    def test_committed_producer_upload_gate_and_manual_reader_accept_same_pair(self):
        # Run the producer's actual final shell gate, not a rewrite.
        workflow = (Path(__file__).resolve().parents[1] / '.github/workflows/docs-pair-bootstrap.yaml').read_text()
        step = workflow.split('      - name: Verify the upload contains only the two original archives and receipt\n', 1)[1]
        body = step.split('        run: |\n', 1)[1].split('      - name:', 1)[0]
        script = '\n'.join(line[10:] if line.startswith(' ' * 10) else line for line in body.splitlines())
        pack_dir = self.root / 'producer-pack'
        pack_dir.mkdir()
        with zipfile.ZipFile(io.BytesIO(self.zipped)) as original:
            original.extractall(pack_dir)
        env = {**os.environ, 'PACK_DIR': str(pack_dir), 'SOURCE_SHA': self.source, 'SOURCE_TREE': self.tree}
        run = lambda: subprocess.run(['bash', '-e', '-c', script], env=env, capture_output=True)
        result = run()
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.writes, list(module.docs.ORDER))
        (pack_dir / module.DOCS_TARS[self.theme]).write_bytes(b'wrong archive')
        self.assertNotEqual(run().returncode, 0)

    def test_tampered_pair_is_rejected_even_with_valid_outer_zip_digest(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, 'w') as changed:
            for name, body in self.body.items():
                changed.writestr(module.DOCS_TARS[name], body + b'\x00' if name == self.theme else body)
            changed.writestr('frozen-pair.json', json.dumps(self.receipt))
        self.zipped = data.getvalue()
        digest = hashlib.sha256(self.zipped).hexdigest()
        self.env['DOCS_ARTIFACT_SHA256'] = digest
        self.routes['/actions/artifacts/30'].update(digest='sha256:' + digest, size_in_bytes=len(self.zipped))
        self.assertEqual(self.execute(), 1)
        self.assertEqual(self.writes, [])

    def test_docs_preflight_failure_preserves_report_without_registry_or_npm(self):
        for token, confirmed in (('', 'true'), ('synthetic', 'false')):
            with self.subTest(token_present=bool(token), confirmed=confirmed):
                self.output.unlink(missing_ok=True)
                self.env.update(NPM_BYPASS_2FA_TOKEN=token, CONFIRM_PUBLICATION=confirmed)
                self.assertEqual(self.execute(), 1)
                self.assertEqual(self.route_reads, [])
                self.assertEqual(self.trace, [])
                self.assertEqual(self.writes, [])
                receipt = json.loads(self.output.read_text())
                self.assertEqual(receipt['kind'], 'temporary-docs-pair-publication')
                self.assertFalse(receipt['complete'])
                self.assertFalse(receipt['success'])
                self.assertEqual([row['name'] for row in receipt['packages']], list(module.docs.ORDER))
                self.assertTrue(all(row['version'] == '2.0.0' and row['status'] == 'not-attempted'
                                    and not row['uploadAttempted'] for row in receipt['packages']))
                self.assertNotIn('synthetic', self.output.read_text())

    def test_ambiguous_theme_upload_never_retries_or_advances(self):
        self.uncertain = True
        self.assertEqual(self.execute(), 1)
        self.assertEqual(self.writes, [self.theme])
        self.assertTrue(json.loads(self.output.read_text())['packages'][0]['registryBytesVerified'])

    def test_existing_pair_wrong_artifact_second_dispatch_and_stale_main_deny(self):
        self.public.add(self.theme)
        self.assertEqual(self.execute(), 1)
        self.public.clear()
        self.env['DOCS_ARTIFACT_SHA256'] = 'e' * 64
        self.assertEqual(self.execute(), 1)
        self.env['DOCS_ARTIFACT_SHA256'] = hashlib.sha256(self.zipped).hexdigest()
        self.history['workflow_runs'][1]['display_title'] = module.DOCS_TITLE
        self.assertEqual(self.execute(), 1)
        self.history['workflow_runs'][1]['display_title'] = 'Temporary manual new npm packages'
        self.late_move = 2
        self.assertEqual(self.execute(), 1)
        self.assertEqual(self.writes, [])

    def test_changed_theme_tag_or_untrusted_lock_never_submits_docs(self):
        self.theme_drift = True
        self.assertEqual(self.execute(), 1)
        self.assertEqual(self.writes, [self.theme])
        self.theme_drift = False
        self.bad_lock = True
        self.public.clear()
        self.writes.clear()
        self.assertEqual(self.execute(), 1)
        self.assertEqual(self.writes, [self.theme])


class ProducerProofContracts(unittest.TestCase):
    def setUp(self):
        # Existing complete source/plan/seal fixture; only external signature/API
        # observations are substituted. The real ReleaseVerifier stays in path.
        fixture_module = module.load('temporary_source_fixture', 'incremental-release-entry.test.py')
        self.fixture = fixture_module.Contracts()
        self.fixture.setUp()
        self.addCleanup(shutil.rmtree, self.fixture.root)
        self.fixture.run.update(event='push', conclusion='failure')
        self.fixture.manifest['releaseValidation'] = 'archive-integrity-v1'
        self.fixture.seal['manifestHash'] = module.entry.chain.digest(self.fixture.manifest)
        old_get = self.fixture.transport.get.side_effect
        def get(route):
            if route.startswith('/compare/'):
                return {'status': 'identical', 'base_commit': {'sha': self.fixture.source['sha']},
                        'merge_base_commit': {'sha': self.fixture.source['sha']}}
            return old_get(route)
        self.fixture.transport.get.side_effect = get
        self.verifier = module.OriginalProducerVerifier(self.fixture.transport,
            lambda sha: copy.deepcopy(self.fixture.source), receipt_provider=self.fixture.receipt_fixture)

    def verify(self):
        with mock.patch.object(module.entry.execution, 'jobs_for', return_value=self.fixture.jobs):
            return self.verifier.verify(self.fixture.manifest, self.fixture.root, phase='prepublish')

    def test_failed_overall_run_still_requires_complete_original_source_and_seal(self):
        proof = self.verify()
        self.assertTrue(proof['prepublicationVerified'])
        self.assertFalse(proof['publicationExecuted'])

    def test_failed_producer_or_nonterminal_overall_run_is_rejected(self):
        self.fixture.jobs[0]['conclusion'] = 'failure'
        with self.assertRaises(ValueError):
            self.verify()
        self.fixture.jobs[0]['conclusion'] = 'success'
        self.fixture.run['status'] = 'in_progress'
        with self.assertRaises(ValueError):
            self.verify()

    def test_bad_seal_changed_bytes_and_filtered_manifest_are_rejected(self):
        self.fixture.seal['manifestHash'] = 'f' * 64
        with self.assertRaises(ValueError):
            self.verify()
        self.fixture.seal['manifestHash'] = module.entry.chain.digest(self.fixture.manifest)
        row = self.fixture.manifest['packages'][0]
        path = self.fixture.root / row['archive']
        body = path.read_bytes()
        path.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            self.verify()
        path.write_bytes(body)
        self.fixture.manifest['packages'].pop()
        with self.assertRaises(ValueError):
            self.verify()

    def test_foreign_repository_dispatch_source_and_untrusted_ancestry_rejected(self):
        original = copy.deepcopy(self.fixture.run)
        for key, value in [('event', 'workflow_dispatch'), ('head_branch', 'other'),
                           ('path', '.github/workflows/ci.yaml'), ('head_sha', 'f' * 40),
                           ('head_repository', {'id': 987})]:
            self.fixture.run.clear()
            self.fixture.run.update(copy.deepcopy(original))
            self.fixture.run[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.verify()
        self.fixture.run.clear()
        self.fixture.run.update(original)
        old_get = self.fixture.transport.get.side_effect
        self.fixture.transport.get.side_effect = lambda route: {'status': 'diverged'} if route.startswith('/compare/') else old_get(route)
        with self.assertRaises(ValueError):
            self.verify()


class CandidateBindingContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='farm-temporary-binding-test-')
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        rows = [{'kind': 'npm', 'name': name, 'version': '0.0.1', 'archiveBytes': 10,
                 'archiveSha256': 'a' * 64} for name in sorted(module.ALLOWLIST)]
        identities = ['npm:' + row['name'] for row in rows]
        self.manifest = {'chain': 'release', 'profile': 'release', 'publicationScope': 'npm',
            'sourceSHA': module.PRODUCER_SOURCE, 'sourceTree': 'b' * 40, 'planHash': 'c' * 64,
            'producerRunId': module.PRODUCER_RUN, 'producerAttempt': module.PRODUCER_ATTEMPT,
            'baseline': None, 'packages': rows, 'family': rows, 'publish': identities, 'rebuild': identities}
        self.environment = {'GITHUB_ACTIONS': 'true', 'GITHUB_REPOSITORY': 'farm-fe/farm',
            'GITHUB_EVENT_NAME': 'workflow_dispatch', 'GITHUB_REF': 'refs/heads/main',
            'GITHUB_WORKFLOW_REF': 'farm-fe/farm/' + module.WORKFLOW + '@refs/heads/main',
            'GITHUB_SHA': 'd' * 40, 'GITHUB_WORKFLOW_SHA': 'd' * 40, 'GH_TOKEN': 'offline-read-token'}
        self.binding = ({'digest': module.CANDIDATE_DIGEST}, {'run_attempt': module.PRODUCER_ATTEMPT}, {})
        self.proof = {'prepublicationVerified': True}

    def verify(self):
        (self.directory / 'manifest.json').write_text(json.dumps(self.manifest))
        finder = mock.Mock(return_value=self.binding)
        with mock.patch.object(module.entry.evidence.transport_module, 'GitHubReadOnly', return_value='offline-api'), \
             mock.patch.object(module.entry.evidence, 'source_reader', return_value={'sha': module.PRODUCER_SOURCE}), \
             mock.patch.object(module, 'load', return_value=SimpleNamespace(find_frozen_binding=finder)), \
             mock.patch.object(module.OriginalProducerVerifier, 'verify', return_value=self.proof) as verifier:
            result = module.verify_candidate(self.directory, self.environment)
            finder.assert_called_once_with('offline-api', {'sha': module.PRODUCER_SOURCE}, 'frozen',
                module.PRODUCER_RUN, module.PRODUCER_ATTEMPT, module.CANDIDATE_ARTIFACT, 'candidates')
            self.assertEqual(len(verifier.call_args.args[0]['packages']), len(self.manifest['packages']))
            self.assertEqual(verifier.call_args.kwargs['phase'], 'prepublish')
            return result

    def test_fixed_original_artifact_uses_signed_binding_and_full_verifier(self):
        self.assertEqual(self.verify(), self.manifest)

    def test_alternate_producer_source_run_and_attempt_rejected(self):
        original = copy.deepcopy(self.manifest)
        for key, value in [('sourceSHA', 'f' * 40), ('producerRunId', 123), ('producerAttempt', 2)]:
            self.manifest = copy.deepcopy(original)
            self.manifest[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.verify()

    def test_candidate_digest_original_attempt_and_preflight_cannot_be_substituted(self):
        original = self.binding
        self.binding = ({'digest': 'sha256:' + 'f' * 64}, original[1], {})
        with self.assertRaises(ValueError):
            self.verify()
        self.binding = (original[0], {'run_attempt': 2}, {})
        with self.assertRaises(ValueError):
            self.verify()
        self.binding = original
        self.proof = {'prepublicationVerified': False}
        with self.assertRaises(ValueError):
            self.verify()


class MainContracts(unittest.TestCase):
    def test_deadline_closes_writer_and_leaves_failure_report(self):
        with tempfile.TemporaryDirectory(prefix='farm-temporary-deadline-test-') as directory:
            output = Path(directory) / 'result.json'
            writer = SimpleNamespace(close=mock.Mock())
            with mock.patch.dict(os.environ, {'NPM_BYPASS_2FA_TOKEN': 'private-fixture', 'CONFIRM_PUBLICATION': 'true'}, clear=True), \
                 mock.patch.object(sys, 'argv', ['temporary', '--candidate', directory, '--output', str(output)]), \
                 mock.patch.object(module, 'verify_candidate', return_value={}), \
                 mock.patch.object(module, 'NewPackageWriter', return_value=writer), \
                 mock.patch.object(module, 'publish_new_packages', side_effect=module.best.PublicationInterrupted('private-fixture')), \
                 mock.patch('builtins.print'):
                self.assertEqual(module.main(), 1)
            writer.close.assert_called_once()
            report = json.loads(output.read_text())
            self.assertFalse(report['success'])
            self.assertFalse(report['complete'])
            self.assertEqual(len(report['packages']), 48)
            self.assertNotIn('private-fixture', output.read_text())

    def test_token_detached_before_proof_and_failure_saves_safe_complete_inventory(self):
        with tempfile.TemporaryDirectory(prefix='farm-temporary-main-test-') as directory:
            output = Path(directory) / 'result.json'
            secret = 'private-bypass-main-fixture'
            def reject(candidate, environment):
                self.assertNotIn('NPM_BYPASS_2FA_TOKEN', environment)
                raise ValueError(secret)
            with mock.patch.dict(os.environ, {'NPM_BYPASS_2FA_TOKEN': secret, 'CONFIRM_PUBLICATION': 'true'}, clear=True), \
                 mock.patch.object(sys, 'argv', ['temporary', '--candidate', directory, '--output', str(output)]), \
                 mock.patch.object(module, 'verify_candidate', side_effect=reject), \
                 mock.patch.object(module, 'NewPackageWriter') as writer, \
                 mock.patch('builtins.print') as message:
                self.assertEqual(module.main(), 1)
                writer.assert_not_called()
            report = json.loads(output.read_text())
            self.assertFalse(report['success'])
            self.assertFalse(report['complete'])
            self.assertEqual({row['name'] for row in report['packages']}, module.ALLOWLIST)
            self.assertNotIn(secret, output.read_text())
            self.assertNotIn(secret, str(message.call_args_list))


class DocsLatestPromotion(unittest.TestCase):
    def prepare(self, latest=None):
        from types import SimpleNamespace
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        proof = json.loads((Path(__file__).resolve().parent.parent /
            'docs/releases/v2-docs-retained-review.json').read_text())['observedPublicInstall']
        from unittest.mock import patch
        state = {name: {'latest': '0.0.1', module.DOCS_TAG: module.docs.VERSION}
                 for name in module.docs.ORDER}
        for name in latest or ():
            state[name]['latest'] = module.docs.VERSION
        writes = []
        public = {}
        for row in proof['packages']:
            name = row['name']
            counterpart = next(n for n in module.docs.ORDER if n != name)
            metadata = {field: {} for field in module.docs.DEP_FIELDS}
            field = 'dependencies' if name == module.docs.DOCS else 'peerDependencies'
            metadata[field][counterpart] = module.docs.VERSION
            row['metadataSha256'] = hashlib.sha256(module.docs.metadata_for(name, metadata).encode()).hexdigest()
            public[name] = {**row, 'status': 'published', 'tarballURL': row['resolved'], 'metadata': metadata}
        def read(url):
            name = module.urllib.parse.unquote(url.rsplit('/', 1)[1])
            return {'name': name, 'dist-tags': state[name].copy()}
        def lookup(row, *, verify_archive=False):
            self.assertTrue(verify_archive)
            return public[row['name']]
        def promote(name):
            writes.append(name); state[name]['latest'] = module.docs.VERSION
        writer = SimpleNamespace(promote_docs_latest=promote, close=lambda: None)
        self.enterContext(patch.object(module, 'verify_docs_source', lambda *_: None))
        return (root / 'result.json', public, state, writes, writer,
                dict(verify=lambda _: proof, git=lambda: ('a'*40, 'b'*40), get=lambda _: {},
                     registry=SimpleNamespace(reader=SimpleNamespace(json=read), lookup=lookup),
                     make_writer=lambda *_: writer, sleep=lambda _: None))

    def test_promotes_only_fixed_pair_and_identical_resume_does_not_resubmit(self):
        for first_done in (False, True):
            first, second = module.docs.ORDER
            out, _, tags, writes, _, args = self.prepare([first] if first_done else [])
            self.assertTrue(module.promote_docs_pair({}, out, 'mock', **args)['success'])
            self.assertEqual(writes, [second] if first_done else [first, second])
            self.assertTrue(all(tag['latest'] == '2.0.0' for tag in tags.values()))

    def test_refuses_bad_bytes_newer_latest_or_other_artifact_before_any_write(self):
        for mode in ('bytes', 'newer', 'artifact'):
            out, public, tags, writes, _, args = self.prepare()
            first = module.docs.ORDER[0]
            if mode == 'bytes': public[first]['archiveBytes'] += 1
            if mode == 'newer': tags[first]['latest'] = '2.0.1'
            env = {'DOCS_ARTIFACT_ID': '42'} if mode == 'artifact' else {}
            with self.assertRaises(ValueError):
                module.promote_docs_pair(env, out, 'mock', **args)
            self.assertEqual(writes, [])

    def test_partial_write_is_recorded_without_republishing_or_rollback(self):
        out, _, tags, writes, writer, args = self.prepare()
        first, second = module.docs.ORDER
        promote = writer.promote_docs_latest
        def fail_second(name):
            if name == second: raise ValueError('failed')
            promote(name)
        writer.promote_docs_latest = fail_second
        with self.assertRaises(ValueError):
            module.promote_docs_pair({}, out, 'mock', **args)
        self.assertEqual(writes, [first])
        self.assertEqual(tags[second]['latest'], '0.0.1')
        self.assertEqual([row['status'] for row in json.loads(out.read_text())['packages']],
                         ['verified', 'update-attempted'])


class VueLatestRecovery(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.output = Path(self.folder.name) / 'report.json'
        self.proof = {name: {'name': name, 'version': module.VUE_VERSION,
                             'integrity': 'sha512-' + base64.b64encode(hashlib.sha512(name.encode()).digest()).decode(),
                             'registryBytesVerified': True, 'registryMetadataVerified': True,
                             'publishOutcome': {'accepted': True}, 'outcomeUncertain': False}
                      for name in module.VUE_ORDER}
        self.tags = {name: '0.0.1' for name in module.VUE_ORDER}
        self.tags[module.VUE_ORDER[0]] = module.VUE_VERSION
        self.writer = mock.Mock()
        self.writer.promote_vue_latest.side_effect = self.set_latest
        self.registry = SimpleNamespace(reader=SimpleNamespace(json=self.package_metadata))

    def package_metadata(self, url):
        name = urllib.parse.unquote(url.split('/')[-1])
        row = self.proof[name]
        return {'name': name, 'dist-tags': {'latest': self.tags[name], 'farm-release-0.0.2': module.VUE_VERSION},
                'versions': {module.VUE_VERSION: {'name': name, 'version': module.VUE_VERSION,
                                                'dist': {'integrity': row['integrity']}}}}

    def set_latest(self, name):
        self.tags[name] = module.VUE_VERSION

    def run_recovery(self):
        return module.promote_vue_cohort(self.output, 'synthetic-token', self.proof, registry=self.registry,
                                        make_writer=lambda *_: self.writer, sleep=lambda _: None)

    def test_exact_recovery_skips_already_updated_and_main_is_last(self):
        self.assertTrue(self.run_recovery()['success'])
        self.assertEqual(self.writer.promote_vue_latest.call_args_list, [mock.call(n) for n in module.VUE_ORDER[1:]])
        self.writer.publish.assert_not_called()
        self.assertTrue(all(row['uploadAttempted'] is False for row in json.loads(self.output.read_text())['packages']))

    def test_newer_tag_or_wrong_integrity_rejects_entire_cohort_before_write(self):
        self.tags[module.VUE_MAIN] = '0.0.3'
        with self.assertRaisesRegex(ValueError, 'never downgrade'):
            self.run_recovery()
        self.tags[module.VUE_MAIN] = '0.0.1'
        real = self.registry.reader.json
        def substituted(url):
            doc = real(url)
            if doc['name'] == module.VUE_MAIN:
                doc['versions'][module.VUE_VERSION]['dist']['integrity'] = 'sha512-substituted'
            return doc
        self.registry.reader.json = substituted
        with self.assertRaisesRegex(ValueError, 'never downgrade'):
            self.run_recovery()
        self.writer.promote_vue_latest.assert_not_called()

    def test_missing_readback_stops_before_main(self):
        self.writer.promote_vue_latest.side_effect = None
        with self.assertRaisesRegex(ValueError, 'stop before next'):
            self.run_recovery()
        self.writer.promote_vue_latest.assert_called_once_with(module.VUE_ORDER[1])
        self.assertFalse(json.loads(self.output.read_text())['success'])

    def test_result_artifact_digest_and_each_original_upload_are_required(self):
        def payload():
            content = {'kind': 'npm-package-publication-results', 'runId': module.VUE_RELEASE_RUN, 'attempt': 1,
                       'sourceSHA': module.VUE_RELEASE_SOURCE, 'packages': list(self.proof.values())}
            result = io.BytesIO()
            with zipfile.ZipFile(result, 'w') as archive:
                archive.writestr('results.json', json.dumps(content))
            return result.getvalue()
        body = payload()
        with self.assertRaisesRegex(ValueError, 'artifact differs'):
            module.read_vue_release_proof(body)
        with mock.patch.object(module, 'VUE_RELEASE_DIGEST', hashlib.sha256(body).hexdigest()):
            self.assertEqual(module.read_vue_release_proof(body), self.proof)
        self.proof[module.VUE_MAIN]['publishOutcome']['accepted'] = False
        body = payload()
        with mock.patch.object(module, 'VUE_RELEASE_DIGEST', hashlib.sha256(body).hexdigest()):
            with self.assertRaisesRegex(ValueError, 'original upload'):
                module.read_vue_release_proof(body)


if __name__ == '__main__':
    unittest.main()
