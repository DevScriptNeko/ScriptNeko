// Copy audited, lockfile-pinned browser distributions. --check is read-only.
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const root = path.resolve(__dirname, '..');
const check = process.argv.includes('--check');
const packages = require('../package.json').devDependencies;
// Archive hashes tie the copied bundles to reviewed preferred sources/build files.
// The deeper, offline tar/content audit is `python tools/vendor_sources.py`.
const sourceDirectory = path.join(root, 'tools/vendor/browser-sources');
const sourceManifest = JSON.parse(fs.readFileSync(path.join(sourceDirectory, 'manifest.json'), 'utf8'));
if (sourceManifest.schema_version !== 1) throw new Error('Unsupported browser source manifest');
for (const component of sourceManifest.components) {
  if (packages[component.name] !== component.version) throw new Error(`Stale preferred source: ${component.name}`);
  for (const kind of ['source', 'distribution']) {
    const archive = component[kind];
    if (path.basename(archive.file) !== archive.file) throw new Error('Unsafe browser source archive filename');
    const data = fs.readFileSync(path.join(sourceDirectory, archive.file));
    if (data.length !== archive.bytes || crypto.createHash('sha256').update(data).digest('hex') !== archive.sha256) {
      throw new Error(`Preferred source archive integrity failed: ${archive.file}`);
    }
  }
}
const assets = [
  ['socket.io-client', 'dist/socket.io.min.js', 'static/socket.io.min.js', 'LICENSE'],
  ['socket.io-client', 'dist/socket.io.esm.min.js', 'static/socket.io.esm.min.js', 'LICENSE'],
  ['papaparse', 'papaparse.min.js', 'static/papaparse.min.js', 'LICENSE'],
  ['js-sha256', 'build/sha256.min.js', 'static/sha256.min.js', 'LICENSE.txt'],
];
for (const [name, source, destination, license] of assets) {
  const directory = path.join(root, 'node_modules', name);
  const version = JSON.parse(fs.readFileSync(path.join(directory, 'package.json'), 'utf8')).version;
  if (version !== packages[name]) throw new Error(`Unpinned installed version: ${name}`);
  for (const [from, to] of [[source, destination], [license, `docs/licenses/${name}-${version}.md`]]) {
    const content = fs.readFileSync(path.join(directory, from));
    const target = path.join(root, to);
    if (check) {
      if (!fs.existsSync(target) || !fs.readFileSync(target).equals(content)) {
        throw new Error(`Vendored asset differs from the pinned distribution: ${to}`);
      }
    } else {
      fs.mkdirSync(path.dirname(target), {recursive: true});
      fs.writeFileSync(target, content);
    }
    console.log(`${check ? 'Verified' : 'Updated'} ${to} sha256=${crypto.createHash('sha256').update(content).digest('hex')}`);
  }
}
