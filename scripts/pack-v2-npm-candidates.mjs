import { releaseCandidatePlanPath } from './v2-release-inventory.mjs';
// cspell:words statfs bavail
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { assertReviewedCandidatePackHooks } from './candidate-pack-hooks.mjs';
import { archiveFiles, inspectNpmArchive, sha256, nativePlatformMatches } from './release-archive.mjs';
import { verifyWorkspaceConversion, verifyLicenseComponents } from './v2-normal-pack-contract.mjs';
import { verifyCandidateSeal } from './verify-v2-candidate-seal.mjs';
import { publicationNpm, validationEvent } from './v2-release-inventory.mjs';
import { resolvePnpmCli, probePnpmCli } from './v2-pnpm-cli.mjs';

// Match the publisher's accepted repository roots. Do not silently correct a
// different repository, an npm metadata alias, or a primary package tree URL.
const repositoryRoot = 'https://github.com/farm-fe/farm';
const repositoryUrls = new Set([repositoryRoot, repositoryRoot + '.git', 'git+' + repositoryRoot, 'git+' + repositoryRoot + '.git']);
function repositoryUrl(manifest) {
  assert.ok(!Object.hasOwn(manifest, 'repositories'), `Ambiguous repository metadata: ${manifest.name}`);
  const repository = manifest.repository;
  if (repository && typeof repository === 'object' && !Array.isArray(repository)) {
    assert.ok(repository.type === undefined || repository.type === 'git', `Unsupported repository type: ${manifest.name}`);
    return repository.url;
  }
  return repository;
}
export function assertProvenanceRepository(manifest) {
  assert.ok(repositoryUrls.has(repositoryUrl(manifest)), `Provenance repository must identify farm-fe/farm at its root: ${manifest.name}`);
}

// Enrich only the disposable native pack staging manifest, before archive bytes
// are frozen. Never modify the source manifest or a sealed/public archive.
export function nativePackManifest(manifest, ownerManifest, pkg, owner) {
  assert.ok(owner, `Missing native source owner: ${pkg.name}`);
  assert.equal(ownerManifest.name, owner.name); assert.equal(pkg.owner, owner.name);
  assert.equal(ownerManifest.version, owner.version); assert.equal(pkg.version, owner.version);
  assert.equal(manifest.name, pkg.name); assert.equal(manifest.version, pkg.version);
  assert.equal(ownerManifest.optionalDependencies?.[pkg.name], pkg.version, 'Native payload differs from source owner dependency');
  assert.match(owner.manifestPath, /^(?:packages|rust-plugins)\/[a-zA-Z0-9_.-]+\/package\.json$/);
  assert.match(pkg.platform, /^[a-z0-9]+(?:-[a-z0-9]+)+$/);
  const ownerDirectory = path.posix.dirname(owner.manifestPath);
  assert.equal(pkg.manifestPath, `${ownerDirectory}/npm/${pkg.platform}/package.json`, 'Native manifest differs from source owner directory');
  assertProvenanceRepository(ownerManifest);
  if (ownerManifest.repository?.directory !== undefined) assert.equal(ownerManifest.repository.directory, ownerDirectory, 'Source repository directory differs');
  const existing = repositoryUrl(manifest);
  if (Object.hasOwn(manifest, 'repository')) {
    // The nine historical create-farm source manifests use this exact tree URL.
    // Permit its deterministic conversion, not arbitrary subpaths or branches.
    const legacyGenerator = owner.name === 'create-farm' && ownerDirectory === 'packages/create-farm'
      && existing === repositoryRoot + '/tree/main/packages/create-farm';
    assert.ok(repositoryUrls.has(existing) || legacyGenerator, `Native repository differs from source owner: ${pkg.name}`);
  }
  const directory = path.posix.dirname(pkg.manifestPath);
  if (manifest.repository?.directory !== undefined) assert.ok([ownerDirectory, directory].includes(manifest.repository.directory), 'Native repository directory differs');
  return { ...manifest, repository: { type: 'git', url: repositoryRoot, directory } };
}

export function assertSourceLicense(directory, manifest) {
  verifyLicenseComponents(directory, manifest, fileURLToPath(new URL('../', import.meta.url)));
  const text = fs.readFileSync(path.join(directory, 'LICENSE'), 'utf8');
  assert.ok(text.trim(), `Missing license text: ${manifest.name}`);
  assert.ok(typeof manifest.license === 'string', `Missing license declaration: ${manifest.name}`);
  if (manifest.license === 'MIT') assert.match(text, /MIT License|Permission is hereby granted, free of charge/);
  if (manifest.license === 'ISC') assert.ok(!text.includes('MIT License') && /permission to use, copy, modify, and\/or distribute/i.test(text), `ISC declaration differs from legal text: ${manifest.name}`);
}
export function assertCandidateCheckout({ testedCommit, workflowSHA, sourceCommit, eventName, parents }) {
  for (const value of [testedCommit, workflowSHA, sourceCommit]) assert.match(value, /^[a-f0-9]{40}$/);
  assert.equal(testedCommit, workflowSHA, 'Candidate checkout differs from actual workflow source');
  assert.ok(testedCommit === sourceCommit || (eventName === 'pull_request' && parents.length === 2 && parents.includes(sourceCommit)),
    'Candidate checkout is not the PR head or its tested merge');
}
function archiveDigest(value) {
  assert.match(value ?? '', /^(?:sha256:)?[a-f0-9]{64}$/, 'Missing verified native archive digest');
  return value.replace(/^sha256:/, '');
}

// This branch requires the native archive itself, NOT the JSON shadow artifact.
// The workflow caller is responsible for deriving nativeUpload from the verified
// producer and hashing the ZIP bytes before extraction.
function boundNativeArtifact(row, artifactIndex, sourceSHA, runId, runAttempt) {
  const binding = row.nativeUpload;
  assert.ok(Number.isSafeInteger(runId) && runId > 0 && Number.isSafeInteger(runAttempt) && runAttempt > 0, 'Expected run and attempt for bound native input');
  assert.ok(binding && binding.runId === runId && binding.runAttempt === runAttempt && binding.sourceSHA === sourceSHA,
    `Foreign or missing native upload binding: ${row.name}`);
  assert.ok(Number.isSafeInteger(binding.artifactId) && binding.artifactId > 0);
  const records = artifactIndex.filter(item => item.id === binding.artifactId);
  assert.equal(records.length, 1, `Missing or ambiguous bound native upload: ${row.name}`);
  const artifact = records[0];
  assert.ok(!artifact.expired && artifact.name === row.artifact && artifact.workflow_run?.id === runId,
    `Wrong native upload identity: ${row.name}`);
  assert.equal(archiveDigest(artifact.digest), archiveDigest(binding.artifactDigest), `Native upload digest differs: ${row.name}`);
  assert.equal(archiveDigest(binding.downloadArchiveSha256), archiveDigest(binding.artifactDigest), `Downloaded native ZIP digest differs: ${row.name}`);
  return artifact;
}

export function assertNativeAssembly(plan, assembly, artifactIndex, sourceSHA, { runId, runAttempt, requireBound = false } = {}) {
  const required = publicationNpm(plan).payloads;
  assert.equal(assembly.sourceCommit, sourceSHA); assert.equal(assembly.count, required.length);
  assert.equal(new Set(assembly.records.map(row => row.name)).size, assembly.count);
  const selectedArtifacts = new Map();
  for (const pkg of required) {
    const row = assembly.records.find(item => item.name === pkg.name);
    assert.ok(row && row.version === pkg.version && row.platform === pkg.platform, `Missing exact native cohort: ${pkg.name}`);
    if (requireBound || row.nativeUpload) {
      selectedArtifacts.set(pkg.name, boundNativeArtifact(row, artifactIndex, sourceSHA, runId, runAttempt));
    } else {
      const artifacts = artifactIndex.filter(item => item.name === row.artifact && !item.expired);
      assert.equal(artifacts.length, 1, `Ambiguous native artifact: ${pkg.name}`);
      assert.ok(Number.isSafeInteger(artifacts[0].id) && artifacts[0].id > 0);
      selectedArtifacts.set(pkg.name, artifacts[0]);
    }
  }
  return selectedArtifacts;
}
export function packNpmCandidates({ root, plan, assembly, artifactIndex, sourceCommit, testedCommit, testedTree, runId, runAttempt, requireBound = false, output, pnpm }) {
  const selected = publicationNpm(plan);
  assert.match(sourceCommit, /^[a-f0-9]{40}$/); assert.match(testedCommit, /^[a-f0-9]{40}$/); assert.match(testedTree, /^[a-f0-9]{40}$/);
  assert.ok(Number.isSafeInteger(runId) && runId > 0);
  pnpm = resolvePnpmCli({ repositoryRoot: root, entry: pnpm });
  const selectedArtifacts = assertNativeAssembly(plan, assembly, artifactIndex, testedCommit, { runId, runAttempt, requireBound });
  fs.mkdirSync(output); // Preserve partial runs; never overwrite evidence.
  const receipt = { schemaVersion: 1, sourceCommit, testedCommit, testedTree, planSha256: sha256(Buffer.from(JSON.stringify(plan))), published: false, status: 'incomplete', records: [], errors: [] };
  const save = () => fs.writeFileSync(path.join(output, 'receipt.json'), JSON.stringify(receipt, null, 2));
  const guard = () => { const disk = fs.statfsSync(output); assert.ok(disk.bavail * disk.bsize >= 8 * 1024 ** 3, 'Candidate pack disk resource guard'); };
  function legalCopy(directory, destination) {
    for (const name of ['LICENSE', 'THIRD_PARTY_NOTICES.md', 'licenses', 'license-components.json']) {
      const source = path.join(directory, name);
      if (fs.existsSync(source)) fs.cpSync(source, path.join(destination, name), { recursive: true, filter: file => { assert.ok(!fs.lstatSync(file).isSymbolicLink(), 'Legal source symlink'); return true; } });
    }
  }
  function pack(directory, pkg, extra = {}) {
    guard();
    const stage = path.join(output, `pack-${receipt.records.length}`); fs.mkdirSync(stage);
    const log = path.join(stage, 'pack.log'); const fd = fs.openSync(log, 'wx');
    try { execFileSync(process.execPath, [pnpm, 'pack', '--pack-destination', stage], { cwd: directory, stdio: ['ignore', fd, fd], timeout: 120000, windowsHide: true }); }
    finally { fs.closeSync(fd); }
    const files = fs.readdirSync(stage).filter(file => file.endsWith('.tgz')); assert.equal(files.length, 1);
    const source = path.join(stage, files[0]), bytes = fs.readFileSync(source);
    const manifest = JSON.parse(archiveFiles(bytes).get('package/package.json'));
    assert.equal(manifest.name, pkg.name); assert.equal(manifest.version, pkg.version);
    assertProvenanceRepository(manifest);
    const inspection = inspectNpmArchive(bytes, pkg);
    assert.deepEqual(inspection.issues, [], `Packed candidate contract failed: ${pkg.name}`);
    verifyWorkspaceConversion(JSON.parse(fs.readFileSync(path.join(directory, 'package.json'))), manifest,
      new Map([...plan.npm.primary, ...plan.npm.payloads].map(item => [item.name, item.version])));
    const file = `${pkg.name.replaceAll('@', '').replaceAll('/', '-')}-${pkg.version}.tgz`;
    fs.copyFileSync(source, path.join(output, file), fs.constants.COPYFILE_EXCL);
    receipt.records.push({ name: pkg.name, version: pkg.version, file, sha256: sha256(bytes), ...extra }); save();
  }
  try {
    const nativeManifests = new Map();
    // Fail all source/legal/native prerequisites before starting normal packing.
    for (const pkg of selected.primary) {
      const directory = path.dirname(path.join(root, pkg.manifestPath));
      const manifest = JSON.parse(fs.readFileSync(path.join(directory, 'package.json')));
      assertProvenanceRepository(manifest);
      assertSourceLicense(directory, manifest); assertReviewedCandidatePackHooks(directory, manifest);
    }
    for (const pkg of selected.payloads) {
      const owner = plan.npm.primary.find(item => item.name === pkg.owner);
      assert.ok(owner, `Missing native source owner: ${pkg.name}`);
      const ownerManifest = JSON.parse(fs.readFileSync(path.join(root, owner.manifestPath)));
      const manifest = JSON.parse(fs.readFileSync(path.join(root, pkg.manifestPath)));
      nativeManifests.set(pkg.name, nativePackManifest(manifest, ownerManifest, pkg, owner));
      const row = assembly.records.find(item => item.name === pkg.name);
      const bytes = fs.readFileSync(path.join(root, row.file));
      assert.equal(sha256(bytes), row.sha256); assert.ok(nativePlatformMatches(bytes, pkg.platform), `Wrong platform: ${pkg.name}`);
    }
    for (const pkg of selected.primary) pack(path.dirname(path.join(root, pkg.manifestPath)), pkg);
    for (const pkg of selected.payloads) {
      const row = assembly.records.find(item => item.name === pkg.name);
      const owner = plan.npm.primary.find(item => item.name === pkg.owner);
      const directory = path.dirname(path.join(root, owner.manifestPath));
      const manifest = nativeManifests.get(pkg.name);
      assert.equal(path.basename(manifest.main), manifest.main);
      if (pkg.platform.endsWith('-gnu')) manifest.libc = ['glibc'];
      if (pkg.platform.endsWith('-musl')) manifest.libc = ['musl'];
      const stage = path.join(output, `platform-${receipt.records.length}`); fs.mkdirSync(stage);
      legalCopy(directory, stage);
      manifest.files = [...new Set([...(manifest.files ?? []), manifest.main, 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'licenses', 'license-components.json'])];
      fs.copyFileSync(path.join(root, row.file), path.join(stage, manifest.main));
      fs.writeFileSync(path.join(stage, 'package.json'), JSON.stringify(manifest, null, 2));
      const artifact = selectedArtifacts.get(pkg.name);
      pack(stage, pkg, { nativeSha256: row.sha256, ...(pkg.owner === 'create-farm' ? { nativeInterface: 'node-api-4' } : { abi: plan.abi ?? '0.5.4' }), producer: { kind: 'github-actions', sourceCommit: testedCommit, runId, artifactId: artifact.id, ...(row.nativeUpload ? { runAttempt: row.nativeUpload.runAttempt, artifactDigest: row.nativeUpload.artifactDigest } : {}) } });
    }
    const verified = verifyCandidateSeal(plan, receipt, output, root);
    fs.writeFileSync(path.join(output, 'verification.json'), JSON.stringify(verified, null, 2));
    assert.equal(verified.candidateArchivesVerified, true, 'Candidate archive/legal/native verification failed');
    receipt.status = 'sealed';
  } catch (error) { receipt.errors.push(error.message); save(); throw error; }
  save(); return receipt;
}
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const [assemblyFile, artifactFile, destination] = process.argv.slice(2);
  if (assemblyFile === '--check-package-manager' && process.argv.length === 3) console.log(JSON.stringify(probePnpmCli()));
  else {
  assert.ok(assemblyFile && artifactFile && destination, 'Expected assembly/index/output');
  const pnpm = resolvePnpmCli();
  const root = fileURLToPath(new URL('../', import.meta.url));
  const plan = JSON.parse(fs.readFileSync(releaseCandidatePlanPath(root)));
  const event = validationEvent();
  const git = (...args) => execFileSync('git', args, { cwd: root, encoding: 'utf8' }).trim();
  const testedCommit = git('rev-parse', 'HEAD');
  const testedTree = git('rev-parse', 'HEAD^{tree}');
  const parents = git('rev-list', '--parents', '-n', '1', testedCommit).split(' ').slice(1);
  assertCandidateCheckout({ testedCommit, workflowSHA: process.env.GITHUB_SHA, sourceCommit: event.pull_request.head.sha, eventName: process.env.GITHUB_EVENT_NAME, parents });
  const pages = JSON.parse(fs.readFileSync(artifactFile));
  const artifactIndex = Array.isArray(pages) ? pages.flatMap(page => page.artifacts) : pages.artifacts;
  packNpmCandidates({ root, plan, assembly: JSON.parse(fs.readFileSync(assemblyFile)), artifactIndex, sourceCommit: event.pull_request.head.sha, testedCommit, testedTree, runId: Number(process.env.GITHUB_RUN_ID), runAttempt: Number(process.env.GITHUB_RUN_ATTEMPT), requireBound: process.env.FARM_REQUIRE_BOUND_NATIVE === '1', output: path.resolve(destination), pnpm });
  }
}
