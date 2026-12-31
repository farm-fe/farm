import fs from 'node:fs';

// cspell:ignore LICEN
// The plugin also has an upstream-licenses/ directory for registry supplements.
export function embeddedLicenseFiles(home) {
  return fs.readdirSync(home, { withFileTypes: true })
    .filter(entry => entry.isFile() && /^UPSTREAM-LICEN[CS]E/i.test(entry.name))
    .map(entry => entry.name)
    .sort();
}
