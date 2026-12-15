"""Fixed-scope patch release of @farmfe/plugin-module-federation@2.0.1 from one exact signed protected-main push build.

Reuses the existing first-upload token mechanism (temporary-new-packages.NewPackageWriter: isolated HOME,
token-only userconfig, controlled npm) but never its no-provenance publish: the only upload path is
`npm publish --provenance`. A dry run is the default; it never receives the publication token and never writes.
The general uploader lanes (temporary-new-packages modes, incremental-release) are not modified.
"""
# cspell:words readback oidc userconfig NOSYSTEM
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
from types import SimpleNamespace
import urllib.error
import urllib.parse
import zipfile


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


tnp = load('mf_first_upload_token_writer', 'temporary-new-packages.py')
provenance = load('mf_first_upload_release_provenance', 'release-provenance.py')
best, publisher, entry, check = tnp.best, tnp.publisher, tnp.entry, tnp.check

REPOSITORY, REPOSITORY_ID = 'farm-fe/farm', '507542208'
WORKFLOW = '.github/workflows/mf-first-upload-publish.yaml'
JOB = 'publish-mf'
SUBMIT_TITLE = 'MF 2.0.1 patch release (submit)'
DRY_TITLE = 'MF 2.0.1 patch release (dry run)'
NAME, VERSION = '@farmfe/plugin-module-federation', '2.0.1'
PRODUCER = provenance.CALLERS['mf']  # sealed only on a main push; a manual dispatch of it is never accepted
CONSUMER_JOBS = tuple('clean-consumers (' + name + ')' for name in ('ubuntu-24.04', 'macos-latest', 'windows-latest'))
TARBALL = 'farmfe-plugin-module-federation-2.0.1.tgz'
ABIS = ('darwin-arm64', 'linux-x64-gnu', 'win32-x64-msvc')
MEMBERS = frozenset({TARBALL, 'receipt.json', *('legal-inputs-' + abi + '.json' for abi in ABIS)})
RECEIPT_KEYS = frozenset({'schemaVersion', 'name', 'version', 'file', 'sha256', 'size', 'sourceCommit', 'sourceTree',
                          'run', 'toolchainSha256', 'lockSha256', 'native', 'unpackedSize',
                          'licenseReviewComplete', 'publicationAuthorized', 'published'})
PROVENANCE_PREDICATE = 'https://slsa.dev/provenance/v1'
# Same environment the existing OIDC publisher gives npm (incremental-release-publish.py RegistryWriter.npm).
OIDC_ENV = ('CI', 'GITHUB_ACTIONS', 'GITHUB_SERVER_URL', 'GITHUB_REPOSITORY', 'GITHUB_REPOSITORY_ID',
            'GITHUB_REPOSITORY_OWNER_ID', 'GITHUB_EVENT_NAME', 'GITHUB_REF', 'GITHUB_SHA', 'GITHUB_WORKFLOW_REF',
            'GITHUB_RUN_ID', 'GITHUB_RUN_ATTEMPT', 'RUNNER_ENVIRONMENT',
            'ACTIONS_ID_TOKEN_REQUEST_URL', 'ACTIONS_ID_TOKEN_REQUEST_TOKEN')
PUBLISH_ARGS = ('publish', '<archive>', '--ignore-scripts', '--access', 'public', '--tag', 'latest',
                '--provenance', '--registry=' + tnp.REGISTRY, '--fetch-retries=0')
SHA = re.compile(r'[0-9a-f]{40}')
PREVIOUS = '2.0.0'
PREVIOUS_INTEGRITY = 'sha512-oIIzyvTswkfW34YWPG3D2Sh+4sGOnTsfBnalZq/uXNhoWVnsjPGnZLdv4j9lZkBAhwFPY2jlQ3Iqr1GGexy3Lw=='
PIN_KEYS = ('sourceSHA', 'sourceTree', 'run', 'attempt', 'artifactId', 'artifactSha256')
# The producer's push paths: any change to these after the pinned build makes that build stale.
BUILD_INPUTS = ('.github/workflows/mf-bundle-*.yaml', 'rust-plugins/module-federation/**', 'scripts/prepare-mf-single-package*',
                'scripts/verify-mf-single-consumer.mjs', 'scripts/mf-single-browser-probe.mjs', 'scripts/release-archive.mjs',
                'scripts/v2-npm-cli.mjs', 'scripts/v2-normal-pack-contract.mjs', 'packages/core/package.json',
                'rust-toolchain.toml', 'Cargo.lock', 'Cargo.toml', 'patches/**', '.cargo/**', 'LICENSE', 'crates/**', 'rust-ecosystem/**')
BUILD_INPUT = re.compile('|'.join('(?:' + re.escape(pattern).replace(r'\*\*', '.*').replace(r'\*', '[^/]*') + ')'
                                  for pattern in BUILD_INPUTS))


class ProvenanceWriter(tnp.NewPackageWriter):
    """The existing token writer with its legacy no-provenance publish removed."""
    def publish(self, *args, **kwargs):
        raise ValueError('The no-provenance first-upload path is not available for MF')

    def publish_with_provenance(self, row, body, oidc, before_submit):
        check(row.get('name') == NAME and row.get('version') == VERSION, 'Only the fixed MF scope may be uploaded')
        check(hashlib.sha256(body).hexdigest() == row['archiveSha256'], 'Archive bytes differ')
        publisher.npm_tarball.validate(row, body)
        check(set(oidc) <= set(OIDC_ENV) and oidc.get('ACTIONS_ID_TOKEN_REQUEST_URL')
              and oidc.get('ACTIONS_ID_TOKEN_REQUEST_TOKEN'), 'npm provenance requires the Actions OIDC request')
        with tempfile.TemporaryDirectory(prefix='sealed-', dir=self.scratch.name) as folder:
            archive = Path(folder) / TARBALL
            with archive.open('xb') as stream:
                os.chmod(archive, 0o600); stream.write(body)
            before_submit()
            argv = [self.node, self.cli, *(str(archive) if value == '<archive>' else value for value in PUBLISH_ARGS)]
            try:
                result = subprocess.run(argv, env={**self.env, **oidc, 'NODE_AUTH_TOKEN': self.token},
                                        cwd=self.scratch.name, capture_output=True, timeout=180)
            except subprocess.TimeoutExpired as error:
                raise publisher.npm_failure('publish', row, timed_out=True, stdout=error.output, stderr=error.stderr) from None
            if result.returncode:
                raise publisher.npm_failure('publish', row, code=result.returncode, stdout=result.stdout, stderr=result.stderr)


def default_git():
    return subprocess.check_output(['git', 'rev-parse', 'HEAD', 'HEAD^{tree}'], text=True, timeout=10,
        env={'PATH': os.defpath, 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null',
             'GIT_TERMINAL_PROMPT': '0'}).splitlines()


def verify_current(environment, git, get):
    source = environment.get('GITHUB_SHA', '')
    expected = {'GITHUB_ACTIONS': 'true', 'GITHUB_REPOSITORY': REPOSITORY, 'GITHUB_REPOSITORY_ID': REPOSITORY_ID,
                'GITHUB_REF': 'refs/heads/main', 'GITHUB_REF_PROTECTED': 'true', 'GITHUB_EVENT_NAME': 'workflow_dispatch',
                'GITHUB_WORKFLOW_REF': REPOSITORY + '/' + WORKFLOW + '@refs/heads/main', 'GITHUB_WORKFLOW_SHA': source,
                'GITHUB_RUN_ATTEMPT': '1', 'RUNNER_ENVIRONMENT': 'github-hosted', 'GITHUB_JOB': JOB}
    check(SHA.fullmatch(source) and all(environment.get(key) == value for key, value in expected.items()),
          'MF upload requires a first-attempt dispatch of its own workflow on protected main')
    commit, tree = git()
    check(commit == source and SHA.fullmatch(tree), 'Exact local writer source differs')
    observed = get('/git/commits/' + source)
    check(observed.get('sha') == source and observed.get('tree', {}).get('sha') == tree, 'Exact main tree differs')
    return source, tree


def main_unchanged(get, source):
    branch = get('/branches/main')
    check(branch.get('name') == 'main' and branch.get('protected') is True
          and branch.get('commit', {}).get('sha') == source, 'Protected main moved; do not submit')


def build_source(get, source, tree, pin, selected):
    """The commit whose signed build may be uploaded: the current commit, or exactly the reviewed pin.

    Without a pin only the build of this same commit qualifies (dry-run verification of the one build).
    With a pin, every selected identity must equal it, the pinned commit/tree must be real main history of the
    current protected main, and no build input may have changed since; no other or older build can be chosen.
    """
    if pin is None:
        return source, tree
    check(isinstance(pin, dict) and set(pin) == set(PIN_KEYS) and SHA.fullmatch(pin['sourceSHA']) and SHA.fullmatch(pin['sourceTree'])
          and all(type(pin[key]) is int and 0 < pin[key] < 2 ** 63 for key in ('run', 'attempt', 'artifactId'))
          and pin['attempt'] <= 32 and re.fullmatch(r'[0-9a-f]{64}', pin['artifactSha256']), 'Reviewed MF pin is malformed')
    check(set(selected) == set(PIN_KEYS[2:]) and all(selected[key] == pin[key] for key in selected),
          'Selected MF build differs from the reviewed pin')
    if pin['sourceSHA'] == source:
        check(pin['sourceTree'] == tree, 'Reviewed MF pin tree differs')
        return source, tree
    commit = get('/git/commits/' + pin['sourceSHA'])
    check(commit.get('sha') == pin['sourceSHA'] and commit.get('tree', {}).get('sha') == pin['sourceTree'],
          'Reviewed MF pin commit or tree differs')
    comparison = get('/compare/' + pin['sourceSHA'] + '...' + source)
    check(comparison.get('status') == 'ahead' and comparison.get('base_commit', {}).get('sha') == pin['sourceSHA']
          and comparison.get('merge_base_commit', {}).get('sha') == pin['sourceSHA'] and comparison.get('behind_by') == 0,
          'Reviewed MF build is not main history of the current protected main')
    files = comparison.get('files')
    # GitHub lists at most 300 changed files; a possibly truncated diff cannot prove the build is current.
    check(isinstance(files, list) and 0 < len(files) < 300, 'Complete change list since the pinned build required')
    changed = [name for row in files for name in (row.get('filename'), row.get('previous_filename')) if name is not None]
    check(all(isinstance(name, str) and name for name in changed), 'Invalid change list since the pinned build')
    check(not any(BUILD_INPUT.fullmatch(name) for name in changed), 'MF build inputs changed since the pinned build; it is stale')
    return pin['sourceSHA'], pin['sourceTree']


def current_run(get, current, source, submit):
    history = get('/actions/workflows/' + Path(WORKFLOW).name + '/runs?branch=main&event=workflow_dispatch&per_page=100')
    runs = history['workflow_runs']
    check(type(history.get('total_count')) is int and history['total_count'] == len(runs) <= 100, 'Incomplete run history')
    mine = [run for run in runs if run.get('id') == current]
    check(len(mine) == 1 and all(mine[0].get(key) == value for key, value in {
        'run_attempt': 1, 'head_sha': source, 'status': 'in_progress',
        'display_title': SUBMIT_TITLE if submit else DRY_TITLE}.items()), 'Current run identity differs')
    if submit:
        check(not any(run.get('id') != current and run.get('display_title') == SUBMIT_TITLE for run in runs),
              'A previous MF submission exists; reconcile read-only')


def read_producer(transport, producer, attempt, artifact_id, digest, source, tree, *, proof_provider=None):
    """Accept only the bundle the existing release signer sealed for a main push of the MF producer.

    The run, origin attempt, artifact ID and role are selected explicitly and must match the signed manifest;
    production verification is release-provenance.verified_run (pinned gh attestation verifier). `proof_provider`
    is the same offline seam the existing signer tests use and is never set by main().
    """
    latest = transport.get(f'/actions/runs/{producer}')
    check(all(latest.get(key) == value for key, value in {
        'id': producer, 'path': PRODUCER, 'event': 'push', 'head_sha': source, 'head_branch': 'main',
        'status': 'completed', 'conclusion': 'success'}.items())
        and type(latest.get('run_attempt')) is int and attempt <= latest['run_attempt'] <= 32
        and latest['repository']['id'] == latest['head_repository']['id'] == int(REPOSITORY_ID),
        'MF producer must be a completed successful main push of ' + PRODUCER)
    jobs = entry.execution.jobs_for(transport, latest)
    for name in CONSUMER_JOBS:
        entry.evidence.successful_job(jobs, name)
    artifact, origin, job = provenance.find_frozen_binding(transport, {'sha': source, 'tree': tree}, 'mf', producer,
        latest['run_attempt'], artifact_id, 'bundle', proof_provider=proof_provider)
    check(origin.get('run_attempt') == attempt and job.get('name') == 'bundle', 'Signed MF producer attempt differs')
    check(artifact.get('id') == artifact_id and artifact.get('digest') == 'sha256:' + digest
          and artifact.get('name') == f'mf-one-package-candidate-{source}-{attempt}', 'Signed MF artifact differs')
    check(0 < artifact['size_in_bytes'] <= 110 * 1024 ** 2, 'MF artifact exceeds bound')
    body = transport.archive(artifact_id)
    check(len(body) == artifact['size_in_bytes'] and hashlib.sha256(body).hexdigest() == digest, 'MF ZIP bytes differ')
    with zipfile.ZipFile(io.BytesIO(body)) as zipped:
        items = zipped.infolist()
        check(len(items) == len(MEMBERS) and {item.filename for item in items} == MEMBERS
              and all(not item.is_dir() and stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG)
                      and 0 < item.file_size for item in items),
              'MF artifact must contain only the bundle, its receipt and the three legal inputs')
        files = {item.filename: zipped.read(item) for item in items}
    receipt = json.loads(files['receipt.json'], object_pairs_hook=publisher.npm_tarball.unique_object)
    tgz = files[TARBALL]
    sha256 = hashlib.sha256(tgz).hexdigest()
    check(isinstance(receipt, dict) and set(receipt) == RECEIPT_KEYS and receipt['schemaVersion'] == 1
          and receipt['name'] == NAME and receipt['version'] == VERSION and receipt['file'] == TARBALL
          and receipt['sha256'] == sha256 and receipt['size'] == len(tgz)
          and receipt['sourceCommit'] == source and receipt['sourceTree'] == tree
          and receipt['run'] == {'runId': str(producer), 'runAttempt': str(attempt)} and receipt['published'] is False,
          'MF receipt differs from the exact producer and bundle')
    native = receipt['native']
    check(isinstance(native, list) and sorted(row.get('abi') for row in native) == sorted(ABIS)
          and all(row.get('sourceCommit') == source and row.get('sourceTree') == tree
                  and row.get('legalInputsSha256') == hashlib.sha256(files['legal-inputs-' + row['abi'] + '.json']).hexdigest()
                  for row in native), 'MF native receipts differ')
    row = {'kind': 'npm', 'name': NAME, 'version': VERSION, 'archiveBytes': len(tgz), 'archiveSha256': sha256,
           'integrity': 'sha512-' + base64.b64encode(hashlib.sha512(tgz).digest()).decode()}
    metadata = publisher.npm_tarball.validate(row, tgz)  # includes the farm-fe/farm provenance repository check
    check('publishConfig' not in metadata and 'scripts' not in metadata, 'MF manifest policy differs')
    return row, tgz


def registry_state(reader, row):
    try:
        data = reader.json(tnp.REGISTRY + '/' + urllib.parse.quote(row['name'], safe=''))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return 'absent', None
        raise ValueError('Registry package lookup failed') from None
    check(data.get('name') == row['name'], 'Registry package identity differs')
    version = (data.get('versions') or {}).get(row['version'])
    if version is not None:
        return 'version-exists', version
    previous = (data.get('versions') or {}).get(PREVIOUS) or {}
    check((data.get('dist-tags') or {}).get('latest') == PREVIOUS
          and (previous.get('dist') or {}).get('integrity') == PREVIOUS_INTEGRITY
          and has_provenance(previous), 'Expected the signed 2.0.0 predecessor at latest')
    return 'upgrade', None


def has_provenance(version):
    attestations = ((version or {}).get('dist') or {}).get('attestations') or {}
    return (attestations.get('provenance') or {}).get('predicateType') == PROVENANCE_PREDICATE


def run(environment, output, token, *, submit, git=default_git, transport=None, reader=None, verify=None,
        make_writer=ProvenanceWriter, sleep=time.sleep, proof_provider=None,
        pin=None):
    report = {'kind': 'mf-first-upload', 'schemaVersion': 1, 'mode': 'submit' if submit else 'dry-run',
              'complete': False, 'success': False,
              'package': {'name': NAME, 'version': VERSION, 'status': 'not-attempted', 'uploadAttempted': False}}
    def save():
        best.write_report(output, report)
    save()
    if submit:
        check(environment.get('GITHUB_ACTOR_ID') == '8372439' and environment.get('CONFIRM_PUBLICATION') == 'true',
              'Only the designated owner may confirm MF publication')
        check(isinstance(token, str) and token and not any(c in token for c in '\0\r\n'), 'Publication token missing')
    else:
        check(not token, 'A dry run must not receive the publication token')
    transport = transport or entry.evidence.transport_module.GitHubReadOnly(
        REPOSITORY, environment.get('GH_TOKEN', ''), environment=environment, allow_archive=True)
    source, tree = verify_current(environment, git, transport.get)
    current, producer, attempt, artifact_id = (tnp.positive_input(environment, key) for key in
        ('GITHUB_RUN_ID', 'MF_PRODUCER_RUN', 'MF_PRODUCER_ATTEMPT', 'MF_ARTIFACT_ID'))
    digest = environment.get('MF_ARTIFACT_SHA256', '')
    check(producer != current and attempt <= 32 and re.fullmatch(r'[0-9a-f]{64}', digest),
          'Exact producer run, attempt and artifact digest required')
    current_run(transport.get, current, source, submit)
    main_unchanged(transport.get, source)
    # A manual dispatch must select an exact artifact. The signed manifest below independently
    # binds its identity and bytes to a successful protected-main push and all three consumers.
    if pin is None:
        pin = dict(sourceSHA=source, sourceTree=tree, run=producer, attempt=attempt,
                   artifactId=artifact_id, artifactSha256=digest)
    build_sha, build_tree = build_source(transport.get, source, tree, pin,
        {'run': producer, 'attempt': attempt, 'artifactId': artifact_id, 'artifactSha256': digest})
    row, tgz = read_producer(transport, producer, attempt, artifact_id, digest, build_sha, build_tree, proof_provider=proof_provider)
    report.update(sourceSHA=source, sourceTree=tree, buildSourceSHA=build_sha, buildSourceTree=build_tree, pinned=pin is not None,
                  producerRun=producer, producerAttempt=attempt, artifactId=artifact_id,
                  artifactSHA256=digest, archiveSha256=row['archiveSha256'], integrity=row['integrity'],
                  # Exact identity a later npm trusted-publisher (OIDC) binding must name.
                  trustedPublisherBinding={'repository': REPOSITORY, 'repositoryId': int(REPOSITORY_ID),
                                           'workflow': WORKFLOW, 'workflowRef': environment['GITHUB_WORKFLOW_REF'],
                                           'workflowSha': source, 'job': JOB, 'environment': None})
    save()
    reader = reader or entry.evidence.registry_module.RegistryReadOnly()
    verify = verify or (lambda value: publisher.RegistryWriter({'GITHUB_ACTIONS': 'true'}, Path('.')).lookup(value)
                        == value['archiveSha256'])
    state, version = registry_state(reader, row)
    if state == 'version-exists':
        check(verify(row), 'Existing MF 2.0.1 bytes differ from the frozen archive')
        report['package'].update(status='already-published', registryBytesVerified=True, provenance=has_provenance(version))
        check(report['package']['provenance'], 'Existing MF 2.0.1 has no npm provenance')
        report.update(complete=True, success=True); save()
        return report
    check(state == 'upgrade', 'MF patch requires its published predecessor')
    oidc = {key: environment[key] for key in OIDC_ENV if environment.get(key)}
    if not submit:
        report['package']['status'] = 'eligible'
        report['wouldRun'] = ['npm', *PUBLISH_ARGS]
        report.update(complete=True, success=True); save()
        return report
    check(oidc.get('ACTIONS_ID_TOKEN_REQUEST_URL') and oidc.get('ACTIONS_ID_TOKEN_REQUEST_TOKEN'),
          'npm provenance requires id-token: write; refusing to upload without it')
    writer = make_writer(token, output.parent)
    try:
        def before_submit():
            check(registry_state(reader, row)[0] == 'upgrade', 'Registry changed before submit')
            main_unchanged(transport.get, source)
            current_run(transport.get, current, source, True)
            report['package'].update(status='upload-started', uploadAttempted=True); save()
        try:
            writer.publish_with_provenance(row, tgz, oidc, before_submit)
        except Exception:
            if not report['package']['uploadAttempted']:
                raise
            report['package']['status'] = 'upload-outcome-unconfirmed'; save()
            raise ValueError('Possible upload; reconcile read-only and never retry') from None
        # npm may expose a staging record or metadata before the public archive is readable.
        # Retry only reads, never the upload.
        for delay in [0, 5, 10, 15] + [30] * 18:
            sleep(delay)
            state, version = registry_state(reader, row)
            if state == 'version-exists' and has_provenance(version):
                try:
                    if verify(row):
                        break
                except (urllib.error.HTTPError, publisher.RegistryReadFailure):
                    continue
        else:
            raise ValueError('Registry bytes or provenance not confirmed')
        report['package'].update(status='published', registryBytesVerified=True, provenance=True)
        report.update(complete=True, success=True); save()
        return report
    finally:
        writer.close()


def main():
    token = os.environ.pop('NPM_BYPASS_2FA_TOKEN', '') or None
    parser = argparse.ArgumentParser(); parser.add_argument('--output', required=True)
    output = Path(parser.parse_args().output)
    submit = os.environ.get('MF_SUBMIT') == 'true'
    try:
        check(os.environ.get('MF_SUBMIT') in ('true', 'false'), 'Explicit submit input required')
        check(not submit or os.environ.get('CONFIRM_PUBLICATION') == 'true', 'Explicit workflow confirmation required')
        with best.Deadline(seconds=40 * 60).guard():
            return 0 if run(os.environ, output, token, submit=submit)['success'] else 1
    except (Exception, best.PublicationInterrupted, KeyboardInterrupt):
        if output.exists():
            report = json.loads(output.read_text(encoding='utf-8'))
            report.update(success=False, error='Refused or interrupted; inspect package status')
            best.write_report(output, report)
        print('MF patch release refused or failed; see the results artifact. Raw diagnostics withheld.')
        return 1
    finally:
        token = None


if __name__ == '__main__':
    raise SystemExit(main())
