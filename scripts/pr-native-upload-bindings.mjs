import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { nativeArtifactInventory } from './native-artifact-inventory.mjs';
import { nativeArtifactRoute } from './assemble-v2-native-artifacts.mjs';

const root = fileURLToPath(new URL('../', import.meta.url));
const digest = /^(?:sha256:)?[a-f0-9]{64}$/;
const positive = /^[1-9][0-9]*$/;

export function expectedRoutes(checkout, sourceSHA) {
  const plan = nativeArtifactInventory(checkout);
  const rows = plan.npm.payloads.map(pkg => {
    const route = nativeArtifactRoute(checkout, '/native-pool', sourceSHA, pkg, plan);
    return { artifact: route.artifact, platform: route.platform, member: path.basename(route.source) };
  });
  assert.equal(new Set(rows.map(row => row.artifact)).size, rows.length);
  return rows;
}

export function captureUploads(routes, { sourceSHA, platform, run, attempt, outputs }) {
  assert.match(sourceSHA, /^[a-f0-9]{40}$/);
  const runId = Number(run), runAttempt = Number(attempt);
  for (const raw of [run, attempt]) assert.match(raw, positive);
  for (const n of [runId, runAttempt]) assert.ok(Number.isSafeInteger(n));
  assert.ok(outputs && !Array.isArray(outputs) && typeof outputs === 'object');
  const expected = new Map(routes.filter(row => row.platform === platform)
    .map(row => [row.artifact, row]));
  assert.ok(expected.size > 0, 'Producer ABI has no declared routes');
  const rows = [], ids = new Set();
  for (const [suffix, [id, hash]] of Object.entries(outputs)) {
    assert.match(suffix, /^(core|create-farm|plugin-[a-z0-9-]+)$/);
    const artifact = sourceSHA + '-' + platform + (suffix === 'core' ? '' : '-' + suffix);
    if (!expected.has(artifact)) {
      assert.ok(id === '' && hash === '', 'Unexpected native upload for this ABI: ' + artifact);
      continue;
    }
    assert.match(id, positive, 'Missing immutable producer artifact ID: ' + artifact);
    assert.match(hash, digest, 'Missing producer ZIP digest: ' + artifact);
    const artifactId = Number(id);
    assert.ok(Number.isSafeInteger(artifactId) && !ids.has(artifactId), 'Invalid or duplicate producer artifact ID');
    ids.add(artifactId);
    rows.push({ artifact, artifactId, artifactDigest: hash.replace(/^sha256:/, '') });
    expected.delete(artifact);
  }
  assert.equal(expected.size, 0, 'Incomplete native ABI upload inventory');
  return { sourceSHA, platform, runId, runAttempt, rows };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const env = process.env;
  const routes = expectedRoutes(root, env.GITHUB_SHA);
  if (process.argv[2] === 'expected') {
    assert.ok(process.argv[3]);
    fs.writeFileSync(process.argv[3], JSON.stringify(routes), { flag: 'wx' });
  } else {
    assert.equal(process.argv[2], 'capture');
    assert.equal(env.FARM_BUILD_ABI, env.FARM_CANDIDATE_REQUESTED_ABI, 'PR upload bindings require a fixed single-ABI workflow call');
    const output = captureUploads(routes, {
      sourceSHA: env.GITHUB_SHA, platform: env.FARM_BUILD_ABI,
      run: env.GITHUB_RUN_ID, attempt: env.GITHUB_RUN_ATTEMPT,
      outputs: JSON.parse(env.FARM_NATIVE_ACTUAL_UPLOADS)
    });
    fs.appendFileSync(env.GITHUB_OUTPUT, 'bindings=' + JSON.stringify(output) + '\n');
  }
}
