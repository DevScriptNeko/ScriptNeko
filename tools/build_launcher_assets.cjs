// SPDX-License-Identifier: GPL-3.0-only
// Offline format conversion of the owner's existing SVG. No artwork redesign,
// app runtime dependency, package installation or network fetch is performed.
// Reproduce with the locked dev tools: node tools/build_launcher_assets.cjs
const fs = require('node:fs/promises');
const path = require('node:path');
const crypto = require('node:crypto');
const { execFile } = require('node:child_process');
const { chromium } = require('@playwright/test');

const ROOT = path.resolve(__dirname, '..');
const ORIGINAL = 'appearance/neko/logo.svg';
const SOURCE = 'appearance/neko/logo-transparent.svg';
const DERIVER = 'tools/derive_brand_logo.py';
const MASCOT = 'appearance/neko/logo-mascot.svg';
const MASCOT_PNG = 'tools/launcher_assets/scriptneko-mascot.png';
const PNG = 'tools/launcher_assets/scriptneko-icon.png';
const ICO = 'tools/launcher_assets/scriptneko.ico';
const PROVENANCE = 'tools/launcher_assets/PROVENANCE.json';
const SIZES = [16, 24, 32, 48, 64, 128, 256];
const sha = raw => crypto.createHash('sha256').update(raw).digest('hex');

function cropTransparentPixels(png) {
  // Copy the decoded RGBA bytes inside their alpha bounds without resampling,
  // repainting or removing any white pixel. Pillow is already locked by the app.
  const python = process.env.SCRIPTNEKO_ASSET_PYTHON || path.join(ROOT, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
  const code = `import io,json,sys
from PIL import Image,__version__
assert __version__=='12.3.0','Use locked Pillow12.3.0'
image=Image.open(io.BytesIO(sys.stdin.buffer.read())).convert('RGBA')
bounds=image.getchannel('A').getbbox()
assert bounds,'Mascot must contain visible artwork'
cropped=image.crop(bounds)
output=io.BytesIO();cropped.save(output,format='PNG')
sys.stdout.buffer.write(output.getvalue())
sys.stderr.write(json.dumps(dict(pillow=__version__,render_dimensions=image.size,alpha_bounds=bounds,png_dimensions=cropped.size)))
`;
  return new Promise((resolve, reject) => {
    const child = execFile(python, ['-B', '-c', code], { encoding: 'buffer', maxBuffer: 8 * 1024 * 1024 }, (error, stdout, stderr) => {
      if (error) return reject(new Error('Locked alpha-only crop failed: ' + stderr.toString('utf8')));
      resolve({ bytes: stdout, metadata: JSON.parse(stderr.toString('utf8')) });
    });
    child.stdin.end(png);
  });
}

function iconFile(images) {
  const header = Buffer.alloc(6 + images.length * 16);
  header.writeUInt16LE(1, 2); header.writeUInt16LE(images.length, 4);
  let offset = header.length;
  images.forEach(({ size, bytes }, index) => {
    const at = 6 + index * 16;
    header[at] = header[at + 1] = size === 256 ? 0 : size;
    header.writeUInt16LE(1, at + 4); header.writeUInt16LE(32, at + 6);
    header.writeUInt32LE(bytes.length, at + 8); header.writeUInt32LE(offset, at + 12);
    offset += bytes.length;
  });
  return Buffer.concat([header, ...images.map(image => image.bytes)]);
}

async function build({ check = false } = {}) {
  const declared = JSON.parse(await fs.readFile(path.join(ROOT, 'package.json'), 'utf8'));
  const playwright = require('@playwright/test/package.json').version;
  if (playwright !== declared.devDependencies['@playwright/test']) throw new Error('Use the locked Playwright dev dependency');
  const source = await fs.readFile(path.join(ROOT, SOURCE));
  const original = await fs.readFile(path.join(ROOT, ORIGINAL));
  const mascotSource = await fs.readFile(path.join(ROOT, MASCOT));
  const svg = source.toString('utf8');
  // This checked project asset is a path-only SVG. Refuse active or external
  // content rather than letting an asset-conversion command fetch or run it.
  if (/<(?:script|foreignObject|image|use)\b|\bon\w+\s*=|\b(?:href|src)\s*=|url\s*\(/i.test(svg)) throw new Error('Logo must be passive self-contained SVG paths');
  if (/<(?:script|foreignObject|image|use)\b|\bon\w+\s*=|\b(?:href|src)\s*=|url\s*\(/i.test(mascotSource.toString('utf8'))) throw new Error('Mascot must be passive self-contained SVG paths');
  const match = svg.match(/\bviewBox\s*=\s*["']\s*([-\d.]+)\s+([-\d.]+)\s+([\d.]+)\s+([\d.]+)\s*["']/);
  if (!match || Number(match[3]) <= 0 || Number(match[4]) <= 0) throw new Error('Logo needs a valid viewBox');
  const viewBox = match.slice(1).map(Number);
  const browser = await chromium.launch({ headless: true });
  let png; const images = [];
  try {
    const context = await browser.newContext({ viewport: { width: 512, height: 512 }, deviceScaleFactor: 1 });
    await context.route('**/*', route => route.abort());
    const page = await context.newPage();
    await page.setContent('<style>html,body{margin:0;width:100%;height:100%;overflow:hidden;background:transparent}img{display:block;width:100%;height:100%;object-fit:contain}</style><img alt="" src="data:image/svg+xml;base64,' + source.toString('base64') + '">');
    await page.locator('img').evaluate(image => image.decode());
    png = await page.screenshot({ omitBackground: true });
    for (const size of SIZES) {
      await page.setViewportSize({ width: size, height: size });
      images.push({ size, bytes: await page.screenshot({ omitBackground: true }) });
    }
    await page.setViewportSize({ width: 1024, height: 1024 });
    await page.locator('img').evaluate((image, uri) => { image.src = uri; return image.decode(); }, 'data:image/svg+xml;base64,' + mascotSource.toString('base64'));
    const mascot = await cropTransparentPixels(await page.screenshot({ omitBackground: true }));
    const ico = iconFile(images);
    const converter = {
      source: 'tools/build_launcher_assets.cjs',
      source_sha256: sha(await fs.readFile(__filename)),
      node: process.version,
      playwright,
      chromium: browser.version(),
      encoding: 'ICO with seven PNG-backed RGBA images'
    };
    const provenance = {
      schema_version: 2, source: ORIGINAL, source_sha256: sha(original), source_viewbox: viewBox,
      display_source: SOURCE, display_source_sha256: sha(source),
      derivation: {
        source: DERIVER, source_sha256: sha(await fs.readFile(path.join(ROOT, DERIVER))),
        command: 'python -B tools/derive_brand_logo.py --check',
        scope: 'Only the exact outside-white vector boundary is removed; original SVG and all interior white/artwork remain preserved.'
      },
      source_background: 'Original purple and interior white preserved; only outside boundary is transparent',
      png: PNG, png_sha256: sha(png), png_dimensions: [512, 512],
      mascot: {
        source: MASCOT, source_sha256: sha(mascotSource),
        png: MASCOT_PNG, png_sha256: sha(mascot.bytes), ...mascot.metadata,
        derivation_command: 'python -B tools/derive_brand_logo.py --variant mascot --check',
        conversion: 'Chromium renders the unchanged isolated source vectors. Pillow crops only alpha=0 outer margins; interior RGBA pixels are copied without resampling or recoloring.'
      },
      icon: ICO, icon_sha256: sha(ico), sizes: SIZES,
      provenance: 'Owner confirmed on 2026-10-26 that this new ScriptNeko logo was created for them/in AI conversations. See docs/licenses/ASSETS.md; original license and trademark limitations remain.',
      conversion: 'Renderer centers the complete derived SVG viewBox with object-fit:contain; no crop, additional path edits, recoloring or non-uniform scaling. Each icon size is rendered directly from the same derived SVG.',
      converter, runtime_dependencies_added: []
    };
    const output = [[PNG, png], [ICO, ico], [MASCOT_PNG, mascot.bytes], [PROVENANCE, Buffer.from(JSON.stringify(provenance, null, 2) + '\n')]];
    if (check) {
      for (const [name, bytes] of output) if (!bytes.equals(await fs.readFile(path.join(ROOT, name)))) throw new Error('Generated launcher asset is stale: ' + name);
    } else {
      for (const [name, bytes] of output) await fs.writeFile(path.join(ROOT, name), bytes);
    }
    return provenance;
  } finally {
    await browser.close();
  }
}

if (require.main === module) {
  if (process.argv.slice(2).some(value => value !== '--check')) throw new Error('Use --check or no arguments');
  build({ check: process.argv.includes('--check') }).then(result => console.log(JSON.stringify(result, null, 2))).catch(error => { console.error(error.message); process.exitCode = 1; });
}
module.exports = { build, iconFile };
