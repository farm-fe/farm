import assert from 'node:assert/strict';
import fs from 'node:fs';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import test from 'node:test';
import { projectReviewedDocsBaseline, verifyBaselineCandidate } from './verify-docs-baseline-adoption.mjs';

const read = file => fs.readFileSync(file);
const releases = 'docs/releases';
const review = JSON.parse(read(`${releases}/v2-docs-retained-review.json`));
const historical = (file, sha256) => {
  const current = fs.existsSync(file) ? read(file) : null;
  return current && createHash('sha256').update(current).digest('hex') === sha256 ? current
    : execFileSync('git', ['show', `9859d3313c396d7c1969d6e6ac47d3d31f654de6:${file}`]);
};
const root = {
  frozenPlanBytes: historical(`${releases}/v2-candidate.json`, review.historicalPlanSha256),
  deltaBytes: historical(`${releases}/v2-source-delta.json`, review.sourceDeltaSha256),
  review,
  readFixedSource: async (_, __, file) => read(file),
  verifyPublic: async () => review.observedPublicInstall, // fixture, never a production verifier
};

test('admission checks the exact projection and atomic removal of the pending marker', async () => {
  const projection = await projectReviewedDocsBaseline(root);
  verifyBaselineCandidate({proposal: structuredClone(projection), projection, hasPendingDelta: false});
  assert.throws(() => verifyBaselineCandidate({proposal: projection, projection, hasPendingDelta: true}), /pending Docs delta/);
  const altered = structuredClone(projection);
  altered.npm.primary.find(row => row.name === '@farmfe/core').version = '2.9.9';
  assert.throws(() => verifyBaselineCandidate({proposal: altered, projection, hasPendingDelta: false}), /outside the exact/);
  const staleAuthorization = {...projection, publication: {approved: true}};
  assert.throws(() => verifyBaselineCandidate({proposal: staleAuthorization, projection, hasPendingDelta: false}), /outside the exact/);
});

test('the projection rejects a proof that differs from the independent review', async () => {
  await assert.rejects(projectReviewedDocsBaseline({...root, verifyPublic: async () => ({
    ...review.observedPublicInstall, packages: review.observedPublicInstall.packages.slice(1),
  })}), /Authenticated and reviewed proof differ/);
});
