import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import {fileURLToPath} from 'node:url';
import {captureUploads, expectedRoutes} from './pr-native-upload-bindings.mjs';

const root = fileURLToPath(new URL('../', import.meta.url));
const sourceSHA = '4cb2ee135904c412862c101b97347ae206756762';
const routes = expectedRoutes(root, sourceSHA);
const platform = 'darwin-arm64', run = '47940065452', attempt = '2';
const digest = 'sha256:' + 'f'.repeat(64);
const known = Object.fromEntries(routes.filter(row=>row.platform===platform)
  .map((row,i)=>[row.artifact.slice(sourceSHA.length + platform.length + 2) || 'core', [String(16154653898+i),digest]]));
const binding = (outputs=known, changed={}) => captureUploads(routes, {sourceSHA, platform, run, attempt, outputs, ...changed});

test('actual 9 ABI route inventory has one distinct upload per required native payload', () => {
  assert.equal(new Set(routes.map(row=>row.platform)).size, 9);
  assert.equal(routes.length, 246);
  assert.equal(new Set(routes.map(row=>row.artifact)).size, routes.length);
  assert.equal(binding().rows.length, Object.keys(known).length);
});

test('producer binding requires complete ID and digest with exact run and ABI', () => {
  const row = binding().rows[0];
  assert.match(row.artifact, /^4cb2ee[0-9a-f]+-darwin-arm64/);
  assert.equal(row.artifactDigest, 'f'.repeat(64));
  for (const patch of [{...known, core:['',digest]}, {...known, core:['25','']}, {...known, core:['0',digest]},
    {...known, core:known['create-farm']}, {...known,'plugin-unexpected':['42',digest]}]) assert.throws(()=>binding(patch));
  for (const scope of [{platform:'foreign'}, {attempt:'0'}, {run:'9007199254740992'}]) assert.throws(()=>binding(known,scope));
  assert.doesNotThrow(()=>binding({...known,'plugin-unexpected':['','']}));
});

test('all required ABI route suffixes have stable upload step IDs and output references', () => {
  for (const [file, abis] of [['rust-build-user.yaml', ['linux-x64-gnu','darwin-arm64','win32-x64-msvc']],
    ['rust-build-release.yaml', ['linux-x64-musl','darwin-x64','win32-ia32-msvc','win32-arm64-msvc','linux-arm64-musl','linux-arm64-gnu']]]) {
    const workflow = fs.readFileSync(new URL('../.github/workflows/'+file, import.meta.url),'utf8');
    const env = workflow.match(/FARM_NATIVE_ACTUAL_UPLOADS: >-\n\s+([^\n]+)/)[1];
    const byId = JSON.parse(env);
    for (const row of routes.filter(row=>abis.includes(row.platform))) {
      const suffix = row.artifact.slice(sourceSHA.length+row.platform.length+2) || 'core';
      const id = 'candidate-native-'+suffix;
      assert.ok(workflow.includes('        id: '+id+'\n'), id);
      assert.deepEqual(byId[suffix], ['${{ steps.'+id+'.outputs.artifact-id }}','${{ steps.'+id+'.outputs.artifact-digest }}']);
    }
  }
});
