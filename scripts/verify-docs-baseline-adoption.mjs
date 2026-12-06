/** Compare the exact PR baseline against the authenticated, retain-only projection. No writes. */
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { prepareRetainedDocsBaseline } from './docs-pair-adoption.mjs';

const historicalCommit = '9859d3313c396d7c1969d6e6ac47d3d31f654de6';
const releases = 'docs/releases';
const baselinePath = `${releases}/v2-candidate.json`;
const deltaPath = `${releases}/v2-source-delta.json`;
const reviewPath = `${releases}/v2-docs-retained-review.json`;
const digest = bytes => createHash('sha256').update(bytes).digest('hex');

export async function projectReviewedDocsBaseline({frozenPlanBytes, deltaBytes, review, readFixedSource, verifyPublic}) {
  assert.equal(review.kind, 'docs-retained-baseline-review-v1');
  assert.equal(review.schemaVersion, 1);
  assert.equal(review.publicationAuthorized, false);
  assert.equal(review.retentionAttestation, null);
  assert.equal(digest(frozenPlanBytes), review.historicalPlanSha256);
  assert.equal(digest(deltaBytes), review.sourceDeltaSha256);
  const {sourceSHA, sourceTree} = review.frozen;
  const original = JSON.parse(frozenPlanBytes);
  const result = await prepareRetainedDocsBaseline({
    frozenPlanBytes, deltaBytes, inventory: {primary: review.fixedSourceInventory, payloads: original.npm.payloads},
    trustedProducer: {sourceSHA, sourceTree, frozen: review.frozen}, readFixedSource,
    verifyPublic: async binding => {
      const observed = await verifyPublic(binding);
      assert.deepEqual(observed, review.observedPublicInstall, 'Authenticated and reviewed proof differ');
      return observed;
    },
  });
  return result.baseline;
}

export function verifyBaselineCandidate({proposal, projection, hasPendingDelta}) {
  assert.equal(hasPendingDelta, false, 'Adopted baseline must remove the pending Docs delta in the same change');
  assert.deepEqual(proposal, projection, 'Baseline changed outside the exact retained Docs projection');
}

async function verify(root) {
  const git = (...args) => execFileSync('git', args, {cwd: root, maxBuffer: 4 * 1024 * 1024, timeout: 30_000});
  const show = (sha, file) => git('show', `${sha}:${file}`);
  const read = file => fs.readFileSync(path.join(root, file));
  assert.deepEqual(read(reviewPath), show(historicalCommit, reviewPath), 'Adoption may not change the reviewed proof');
  const review = JSON.parse(read(reviewPath));
  assert.match(review.frozen.sourceSHA, /^[a-f0-9]{40}$/);
  assert.match(review.frozen.sourceTree, /^[a-f0-9]{40}$/);
  assert.equal(git('rev-parse', `${review.frozen.sourceSHA}^{tree}`).toString().trim(), review.frozen.sourceTree);
  const projection = await projectReviewedDocsBaseline({
    frozenPlanBytes: show(historicalCommit, baselinePath), deltaBytes: show(historicalCommit, deltaPath), review,
    readFixedSource: async (sha, tree, file) => {
      assert.equal(sha, review.frozen.sourceSHA);
      assert.equal(tree, review.frozen.sourceTree);
      const original = show(sha, file);
      assert.deepEqual(read(file), original, 'Current Docs source manifest differs from the fixed release');
      return original;
    },
    verifyPublic: async () => JSON.parse(execFileSync('python3', ['-B', 'scripts/docs-adoption-public-proof.py'],
      {cwd: root, timeout: 360_000, maxBuffer: 64 * 1024})),
  });
  verifyBaselineCandidate({proposal: JSON.parse(read(baselinePath)), projection, hasPendingDelta: fs.existsSync(path.join(root, deltaPath))});
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  await verify(fileURLToPath(new URL('../', import.meta.url)));
  console.log('Verified exact retained Docs baseline, without release or tag authorization.');
}
