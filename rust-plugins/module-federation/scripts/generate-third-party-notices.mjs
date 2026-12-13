// cspell:words LICEN getsentry dudykr ddbase Nugine nugine
// Generate THIRD_PARTY_NOTICES.md for the MF native binaries from the locked Cargo graph.
// Scope: crates linked into the cdylib = normal (non-dev, non-build) dependency closure,
// excluding proc-macro crates (compile-time only), for the three shipped targets.
// Requires the locked crates in the local Cargo registry (`cargo fetch --locked`).
// Usage (from the repository root):
//   node rust-plugins/module-federation/scripts/generate-third-party-notices.mjs . \
//     rust-plugins/module-federation/BUNDLED-THIRD-PARTY-NOTICES.md <report.json>
import { embeddedLicenseFiles } from './embedded-licenses.mjs';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const [checkoutArg, outFile, reportFile, upstreamArg] = process.argv.slice(2);
if (!checkoutArg || !outFile || !reportFile) throw new Error('usage: checkout output report [upstream-dir]');
const checkout = path.resolve(checkoutArg);
// Upstream repository license files for crates whose crates.io package ships none.
const upstreamDir = upstreamArg ?? fileURLToPath(new URL('../upstream-licenses/', import.meta.url));
const targets = { 'darwin-arm64': 'aarch64-apple-darwin', 'linux-x64-gnu': 'x86_64-unknown-linux-gnu',
  'win32-x64-msvc': 'x86_64-pc-windows-msvc' };
const licenseRe = /^(LICEN[CS]E|COPYING|NOTICE|UNLICENSE|COPYRIGHT|AUTHORS)([-_.].*)?$/i;

// Upstream repository license files for crates whose published package ships none.
// Each was fetched from the crate's declared repository (URL recorded in the output).
const supplements = [
  { match: r => r.name === 'swc_sourcemap', file: 'swc-sourcemap-LICENSE',
    url: 'https://github.com/swc-project/swc-sourcemap/blob/main/LICENSE (fork of getsentry/rust-sourcemap)' },
  { match: r => /swc-project\/swc(\.git)?$/.test(r.repository ?? ''), file: 'swc-LICENSE',
    url: 'https://github.com/swc-project/swc/blob/main/LICENSE' },
  { match: r => /dudykr\/ddbase/.test(r.repository ?? ''), file: 'ddbase-LICENSE',
    url: 'https://github.com/dudykr/ddbase/blob/main/LICENSE' },
  { match: r => /Nugine\/simd/.test(r.repository ?? ''), file: 'nugine-simd-LICENSE',
    url: 'https://github.com/Nugine/simd/blob/main/LICENSE' },
  { match: r => /browserslist\/browserslist-rs/.test(r.repository ?? ''), file: 'browserslist-rs-LICENSE',
    url: 'https://github.com/browserslist/browserslist-rs/blob/main/LICENSE' },
  { match: r => r.name === 'Inflector', file: 'inflector-LICENSE.md',
    url: 'https://github.com/whatisinternet/inflector/blob/master/LICENSE.md' },
];

const crates = new Map();
for (const [abi, triple] of Object.entries(targets)) {
  const meta = JSON.parse(execFileSync('cargo', ['metadata', '--format-version', '1', '--locked', '--offline',
    '--filter-platform', triple, '--manifest-path', path.join(checkout, 'Cargo.toml')],
    { encoding: 'utf8', maxBuffer: 256 * 1024 ** 2 }));
  const pkgs = new Map(meta.packages.map(p => [p.id, p]));
  const nodes = new Map(meta.resolve.nodes.map(n => [n.id, n]));
  const root = meta.packages.find(p => p.name === 'farmfe_plugin_module_federation' && p.source === null);
  if (!root) throw new Error('root crate missing');
  const stack = [root.id], seen = new Set();
  while (stack.length) {
    const id = stack.pop();
    if (seen.has(id)) continue;
    seen.add(id);
    const p = pkgs.get(id);
    if (p.targets.some(t => t.kind.includes('proc-macro'))) continue; // compiler-only, not linked
    const key = `${p.name}@${p.version}`;
    let row = crates.get(key);
    if (!row) {
      const home = path.dirname(p.manifest_path);
      const names = fs.readdirSync(home).filter(f => licenseRe.test(f) && fs.statSync(path.join(home, f)).isFile());
      if (p.license_file && !names.includes(p.license_file)) names.push(p.license_file);
      const texts = names.sort().map(f => ({ label: f, origin: 'crate package',
        text: fs.readFileSync(path.join(home, f), 'utf8').replace(/\r\n/g, '\n').trimEnd() }));
      row = { name: p.name, version: p.version, source: p.source, license: p.license,
        repository: p.repository, home, texts, targets: [] };
      crates.set(key, row);
    }
    row.targets.push(abi);
    for (const dep of nodes.get(id).deps) {
      if (dep.dep_kinds.some(k => k.kind === null)) stack.push(dep.pkg);
    }
  }
}

const rows = [...crates.values()].sort((a, b) => a.name.localeCompare(b.name) || a.version.localeCompare(b.version));
// Path crates under patches/ are Farm-modified forks of upstream crates: third-party, keep their texts.
const isPatched = r => r.source === null && r.texts.length > 0 &&
  path.relative(checkout, r.home ?? '').split(path.sep)[0] === 'patches';
for (const r of rows) r.patched = isPatched(r);
const firstParty = rows.filter(r => r.source === null && !r.patched);
const third = rows.filter(r => r.source !== null || r.patched);
const supplemented = [];
for (const r of third) {
  if (r.texts.length) continue;
  const s = upstreamDir && supplements.find(x => x.match(r));
  if (!s) continue;
  r.texts.push({ label: 'LICENSE (upstream repository)', origin: s.url,
    text: fs.readFileSync(path.join(upstreamDir, s.file), 'utf8').replace(/\r\n/g, '\n').trimEnd() });
  supplemented.push(`${r.name}@${r.version} <- ${s.url}`);
}
const missing = third.filter(r => r.texts.length === 0).map(r => `${r.name}@${r.version} (${r.license}) ${r.repository ?? '-'}`);
const mpl = third.filter(r => /MPL/.test(r.license ?? ''));

// Deduplicate identical texts; list every crate that ships each text.
const groups = new Map();
for (const r of third) for (const t of r.texts) {
  const h = crypto.createHash('sha256').update(t.text).digest('hex');
  if (!groups.has(h)) groups.set(h, { text: t.text, users: [] });
  groups.get(h).users.push(`${r.name} ${r.version} (${t.label}${t.origin === 'crate package' ? '' : `, from ${t.origin}`})`);
}

let md = `# Third-party notices\n\n`;
md += `\`@farmfe/plugin-module-federation\` ships native binaries for ${Object.keys(targets).join(', ')}. `;
md += `They are built from the Farm crates listed below (MIT, see \`LICENSE\`) and statically link the third-party Rust crates listed below.\n\n`;
md += `Scope: the locked (\`Cargo.lock\`), target-filtered normal dependency closure of \`farmfe_plugin_module_federation\`. `;
md += `Build-script-only, development-only and procedural-macro crates run only at compile time, are not linked into the binaries and are not listed. `;
md += `The Rust standard library linked into the binaries is distributed by the Rust project under MIT OR Apache-2.0; the Apache-2.0 and MIT license terms appear among the texts below.\n\n`;
md += `The JavaScript Module Federation runtime (\`@module-federation/runtime\`) is a separate npm dependency and is not bundled in this package.\n\n`;
md += `License texts are reproduced verbatim from each crate's published source package. For crates whose published package contains no license file, `;
md += `the license file from the crate's declared upstream repository is reproduced and its source URL is noted. Identical texts are printed once, followed by the crates they apply to.\n\n`;
if (mpl.length) {
  md += `## MPL-2.0 source availability\n\n`;
  for (const r of mpl) md += `- ${r.name} ${r.version} is licensed under ${r.license} and used unmodified. Its Source Code Form is available at https://crates.io/crates/${r.name}/${r.version}${r.repository ? ` and ${r.repository}` : ''}.\n`;
  md += `\n`;
}
md += `## Farm crates (MIT; see LICENSE)\n\n`;
for (const r of firstParty) md += `- ${r.name} ${r.version}\n`;
const embedded = firstParty.flatMap(r => embeddedLicenseFiles(r.home)
  .map(f => ({ crate: r, file: f, text: fs.readFileSync(path.join(r.home, f), 'utf8').replace(/\r\n/g, '\n').trimEnd(),
    readme: fs.existsSync(path.join(r.home, 'README.md')) ? fs.readFileSync(path.join(r.home, 'README.md'), 'utf8') : '' })));
if (embedded.length) {
  md += `\n## Upstream code embedded in Farm crates\n`;
  for (const e of embedded) {
    const origin = (e.readme.match(/^Original source: (\S+)/m) ?? [])[1];
    md += `\n### ${e.crate.name} ${e.crate.version}\n\nContains code derived from an upstream project`;
    md += origin ? ` (${origin})` : '';
    md += `, modified by Farm. The upstream license is reproduced verbatim (\`${path.relative(checkout, path.join(e.crate.home, e.file))}\`):\n\n`;
    md += `\`\`\`text\n${e.text}\n\`\`\`\n`;
  }
}
md += `\n## Third-party crates\n\n| Crate | Version | License | Targets |\n|---|---|---|---|\n`;
for (const r of third) md += `| ${r.name}${r.patched ? ' (modified by Farm, source in farm-fe/farm `patches/`)' : ''} | ${r.version} | ${r.license ?? '(see text)'} | ${r.targets.length === 3 ? 'all' : r.targets.join(', ')} |\n`;
md += `\n## License texts\n`;
let n = 0;
for (const g of groups.values()) {
  n += 1;
  md += `\n### Text ${n}\n\nApplies to: ${g.users.join('; ')}\n\n\`\`\`text\n${g.text.replaceAll('```', '`​``')}\n\`\`\`\n`;
}
fs.writeFileSync(outFile, md);
fs.writeFileSync(reportFile, JSON.stringify({ counts: { firstParty: firstParty.length, thirdParty: third.length,
  distinctTexts: groups.size, bytes: Buffer.byteLength(md) }, missing, supplemented,
  mpl: mpl.map(r => `${r.name}@${r.version}`), licenses: [...new Set(third.map(r => r.license))].sort() }, null, 2) + '\n');
console.log(JSON.stringify({ firstParty: firstParty.length, embeddedUpstream: embedded.map(e => e.crate.name),
  patched: third.filter(r => r.patched).map(r => r.name), thirdParty: third.length, supplemented: supplemented.length,
  missing: missing.length, distinctTexts: groups.size, bytes: Buffer.byteLength(md) }));
