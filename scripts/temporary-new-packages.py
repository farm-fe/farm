"""Temporary manual publication of fixed new npm names or the frozen Docs pair.

Never repacks or creates a GitHub release. Latest promotion is explicit and limited to reviewed packages.
"""
# cspell:words npmjs USERCONFIG GLOBALCONFIG readback NOSYSTEM
import argparse
import base64
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import zipfile


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


best = load('temporary_best_effort', 'release-npm-best-effort.py')
publisher = best.publisher
entry = best.entry
check = entry.check
WORKFLOW = '.github/workflows/temporary-new-packages.yaml'
PRODUCER_SOURCE = '74a09f11e189ac50bfe193885a910cbf264eefd8'
PRODUCER_RUN = 42964546726
PRODUCER_ATTEMPT = 1
CANDIDATE_ARTIFACT = 13834104358
CANDIDATE_DIGEST = 'sha256:567681d4a390754ab2391a036aab339d077bcfa0faae078a80df47318261c6ce'
PLATFORMS = ['darwin-arm64', 'darwin-x64', 'linux-arm64-gnu', 'linux-x64-gnu', 'win32-x64-msvc']
DOC_PLUGINS = ['docs', 'docs-seo', 'docs-snapshot', 'docs-snippets', 'ssr-css', 'syntax-highlight']
VUE_PLATFORMS = PLATFORMS + ['linux-arm64-musl', 'linux-x64-musl', 'win32-arm64-msvc', 'win32-ia32-msvc']
ALLOWLIST = ({'@farmfe/docs', '@farmfe/docs-theme-default'}
             | {'@farmfe/plugin-' + plugin + suffix for plugin in DOC_PLUGINS
                for suffix in [''] + ['-' + platform for platform in PLATFORMS]}
             | {'@farmfe/plugin-vue-jsx' + suffix for suffix in [''] + ['-' + platform for platform in VUE_PLATFORMS]})
assert len(ALLOWLIST) == 48
docs = load('manual_docs_registry_proof', 'docs-pair-registry-proof.py')
DOCS_MODE = 'docs-2.0.0'
DOCS_TITLE = 'Manual Docs pair 2.0.0'
DOCS_PRODUCER = '.github/workflows/docs-pair-bootstrap.yaml'
DOCS_TAG = 'farm-docs-bootstrap'
DOCS_TARS = {name: name.replace('@', '').replace('/', '-') + '-2.0.0.tgz' for name in docs.ORDER}
REGISTRY = 'https://registry.npmjs.org'
VUE_LATEST_MODE = 'vue-jsx-latest'
VUE_VERSION = '0.0.2'
VUE_MAIN = '@farmfe/plugin-vue-jsx'
VUE_ORDER = tuple(VUE_MAIN + '-' + platform for platform in VUE_PLATFORMS) + (VUE_MAIN,)
VUE_RELEASE_RUN = 47773623983
VUE_RELEASE_SOURCE = 'f16c6c2f41e38263ec6959d1d335d2f6413154a6'
VUE_RELEASE_ARTIFACT = 16040513063
VUE_RELEASE_DIGEST = '9c47acacc825a4b13b5760740b80644f1a7fae7f3c98197e295b039eb750f497'


class OriginalProducerVerifier(entry.ReleaseVerifier):
    """A failed overall release may still have a successful signed producer."""
    def run(self, run_id, attempt, source_sha, current_run=None):
        check(type(run_id) is int and run_id > 0 and type(attempt) is int and attempt > 0,
              'Exact original run and attempt required')
        run = self.transport.get('/actions/runs/' + str(run_id) + '/attempts/' + str(attempt))
        repository = self.transport.get('')
        check(run['id'] == run_id and run['run_attempt'] == attempt and run['status'] == 'completed'
              and run['path'] == entry.WORKFLOW and run['event'] == 'push'
              and run['head_branch'] == repository['default_branch'] == 'main'
              and run['head_sha'] == source_sha
              and run['repository']['id'] == repository['id'] == run['head_repository']['id'],
              'Original main producer identity differs or run has not completed')
        source = self.read_source(source_sha)
        route = '/branches/main'
        policy_sha = self.transport.get(route)['commit']['sha']
        comparison = self.transport.get('/compare/' + source_sha + '...' + policy_sha)
        check(comparison.get('status') in ['ahead', 'identical']
              and comparison.get('base_commit', {}).get('sha') == source_sha
              and comparison.get('merge_base_commit', {}).get('sha') == source_sha,
              'Producer source is not main history')
        jobs = entry.execution.jobs_for(self.transport, run)
        entry.evidence.successful_job(jobs, entry.PRODUCER)
        return run, repository, source, jobs, route, policy_sha


def verify_candidate(directory, environment):
    check(environment.get('GITHUB_ACTIONS') == 'true'
          and environment.get('GITHUB_REPOSITORY') == 'farm-fe/farm'
          and environment.get('GITHUB_EVENT_NAME') == 'workflow_dispatch'
          and environment.get('GITHUB_REF') == 'refs/heads/main'
          and environment.get('GITHUB_WORKFLOW_REF') == 'farm-fe/farm/' + WORKFLOW + '@refs/heads/main'
          and environment.get('GITHUB_SHA') == environment.get('GITHUB_WORKFLOW_SHA'),
          'Manual main workflow required')
    manifest = json.loads((directory / 'manifest.json').read_text(encoding='utf-8'))
    check(manifest.get('sourceSHA') == PRODUCER_SOURCE and manifest.get('producerRunId') == PRODUCER_RUN
          and manifest.get('producerAttempt') == PRODUCER_ATTEMPT, 'Candidate producer identity differs')
    best.new_report(manifest)
    transport = entry.evidence.transport_module.GitHubReadOnly(
        'farm-fe/farm', environment.get('GH_TOKEN', ''), environment=environment, allow_archive=True)
    source = entry.evidence.source_reader(PRODUCER_SOURCE)
    provenance = load('temporary_release_provenance', 'release-provenance.py')
    artifact, origin, _ = provenance.find_frozen_binding(transport, source, 'frozen', PRODUCER_RUN,
        PRODUCER_ATTEMPT, CANDIDATE_ARTIFACT, 'candidates')
    check(artifact.get('digest') == CANDIDATE_DIGEST and origin.get('run_attempt') == PRODUCER_ATTEMPT,
          'Signed original candidate artifact differs')
    proof = OriginalProducerVerifier(transport).verify(manifest, directory / 'archives', phase='prepublish')
    check(proof.get('prepublicationVerified') is True, 'Signed original archives not verified')
    selected = [row for row in manifest['packages'] if row['name'] in ALLOWLIST]
    check(len(selected) == 48 and {row['name'] for row in selected} == ALLOWLIST
          and all(row['version'] == '0.0.1' for row in selected), 'Fixed new-package inventory differs')
    return manifest


class NewPackageWriter:
    def __init__(self, token, directory):
        check(isinstance(token, str) and token and not any(c in token for c in '\0\r\n'),
              'Bypass token missing or invalid')
        self.token, self.directory = token, Path(directory)
        self.reader = entry.evidence.registry_module.RegistryReadOnly()
        self.scratch = tempfile.TemporaryDirectory(prefix='farm-new-npm-')
        home = Path(self.scratch.name)
        config, global_config = home / 'user.npmrc', home / 'global.npmrc'
        config.write_text('registry=https://registry.npmjs.org/\n//registry.npmjs.org/:_authToken=${NODE_AUTH_TOKEN}\n', encoding='utf-8')
        global_config.write_text('', encoding='utf-8')
        config.chmod(0o600); global_config.chmod(0o600)
        self.env = {'PATH': os.environ.get('PATH', os.defpath), 'HOME': str(home),
                    'NPM_CONFIG_USERCONFIG': str(config), 'NPM_CONFIG_GLOBALCONFIG': str(global_config),
                    'npm_config_cache': str(home / 'cache'), 'npm_config_ignore_scripts': 'true',
                    'npm_config_update_notifier': 'false'}
        probe = "import {resolveNpmCli} from './scripts/v2-npm-cli.mjs';console.log(JSON.stringify({node:process.execPath,cli:resolveNpmCli()}));"
        result = subprocess.run(['node', '--input-type=module', '-e', probe], env=self.env,
                                capture_output=True, text=True, timeout=15, check=True)
        selected = json.loads(result.stdout)
        self.node, self.cli = selected['node'], selected['cli']
        check(Path(self.node).is_absolute() and Path(self.cli).is_absolute(), 'Controlled npm missing')

    def close(self):
        self.token = None
        self.scratch.cleanup()

    def exists(self, row):
        try:
            data = self.reader.json('https://registry.npmjs.org/' + urllib.parse.quote(row['name'], safe=''))
            check(data.get('name') == row['name'], 'Registry package identity differs')
            return True
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return False
            raise ValueError('Registry package lookup failed') from None

    def publish(self, row, body, *, docs_pair=False, before_submit=lambda: None):
        check(hashlib.sha256(body).hexdigest() == row['archiveSha256'], 'Archive bytes differ')
        metadata = publisher.npm_tarball.validate(row, body)
        check(not metadata.get('publishConfig', {}).get('provenance'), 'Archive requires provenance')
        tag, options = 'farm-release-0.0.1', []
        if docs_pair:
            check(row['name'] in docs.ORDER and row['version'] == docs.VERSION
                  and 'tag' not in metadata.get('publishConfig', {}), 'Exact staged Docs package required')
            tag, options = DOCS_TAG, ['--fetch-retries=0']
        with tempfile.TemporaryDirectory(prefix='sealed-', dir=self.scratch.name) as folder:
            archive = Path(folder) / 'package.tgz'
            with archive.open('xb') as stream:
                os.chmod(archive, 0o600); stream.write(body)
            before_submit()
            try:
                result = subprocess.run([self.node, self.cli, 'publish', str(archive), '--ignore-scripts',
                                         '--access', 'public', '--tag', tag, '--provenance=false', '--registry=' + REGISTRY, *options],
                                        env={**self.env, 'NODE_AUTH_TOKEN': self.token}, cwd=self.scratch.name,
                                        capture_output=True, timeout=120)
            except subprocess.TimeoutExpired as error:
                raise publisher.npm_failure('publish', row, timed_out=True, stdout=error.output, stderr=error.stderr) from None
            if result.returncode:
                raise publisher.npm_failure('publish', row, code=result.returncode,
                                            stdout=result.stdout, stderr=result.stderr)

    def promote_docs_latest(self, name):
        check(name in docs.ORDER, 'Only the reviewed Docs pair is eligible')
        self._promote_latest(name, docs.VERSION)

    def promote_vue_latest(self, name):
        check(name in VUE_ORDER, 'Only the reviewed Vue JSX cohort is eligible')
        self._promote_latest(name, VUE_VERSION)

    def _promote_latest(self, name, version):
        row = {'name': name, 'version': version}
        try:
            result = subprocess.run([self.node, self.cli, 'dist-tag', 'add',
                                     name + '@' + version, 'latest', '--registry=' + REGISTRY,
                                     '--fetch-retries=0', '--ignore-scripts'],
                                    env={**self.env, 'NODE_AUTH_TOKEN': self.token}, cwd=self.scratch.name,
                                    capture_output=True, timeout=120)
        except subprocess.TimeoutExpired as error:
            raise publisher.npm_failure('dist-tag', row, timed_out=True, stdout=error.output, stderr=error.stderr) from None
        if result.returncode:
            raise publisher.npm_failure('dist-tag', row, code=result.returncode,
                                        stdout=result.stdout, stderr=result.stderr)


    def install_docs(self, rows, archives, *, midpoint):
        # Keep the existing selected npm executable and isolated config/cache.
        dependencies = {**{name: docs.VERSION for name in docs.ORDER}, 'react': '18.2.0', 'react-dom': '18.2.0'}
        with tempfile.TemporaryDirectory(prefix='consumer-', dir=self.scratch.name) as folder:
            root = Path(folder)
            config = root / 'public.npmrc'
            config.write_text('registry=' + REGISTRY + '/\n')
            if midpoint:
                (root / DOCS_TARS[docs.DOCS]).write_bytes(archives[docs.DOCS])
                dependencies[docs.DOCS] = 'file:' + DOCS_TARS[docs.DOCS]
            (root / 'package.json').write_text(json.dumps({'name': 'farm-docs-public-consumer',
                'version': '0.0.0', 'private': True, 'dependencies': dependencies}))
            def npm(*args):
                subprocess.run([self.node, self.cli, *args, '--ignore-scripts', '--no-audit', '--no-fund',
                                '--fetch-retries=0', '--registry=' + REGISTRY],
                               cwd=root, env={**self.env, 'NPM_CONFIG_USERCONFIG': str(config)},
                               capture_output=True, check=True, timeout=360)
            npm('install', '--package-lock-only')
            lock_file = root / 'package-lock.json'
            body = lock_file.read_bytes()
            lock = json.loads(body)
            packages = lock['packages']
            check(lock['lockfileVersion'] == 3 and packages['']['dependencies'] == dependencies, 'Exact clean lock required')
            installed = []
            for path, row in packages.items():
                if not path:
                    continue
                resolved = row.get('resolved', '')
                local = midpoint and path == 'node_modules/' + docs.DOCS
                if local:
                    check(resolved == dependencies[docs.DOCS], 'Original Docs peer was substituted')
                else:
                    best.selector.safe_tarball_url(resolved)
                check(docs.integrity(row.get('integrity')) and not row.get('link'), 'Unpinned public dependency')
                for name in docs.ORDER:
                    check(not path.endswith('node_modules/' + name) or path == 'node_modules/' + name,
                          'Nested Docs package rejected')
            npm('ci')
            check(lock_file.read_bytes() == body, 'Clean npm install altered the lock')
            for name in docs.ORDER:
                path = 'node_modules/' + name
                item = packages[path]
                check(item.get('version') == docs.VERSION and item.get('integrity') == rows[name]['integrity']
                      and (midpoint and name == docs.DOCS or docs.registry_url(name, item.get('resolved'))),
                      'Clean install resolved a different Docs archive')
                package = root / path
                metadata = json.loads((package / 'package.json').read_text())
                check(not package.is_symlink() and metadata.get('name') == name and metadata.get('version') == docs.VERSION,
                      'Clean install did not contain the exact package')
                docs.metadata_for(name, {field: metadata.get(field, {}) for field in docs.DEP_FIELDS})
                installed.append({**rows[name], 'resolved': item['resolved']})
        return installed

    def verify(self, row):
        # Existing OIDC writer's read-only lookup verifies exact registry bytes.
        return publisher.RegistryWriter({'GITHUB_ACTIONS': 'true'}, self.directory).lookup(row) == row['archiveSha256']


def wait_for_registry(writer, row, sleep=time.sleep):
    """Read only: a successful npm response may precede public visibility."""
    for delay in [1, 2, 4, 8, 15]:
        if writer.verify(row):
            return True
        sleep(delay)
    return writer.verify(row)


def publish_new_packages(manifest, directory, writer, save):
    rows = [row for row in manifest['packages'] if row['name'] in ALLOWLIST]
    check(len(rows) == 48 and {row['name'] for row in rows} == ALLOWLIST
          and all(row['version'] == '0.0.1' for row in rows), 'Fixed new-package inventory differs')
    report = {'kind': 'temporary-new-package-publication', 'sourceSHA': manifest['sourceSHA'],
              'complete': False, 'success': False, 'packages': [
                  {'name': row['name'], 'version': row['version'], 'status': 'not-attempted',
                   'uploadAttempted': False, 'outcomeUncertain': False} for row in rows]}
    save(report)
    for row, result in zip(rows, report['packages']):
        stage = 'name-preflight'
        try:
            if writer.exists(row):
                stage = 'existing-byte-check'
                check(writer.verify(row), 'Existing package bytes not confirmed')
                result.update(status='already-published', registryBytesVerified=True)
            else:
                stage = 'archive-validation'
                body = best.read_archive(directory / 'archives', row)
                publisher.npm_tarball.validate(row, body)
                # A second name-level 404 limits races. npm also enforces immutable versions.
                stage = 'name-recheck'
                if writer.exists(row):
                    stage = 'existing-byte-check'
                    check(writer.verify(row), 'Existing package bytes not confirmed')
                    result.update(status='already-published', registryBytesVerified=True)
                else:
                    result.update(status='upload-started', uploadAttempted=True, outcomeUncertain=True)
                    save(report)
                    stage = 'publish'
                    writer.publish(row, body)
                    stage = 'registry-readback'
                    check(wait_for_registry(writer, row), 'Registry bytes not confirmed')
                    result.update(status='published', outcomeUncertain=False, registryBytesVerified=True)
        except Exception as error:
            result['status'] = 'failed'
            result['failedStage'] = stage
            result['error'] = str(error) if isinstance(error, publisher.NpmCommandFailure) else 'Operation failed; raw diagnostic withheld'
            # Do not retry an uncertain upload or misrepresent a successful readback as a successful call.
            if result['outcomeUncertain']:
                try:
                    if writer.verify(row): result.update(outcomeUncertain=False, registryBytesVerified=True)
                except Exception:
                    pass
        save(report)
    report['complete'] = True
    report['success'] = all(row['status'] in ['published', 'already-published'] for row in report['packages'])
    save(report)
    return report


def verify_docs_source(environment, git, get):
    source = environment.get('GITHUB_SHA')
    check(docs.identity(source, 40) and environment.get('GITHUB_WORKFLOW_SHA') == source
          and environment.get('GITHUB_WORKFLOW_REF') == 'farm-fe/farm/' + WORKFLOW + '@refs/heads/main'
          and all(environment.get(key) == value for key, value in {
              'GITHUB_ACTIONS': 'true', 'GITHUB_REPOSITORY': 'farm-fe/farm', 'GITHUB_REPOSITORY_ID': '507542208',
              'GITHUB_REF': 'refs/heads/main', 'GITHUB_REF_PROTECTED': 'true', 'GITHUB_EVENT_NAME': 'workflow_dispatch',
              'GITHUB_RUN_ATTEMPT': '1', 'RUNNER_ENVIRONMENT': 'github-hosted', 'GITHUB_JOB': 'publish-new'}.items()),
          'Docs publication requires a first dispatch on protected main')
    commit, tree = git()
    check(commit == source and docs.identity(tree, 40), 'Exact local writer source differs')
    observed = get('/git/commits/' + source)
    check(observed.get('sha') == source and observed.get('tree', {}).get('sha') == tree, 'Exact main tree differs')
    return source, tree


def positive_input(environment, key):
    value = environment.get(key, '')
    check(re.fullmatch(r'[1-9][0-9]{0,17}', value), 'Invalid exact Actions identifier')
    return int(value)


def first_docs_run(get, current, source):
    history = get('/actions/workflows/temporary-new-packages.yaml/runs?branch=main&event=workflow_dispatch&per_page=100')
    runs = history['workflow_runs']
    check(type(history['total_count']) is int and history['total_count'] == len(runs) <= 100, 'Incomplete manual run history')
    pair = [run for run in runs if run.get('display_title') == DOCS_TITLE]
    check(len(pair) == 1 and all(pair[0].get(key) == value for key, value in {
        'id': current, 'run_attempt': 1, 'head_sha': source, 'status': 'in_progress'}.items()),
          'Previous or ambiguous Docs submission; reconcile read-only')
    branch = get('/branches/main')
    check(branch['name'] == 'main' and branch['protected'] is True and branch['commit']['sha'] == source,
          'Protected main changed; do not submit')


def read_docs_candidate(transport, producer, artifact_id, digest, source, tree):
    run = transport.get(f'/actions/runs/{producer}/attempts/1')
    check(all(run.get(key) == value for key, value in {
        'id': producer, 'run_attempt': 1, 'workflow_id': 428986974, 'path': DOCS_PRODUCER,
        'event': 'workflow_dispatch', 'head_sha': source, 'head_branch': 'main',
        'status': 'completed', 'conclusion': 'success'}.items())
        and run['repository']['id'] == run['head_repository']['id'] == 507542208, 'Exact Docs producer differs')
    jobs = entry.execution.jobs_for(transport, run)
    job = entry.evidence.successful_job(jobs, 'Build and verify frozen Docs pair')
    upload = [step for step in job['steps'] if step['name'] == 'Upload exact original Docs archives']
    check(job['run_id'] == producer and job['head_sha'] == source and job.get('run_attempt', 1) == 1 and len(upload) == 1
          and upload[0]['status'] == 'completed' and upload[0]['conclusion'] == 'success',
          'Original Docs artifact upload did not succeed')
    artifact = transport.get(f'/actions/artifacts/{artifact_id}')
    origin = artifact['workflow_run']
    check(artifact['id'] == artifact_id and artifact['name'] == f'farm-docs-pair-{source}-1'
          and artifact['digest'] == 'sha256:' + digest and artifact['expired'] is False
          and origin['id'] == producer and origin['head_sha'] == source and origin['head_branch'] == 'main'
          and origin['repository_id'] == origin['head_repository_id'] == 507542208,
          'Docs artifact metadata differs')
    check(0 < artifact['size_in_bytes'] < 65 * 1024**2, 'Docs artifact size exceeds bound')
    body = transport.archive(artifact_id)
    check(len(body) == artifact['size_in_bytes'] and hashlib.sha256(body).hexdigest() == digest, 'Docs ZIP bytes differ')
    with zipfile.ZipFile(io.BytesIO(body)) as zipped:
        items = zipped.infolist()
        check(len(items) == 3 and {item.filename for item in items} == {'frozen-pair.json', *DOCS_TARS.values()}
              and all(not item.is_dir() and stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG)
                      and 0 < item.file_size < (32768 if item.filename == 'frozen-pair.json' else 32 * 1024**2)
                      for item in items), 'Docs artifact must contain only the exact original pair and receipt')
        frozen = json.loads(zipped.read('frozen-pair.json'), object_pairs_hook=publisher.npm_tarball.unique_object)
        rows = docs.package_rows(frozen, kind='docs-frozen-pair-v1', source_sha=source, source_tree=tree)
        archives = {name: zipped.read(DOCS_TARS[name]) for name in docs.ORDER}
    for name, body in archives.items():
        row = rows[name]
        check(len(body) == row['archiveBytes'] and hashlib.sha256(body).hexdigest() == row['archiveSha256']
              and row['integrity'] == 'sha512-' + base64.b64encode(hashlib.sha512(body).digest()).decode(),
              'Docs archive bytes differ from the frozen receipt')
        metadata = publisher.npm_tarball.validate({'kind': 'npm', **row}, body)
        check(not (set(metadata.get('publishConfig', {})) & {'tag', 'provenance'}), 'Docs archive overrides staging policy')
        docs.metadata_for(name, {field: metadata.get(field, {}) for field in docs.DEP_FIELDS})
    return frozen, rows, archives


def docs_pair_report():
    return {'kind': 'temporary-docs-pair-publication', 'complete': False, 'success': False, 'packages': [
        {'name': name, 'version': docs.VERSION, 'status': 'not-attempted', 'uploadAttempted': False}
        for name in docs.ORDER]}


def publish_docs_pair(environment, output, token, *, git=None, transport=None, registry=None,
                      make_writer=NewPackageWriter, clock=time.monotonic, sleep=time.sleep):
    names = docs.ORDER
    report = docs_pair_report()
    def save():
        best.write_report(output, report)

    save()
    if git is None:
        def git():
            return subprocess.check_output(['git', 'rev-parse', 'HEAD', 'HEAD^{tree}'], text=True, timeout=10,
                env={'PATH': os.defpath, 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null',
                     'GIT_TERMINAL_PROMPT': '0'}).splitlines()
    transport = transport or entry.evidence.transport_module.GitHubReadOnly(
        'farm-fe/farm', environment.get('GH_TOKEN', ''), environment=environment, allow_archive=True)
    source, tree = verify_docs_source(environment, git, transport.get)
    current, producer, artifact_id = (positive_input(environment, key) for key in
        ('GITHUB_RUN_ID', 'DOCS_PRODUCER_RUN', 'DOCS_ARTIFACT_ID'))
    digest = environment.get('DOCS_ARTIFACT_SHA256')
    check(producer != current and docs.identity(digest, 64), 'Independently reviewed producer and digest required')
    first_docs_run(transport.get, current, source)
    frozen, rows, archives = read_docs_candidate(transport, producer, artifact_id, digest, source, tree)
    report.update(sourceSHA=source, sourceTree=tree, producerRun=producer, artifactId=artifact_id, artifactSHA256=digest)
    save()
    registry = registry or best.selector.Registry()

    def tags(name):
        data = registry.reader.json(REGISTRY + '/' + urllib.parse.quote(name, safe=''))
        values = data['dist-tags']
        check(data['name'] == name and isinstance(values, dict) and isinstance(values.get('latest'), str)
              and all(isinstance(value, str) for value in values.values()), 'Public package tag state differs')
        return values

    def exact(name):
        row = rows[name]
        public = registry.lookup({'kind': 'npm', **row}, verify_archive=True)
        if public['status'] == 'missing':
            return False
        check(public['status'] == 'published' and docs.registry_url(name, public.get('tarballURL'))
              and all(public.get(key) == value for key, value in row.items()), 'Public Docs bytes differ from frozen original')
        docs.metadata_for(name, public['metadata'])
        return True

    previous = {name: tags(name) for name in names}
    staged = {name: {**previous[name], DOCS_TAG: docs.VERSION} for name in names}
    for name in names:
        check(not exact(name) and DOCS_TAG not in previous[name], 'Existing version or stage tag; reconcile read-only')

    writer = make_writer(token, output.parent)
    try:
        for name, result in zip(names, report['packages']):
            if name == docs.DOCS:
                writer.install_docs(rows, archives, midpoint=True)
            def before_submit():
                check(not exact(name) and tags(name) == previous[name], 'Registry changed before submit')
                if name == docs.DOCS:
                    check(exact(docs.THEME) and tags(docs.THEME) == staged[docs.THEME], 'Theme changed after midpoint install')
                first_docs_run(transport.get, current, source)
                result.update(status='upload-started', uploadAttempted=True)
                save()
            try:
                writer.publish({'kind': 'npm', **rows[name]}, archives[name], docs_pair=True, before_submit=before_submit)
            except Exception:
                if not result['uploadAttempted']:
                    raise
                # A possible upload is never repeated, nor may it advance the pair.
                result.update(status='upload-outcome-unconfirmed')
                save()
                try:
                    result['registryBytesVerified'] = exact(name)
                finally:
                    save()
                raise ValueError('Possible upload; reconcile read-only') from None
            deadline = clock() + 1200
            while clock() < deadline:
                try:
                    if exact(name):
                        observed = tags(name)
                        check(observed in (previous[name], staged[name]), 'Public tags changed; stop')
                        if observed == staged[name]:
                            break
                except urllib.error.HTTPError as error:
                    if error.code not in (408, 429, 500, 502, 503, 504):
                        raise
                sleep(min(10, max(0, deadline - clock())))
            else:
                raise ValueError('Public visibility unresolved; do not retry')
            result.update(status='staged', registryBytesVerified=True)
            save()
        installed = {**frozen, 'kind': 'docs-public-install-v1', 'packages': writer.install_docs(rows, archives, midpoint=False)}
        report['publicProof'] = docs.verify_pair(frozen, installed, expected_source_sha=source,
                                                 expected_source_tree=tree, lookup=registry.lookup)
        check(all(tags(name) == staged[name] for name in names), 'Final staging or stable tags differ')
        report.update(complete=True, success=True)
        save()
        return report
    finally:
        writer.close()


def promote_docs_pair(environment, output, token, *, verify=None, git=None, get=None,
                      registry=None, make_writer=NewPackageWriter, sleep=time.sleep):
    # Existing signed archives only. No package publication happens in this mode.
    check(not any(environment.get(key) for key in
              ('DOCS_PRODUCER_RUN', 'DOCS_ARTIFACT_ID', 'DOCS_ARTIFACT_SHA256')),
          'Latest promotion has no user-supplied artifact inputs')
    if get is None:
        get = entry.evidence.transport_module.GitHubReadOnly(
            'farm-fe/farm', environment.get('GH_TOKEN', ''), environment=environment).get
    if git is None:
        def git():
            return subprocess.check_output(['git', 'rev-parse', 'HEAD', 'HEAD^{tree}'],
                text=True, timeout=10, env={'PATH': os.defpath, 'GIT_CONFIG_NOSYSTEM': '1',
                'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_TERMINAL_PROMPT': '0'}).splitlines()
    verify_docs_source(environment, git, get)
    if verify is None:
        verify = load('docs_latest_retained_reader', 'docs-retained-reader.py').verify_archived_proof
    proof = verify(Path(__file__).resolve().parent.parent)
    pairs = {row['name']: row for row in proof['packages']}
    check(len(proof['packages']) == 2 and set(pairs) == set(docs.ORDER), 'Reviewed Docs pair differs')
    registry = registry or best.selector.Registry()

    def tags(name):
        data = registry.reader.json(REGISTRY + '/' + urllib.parse.quote(name, safe=''))
        values = data.get('dist-tags')
        check(data.get('name') == name and isinstance(values, dict) and values.get(DOCS_TAG) == docs.VERSION
              and values.get('latest') in ('0.0.1', docs.VERSION), 'Unexpected Docs tag state')
        return values

    for name, row in pairs.items():
        check(row['version'] == docs.VERSION, 'Wrong Docs version')
        public = registry.lookup({'kind': 'npm', 'name': name, 'version': docs.VERSION}, verify_archive=True)
        check(public.get('status') == 'published' and docs.registry_url(name, public.get('tarballURL'))
              and public['tarballURL'] == row['resolved']
              and all(public.get(k) == row[k] for k in ('archiveSha256', 'archiveBytes', 'integrity')),
              'Public Docs bytes differ')
        metadata = docs.metadata_for(name, public['metadata'])
        check(hashlib.sha256(metadata.encode()).hexdigest() == row['metadataSha256'],
              'Public Docs dependencies differ')
    before = {name: tags(name) for name in docs.ORDER}
    wanted = {name: {**before[name], 'latest': docs.VERSION} for name in docs.ORDER}
    report = {'kind': 'docs-latest-promotion', 'complete': False, 'success': False,
              'packages': [{'name': name, 'version': docs.VERSION, 'status': 'not-attempted'}
                           for name in docs.ORDER]}
    best.write_report(output, report)
    writer = make_writer(token, output.parent)
    try:
        expected = before.copy()
        for result in report['packages']:
            name = result['name']
            check(all(tags(n) == expected[n] for n in docs.ORDER), 'Registry changed before the update')
            if before[name] != wanted[name]:
                result['status'] = 'update-attempted'
                best.write_report(output, report)
                writer.promote_docs_latest(name)
                for delay in (1, 2, 4, 8, 0):
                    seen = tags(name)
                    if seen == wanted[name]:
                        break
                    check(seen == before[name] and delay, 'Docs latest read-back differs')
                    sleep(delay)
            expected[name] = wanted[name]
            result['status'] = 'verified'
            best.write_report(output, report)
        check(all(tags(name) == wanted[name] for name in docs.ORDER), 'Final Docs pair read-back differs')
        report.update(complete=True, success=True)
        best.write_report(output, report)
        return report
    finally:
        writer.close()


def read_vue_release_proof(body):
    check(0 < len(body) < 1024 * 1024 and hashlib.sha256(body).hexdigest() == VUE_RELEASE_DIGEST,
          'Reviewed Vue JSX artifact differs')
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        items = archive.infolist()
        check(len(items) == 1 and items[0].filename == 'results.json'
              and stat.S_IFMT(items[0].external_attr >> 16) in (0, stat.S_IFREG)
              and 0 < items[0].file_size < 1024 * 1024, 'Unexpected Vue JSX artifact contents')
        report = json.loads(archive.read(items[0]), object_pairs_hook=publisher.npm_tarball.unique_object)
    check(report.get('kind') == 'npm-package-publication-results' and report.get('runId') == VUE_RELEASE_RUN
          and report.get('sourceSHA') == VUE_RELEASE_SOURCE and report.get('attempt') == 1,
          'Original Vue JSX publication report identity differs')
    selected = [row for row in report['packages'] if row.get('name') in VUE_ORDER]
    check(len(selected) == len(VUE_ORDER) and {row['name'] for row in selected} == set(VUE_ORDER),
          'Reviewed Vue JSX cohort differs')
    for row in selected:
        check(row.get('version') == VUE_VERSION and row.get('publishOutcome', {}).get('accepted') is True
              and row.get('registryBytesVerified') is True and row.get('registryMetadataVerified') is True
              and row.get('outcomeUncertain') is False and docs.integrity(row.get('integrity')),
              'Vue JSX requires completed original upload and verified public bytes')
    return {row['name']: row for row in selected}


def vue_latest_report():
    return {'kind': 'vue-jsx-latest-promotion', 'sourceRun': VUE_RELEASE_RUN, 'sourceAttempt': 1,
            'sourceArtifact': VUE_RELEASE_ARTIFACT, 'complete': False, 'success': False,
            'packages': [{'name': name, 'version': VUE_VERSION, 'status': 'not-attempted',
                          'uploadAttempted': False} for name in VUE_ORDER]}


def promote_vue_cohort(output, token, proof, *, registry=None, make_writer=NewPackageWriter, sleep=time.sleep):
    registry = registry or best.selector.Registry()
    stage_tag = 'farm-release-' + VUE_VERSION
    report = vue_latest_report()

    def save():
        best.write_report(output, report)

    def latest(name):
        data = registry.reader.json(REGISTRY + '/' + urllib.parse.quote(name, safe=''))
        tags = data.get('dist-tags')
        v = data.get('versions', {}).get(VUE_VERSION, {})
        check(data.get('name') == name and isinstance(tags, dict) and tags.get(stage_tag) == VUE_VERSION
              and v.get('name') == name and v.get('version') == VUE_VERSION
              and v.get('dist', {}).get('integrity') == proof[name]['integrity']
              and tags.get('latest') in ('0.0.1', VUE_VERSION),
              'Unexpected Vue JSX version, bytes or tag state; never downgrade')
        return tags['latest']

    save()
    # Verify the *entire* cohort before allowing any mutation, then recheck each
    # latest just before writing; the public registry has no CAS for npm tags.
    for name in VUE_ORDER:
        latest(name)
    writer = make_writer(token, output.parent)
    try:
        for result in report['packages']:
            name = result['name']
            if name == VUE_MAIN:
                check(all(latest(platform) == VUE_VERSION for platform in VUE_ORDER[:-1]),
                      'Vue JSX platform tags must be verified before the main package')
            if latest(name) != VUE_VERSION:
                result['status'] = 'update-attempted'
                save()
                try:
                    writer.promote_vue_latest(name)
                except publisher.NpmCommandFailure as error:
                    result['error'] = str(error)
                    save()
                    raise
                for delay in (1, 2, 4, 8, 0):
                    if latest(name) == VUE_VERSION:
                        break
                    check(delay, 'Vue JSX latest not yet visible; stop before next package')
                    sleep(delay)
            result['status'] = 'verified'
            save()
        check(all(latest(name) == VUE_VERSION for name in VUE_ORDER), 'Final Vue JSX cohort read-back differs')
        report.update(complete=True, success=True)
        save()
        return report
    finally:
        writer.close()


def promote_vue_from_actions(environment, output, token):
    check(not any(environment.get(key) for key in ('DOCS_PRODUCER_RUN', 'DOCS_ARTIFACT_ID', 'DOCS_ARTIFACT_SHA256')),
          'Vue JSX recovery accepts no caller-supplied artifact inputs')
    transport = entry.evidence.transport_module.GitHubReadOnly(
        'farm-fe/farm', environment.get('GH_TOKEN', ''), environment=environment, allow_archive=True)
    def git():
        return subprocess.check_output(['git', 'rev-parse', 'HEAD', 'HEAD^{tree}'],
            text=True, timeout=10, env={'PATH': os.defpath, 'GIT_CONFIG_NOSYSTEM': '1',
            'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_TERMINAL_PROMPT': '0'}).splitlines()
    verify_docs_source(environment, git, transport.get)
    artifact = transport.get(f'/actions/artifacts/{VUE_RELEASE_ARTIFACT}')
    origin = artifact.get('workflow_run', {})
    check(artifact.get('id') == VUE_RELEASE_ARTIFACT and artifact.get('expired') is False
          and artifact.get('digest') == 'sha256:' + VUE_RELEASE_DIGEST
          and artifact.get('name') == f'npm-publication-results-{VUE_RELEASE_RUN}-1'
          and type(artifact.get('size_in_bytes')) is int and 0 < artifact['size_in_bytes'] < 1024 * 1024
          and origin.get('id') == VUE_RELEASE_RUN and origin.get('head_sha') == VUE_RELEASE_SOURCE
          and origin.get('head_branch') == 'main'
          and origin.get('repository_id') == origin.get('head_repository_id') == 507542208,
          'Actions did not return the reviewed Vue JSX report')
    body = transport.archive(VUE_RELEASE_ARTIFACT)
    check(len(body) == artifact['size_in_bytes'], 'Vue JSX report size differs')
    return promote_vue_cohort(output, token, read_vue_release_proof(body))


def main():
    token = os.environ.pop('NPM_BYPASS_2FA_TOKEN', None)
    parser = argparse.ArgumentParser(); parser.add_argument('--candidate', required=True); parser.add_argument('--output', required=True)
    args = parser.parse_args(); directory = Path(args.candidate); output = Path(args.output)
    initial = {'kind': 'temporary-new-package-publication', 'complete': False, 'success': False,
               'packages': [{'name': name, 'version': '0.0.1', 'status': 'not-attempted',
                             'uploadAttempted': False} for name in sorted(ALLOWLIST)]}
    mode = os.environ.get('PUBLICATION', 'new-names')
    if mode == 'new-names':
        best.write_report(output, initial)
    elif mode == DOCS_MODE:
        best.write_report(output, docs_pair_report())
    elif mode == VUE_LATEST_MODE:
        best.write_report(output, vue_latest_report())
    try:
        check(os.environ.get('CONFIRM_PUBLICATION') == 'true', 'Explicit workflow confirmation required')
        check(isinstance(token, str) and token, 'Bypass token missing')
        if mode == VUE_LATEST_MODE:
            with best.Deadline(seconds=25 * 60).guard():
                return 0 if promote_vue_from_actions(os.environ, output, token)['success'] else 1
        if mode == 'docs-latest':
            with best.Deadline(seconds=15 * 60).guard():
                return 0 if promote_docs_pair(os.environ, output, token)['success'] else 1
        if mode == DOCS_MODE:
            with best.Deadline(seconds=65 * 60).guard():
                return 0 if publish_docs_pair(os.environ, output, token)['success'] else 1
        check(mode == 'new-names', 'Unknown fixed publication scope')
        manifest = verify_candidate(directory, os.environ)
        writer = NewPackageWriter(token, directory / 'archives')
        token = None
        try:
            with best.Deadline(seconds=65 * 60).guard():
                report = publish_new_packages(manifest, directory, writer, lambda value: best.write_report(output, value))
        finally:
            writer.close()
        return 0 if report['success'] else 1
    except (Exception, best.PublicationInterrupted, KeyboardInterrupt):
        if output.exists():
            report = json.loads(output.read_text(encoding='utf-8'))
            report['success'] = False
            report['error'] = 'Preparation or publication interrupted; inspect per-package status'
            best.write_report(output, report)
        print('Temporary publication failed; see the results artifact. Raw diagnostics withheld.')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
