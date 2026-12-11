// cspell:words noprofile norc pipefail mkdtemp tmpdir
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import YAML from 'yaml';

const file = new URL('../.github/workflows/mf-bundle-candidate.yaml', import.meta.url);
const raw = fs.readFileSync(file, 'utf8');
const workflow = YAML.parse(raw);
const guardStep = workflow.jobs.guard.steps[0];
const MAIN = 'a'.repeat(40);
const SCOPE = '@farmfe/plugin-module-federation@2.0.0';

// Run the committed guard script, as GitHub runs it, with `git` replaced by a stub that prints `remoteMain`.
function runGuard(overrides = {}, remoteMain = MAIN, gitExit = 0) {
  const bin = fs.mkdtempSync(path.join(os.tmpdir(), 'mf-guard-'));
  try {
    fs.writeFileSync(path.join(bin, 'git'),
      `#!/bin/sh\n[ "$1 $2 $3" = "ls-remote https://github.com/farm-fe/farm.git refs/heads/main" ] || exit 9\n` +
      `printf '%s\\trefs/heads/main\\n' '${remoteMain}'\nexit ${gitExit}\n`, { mode: 0o755 });
    const env = {
      PATH: `${bin}:/usr/bin:/bin`, GITHUB_REPOSITORY: 'farm-fe/farm', GITHUB_REPOSITORY_ID: '507542208',
      GITHUB_EVENT_NAME: 'workflow_dispatch', GITHUB_REF: 'refs/heads/main', GITHUB_REF_PROTECTED: 'true',
      GITHUB_WORKFLOW_REF: 'farm-fe/farm/.github/workflows/mf-bundle-candidate.yaml@refs/heads/main',
      GITHUB_WORKFLOW_SHA: MAIN, GITHUB_SHA: MAIN, GITHUB_RUN_ATTEMPT: '1',
      PACKAGE: SCOPE, SOURCE_SHA: MAIN, ...overrides,
    };
    return spawnSync('bash', ['--noprofile', '--norc', '-eo', 'pipefail', '-c', guardStep.run], { env, encoding: 'utf8' });
  } finally {
    fs.rmSync(bin, { recursive: true, force: true });
  }
}

test('positive: fixed MF scope dispatched at exact protected main is accepted', () => {
  const result = runGuard();
  assert.equal(result.status, 0, result.stderr);
  assert.match(result.stdout, /Dispatch accepted: @farmfe\/plugin-module-federation@2\.0\.0 at protected main a{40}/);
});

const refusals = {
  'other repository': { GITHUB_REPOSITORY: 'someone/farm' },
  'other repository id': { GITHUB_REPOSITORY_ID: '1' },
  'other event': { GITHUB_EVENT_NAME: 'push' },
  'non-main branch': { GITHUB_REF: 'refs/heads/topic' },
  'tag ref': { GITHUB_REF: 'refs/tags/v2.0.0' },
  'unprotected ref': { GITHUB_REF_PROTECTED: 'false' },
  'workflow file from another ref': { GITHUB_WORKFLOW_REF: 'farm-fe/farm/.github/workflows/mf-bundle-candidate.yaml@refs/heads/topic' },
  'workflow sha differs': { GITHUB_WORKFLOW_SHA: 'b'.repeat(40) },
  'rerun attempt': { GITHUB_RUN_ATTEMPT: '2' },
  'other package': { PACKAGE: '@farmfe/plugin-module-federation@2.0.1' },
  'empty package': { PACKAGE: '' },
  'source sha differs': { SOURCE_SHA: 'c'.repeat(40) },
  'short source sha': { SOURCE_SHA: 'a'.repeat(7) },
  'uppercase source sha': { SOURCE_SHA: 'A'.repeat(40), GITHUB_SHA: 'A'.repeat(40), GITHUB_WORKFLOW_SHA: 'A'.repeat(40) },
};
// A refusal must come from the guard's own explicit check, not from a shell error or a missing tool.
function assertRefused(result) {
  assert.equal(result.status, 1, result.stderr);
  assert.match(result.stderr, /::error::MF dispatch refused: /);
  assert.doesNotMatch(result.stdout, /Dispatch accepted/);
}
for (const [label, overrides] of Object.entries(refusals)) {
  test(`negative: ${label} is refused`, () => assertRefused(runGuard(overrides)));
}
test('negative: main moved after dispatch is refused', () => assertRefused(runGuard({}, 'd'.repeat(40))));
test('negative: unreadable remote main is refused', () => assertRefused(runGuard({}, MAIN, 2)));

const PATHS = [
  '.github/workflows/mf-bundle-*.yaml', 'rust-plugins/module-federation/**', 'scripts/prepare-mf-single-package*',
  'scripts/verify-mf-single-consumer.mjs', 'scripts/mf-single-browser-probe.mjs', 'scripts/release-archive.mjs',
  'scripts/v2-npm-cli.mjs', 'scripts/v2-normal-pack-contract.mjs', 'packages/core/package.json',
  'rust-toolchain.toml', 'Cargo.lock', 'Cargo.toml', 'patches/**', '.cargo/**', 'LICENSE', 'crates/**', 'rust-ecosystem/**'];
const SIGN = 'sign-mf-candidate';
const SIGNER_PERMISSIONS = { contents: 'read', actions: 'read', 'id-token': 'write', attestations: 'write' };

test('dispatch is fixed-scope and guard-gated; the PR flow is unchanged; main push uses the same paths', () => {
  const dispatch = workflow.on.workflow_dispatch;
  assert.deepEqual(Object.keys(dispatch.inputs).sort(), ['package', 'source_sha']);
  assert.deepEqual(dispatch.inputs.package.options, [SCOPE]);
  assert.equal(dispatch.inputs.package.type, 'choice');
  assert.deepEqual(Object.keys(workflow.on).sort(), ['pull_request', 'push', 'workflow_dispatch']);
  assert.deepEqual(workflow.on.pull_request, { branches: ['main'], paths: PATHS });
  assert.deepEqual(workflow.on.push, { branches: ['main'], paths: PATHS });
  assert.equal(guardStep.if, "github.event_name == 'workflow_dispatch'");
  assert.doesNotMatch(guardStep.run, /\$\{\{/, 'inputs reach the script only through env');
  for (const abi of ['macos', 'linux', 'windows']) {
    assert.equal(workflow.jobs[abi].needs, 'guard');
    assert.equal(workflow.jobs[abi].uses, './.github/workflows/mf-bundle-native-input.yaml');
  }
  assert.deepEqual(workflow.jobs.bundle.needs, ['macos', 'linux', 'windows']);
  assert.equal(workflow.jobs['clean-consumers'].needs, 'bundle');
  const runs = Object.values(workflow.jobs).flatMap(job => (job.steps ?? []).map(step => step.run).filter(Boolean));
  assert.ok(runs.includes('node scripts/prepare-mf-single-package.mjs bundle mf-inputs mf-bundle'));
  assert.ok(runs.includes('node scripts/verify-mf-single-consumer.mjs mf-bundle mf-clean-consumer.json'));
});

test('the candidate upload is the exact named, id/digest/attempt-bound step the signer role expects', () => {
  const bundle = workflow.jobs.bundle;
  const uploads = bundle.steps.filter(step => step.uses?.startsWith('actions/upload-artifact@'));
  assert.equal(uploads.length, 1);
  const [upload] = uploads;
  assert.equal(upload.name, 'Upload MF one-package candidate');
  assert.equal(upload.id, 'upload');
  assert.equal(upload.if, undefined);
  assert.deepEqual(upload.with, { name: 'mf-one-package-candidate-${{ github.sha }}-${{ github.run_attempt }}',
    path: 'mf-bundle/', 'if-no-files-found': 'error', 'retention-days': 14 });
  const origin = bundle.steps.at(-1);
  assert.equal(bundle.steps.indexOf(upload), bundle.steps.length - 2);
  assert.deepEqual([origin.id, origin.run, origin.if], ['upload-origin', 'echo "attempt=$GITHUB_RUN_ATTEMPT" >> "$GITHUB_OUTPUT"', undefined]);
  assert.deepEqual(bundle.outputs, {
    artifact_id: '${{ steps.upload.outputs.artifact-id }}',
    artifact_digest: '${{ steps.upload.outputs.artifact-digest }}',
    artifact_attempt: '${{ steps.upload-origin.outputs.attempt }}' });
  assert.equal(bundle.name, undefined, 'the signer role resolves the producer by the job name "bundle"');
  assert.equal(bundle.permissions, undefined);
});

test('PR and manual paths stay read-only: one signing job is the only write scope, OIDC or environment-free', () => {
  assert.deepEqual(workflow.permissions, { contents: 'read' });
  assert.deepEqual(workflow.jobs.guard.permissions, {});
  for (const [name, job] of Object.entries(workflow.jobs)) {
    assert.equal(job.environment, undefined, name);
    assert.equal(job.secrets, undefined, name);
    if (name === SIGN) continue;
    if (job.permissions && typeof job.permissions === 'object')
      for (const [scope, level] of Object.entries(job.permissions)) assert.notEqual(level, 'write', `${name}: ${scope}`);
    assert.ok(job.permissions === undefined || typeof job.permissions === 'object', name);
  }
  assert.deepEqual(workflow.jobs[SIGN].permissions, SIGNER_PERMISSIONS);
  assert.equal(raw.match(/id-token/g).length, 1, 'OIDC is requested only by the signing job');
  assert.equal(raw.match(/: write/g).length, 2, 'only id-token and attestations are written, only in the signing job');
  assert.doesNotMatch(raw, /secrets\.|secrets: inherit|NODE_AUTH_TOKEN|_authToken|registry-url|npm publish|pnpm publish|write-all/);
});

test('the signing job calls only the existing reviewed proof caller with the fixed MF binding', () => {
  const sign = workflow.jobs[SIGN];
  assert.deepEqual(Object.keys(sign).sort(), ['if', 'needs', 'permissions', 'uses', 'with']);
  assert.deepEqual(sign.needs, ['bundle', 'clean-consumers']);
  assert.equal(sign.uses, './.github/workflows/release-proof-call.yaml');
  assert.deepEqual(Object.keys(sign.with).sort(), ['scope', 'upload_bindings']);
  assert.equal(sign.with.scope, 'mf');
  assert.deepEqual(JSON.parse(sign.with.upload_bindings), { bundle: {
    artifact_id: '${{ needs.bundle.outputs.artifact_id }}',
    artifact_digest: '${{ needs.bundle.outputs.artifact_digest }}',
    run_attempt: '${{ needs.bundle.outputs.artifact_attempt }}' } });
  assert.equal(Object.values(workflow.jobs).filter(job => job.uses?.includes('release-')).length, 1);
});

// Local model of the sign job's `if`; GitHub's own evaluation is separate.
function signRuns({ event = 'push', ref = 'refs/heads/main', repository = 'farm-fe/farm',
  bundle = 'success', consumers = 'success', artifact = '123' } = {}) {
  const expression = workflow.jobs[SIGN].if
    .replace(/needs\.bundle\.result/g, JSON.stringify(bundle))
    .replace(/needs\.clean-consumers\.result/g, JSON.stringify(consumers))
    .replace(/needs\.bundle\.outputs\.artifact_id/g, JSON.stringify(artifact))
    .replace(/github\.repository/g, JSON.stringify(repository))
    .replace(/github\.event_name/g, JSON.stringify(event))
    .replace(/github\.ref/g, JSON.stringify(ref));
  assert.match(expression, /^[\s\w'"!&=./-]+$/, 'only literal comparisons remain');
  return Function(`return (${expression})`)();
}

test('seal only on an exact farm-fe/farm main push after the bundle and every clean consumer passed', () => {
  assert.equal(signRuns(), true);
  const refused = {
    'pull request': { event: 'pull_request', ref: 'refs/pull/1/merge' },
    'pull request targeting main ref': { event: 'pull_request' },
    'manual dispatch at main': { event: 'workflow_dispatch' },
    'push to another branch': { ref: 'refs/heads/topic' },
    'push of a tag': { ref: 'refs/tags/v2.0.0' },
    'fork repository': { repository: 'someone/farm' },
    'bundle failed': { bundle: 'failure' },
    'bundle skipped': { bundle: 'skipped' },
    'a clean consumer failed': { consumers: 'failure' },
    'clean consumers cancelled': { consumers: 'cancelled' },
    'no uploaded artifact': { artifact: '' },
  };
  for (const [label, change] of Object.entries(refused)) assert.equal(signRuns(change), false, label);
});

test('the reviewed MF signer templates are this exact workflow and proof caller', () => {
  const root = new URL('./release-provenance-templates/mf/', import.meta.url);
  const index = JSON.parse(fs.readFileSync(new URL('index.json', root), 'utf8'));
  assert.deepEqual(index, ['.github/workflows/mf-bundle-candidate.yaml', '.github/workflows/release-proof-call.yaml']);
  for (const name of index) {
    const template = fs.readFileSync(new URL(name, root), 'utf8');
    assert.ok(!template.includes('__REVIEWED_SIGNER_REVISION__'), name);
    assert.equal(fs.readFileSync(new URL(`../${name}`, import.meta.url), 'utf8'), template, name);
  }
});
