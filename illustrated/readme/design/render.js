// SPDX-License-Identifier: GPL-3.0-only
// Build the GitHub artwork with Chromium. No app, game, or external server is required.
const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { chromium } = require('@playwright/test');
const { headings, buttons } = require('./icons.js');
const scene = require('./scene.js');
const shots = require('./gallery.json');
const root = path.resolve(__dirname, '../../..');
const output = path.join(root, 'illustrated', 'readme');
const file = name => pathToFileURL(path.resolve(root, name)).href;
const read = name => fs.readFileSync(path.resolve(root, name), 'utf8');
const css = read('illustrated/readme/design/cover.css').replaceAll('ASSETS/', file('tools/manual-site/assets')+'/');
const sky = read('docs/user-site/index.html').match(/<svg class="sky"[\s\S]*?<\/svg>/)[0];
if (/<script|<foreignObject|\son\w+=|href=/i.test(sky)) throw Error('Expected only the manual’s decorative paths');
const palette = [
  ['#d3c6ff', '#f2e7ff', '#ffd9ed'], ['#c5ceff', '#ece7ff', '#e1cfff'],
  ['#bcdcfb', '#e2eeff', '#d5d0ff'], ['#cdbaff', '#eee4ff', '#f6d2fb'],
  ['#c9d2ff', '#eae9ff', '#ddc4ff'], ['#cfc2ff', '#f1e7ff', '#ffdbec'],
];
function cover(id) {
  return `<article id="${id}" class="cover">${sky}
    <div class="brand"><h1>Script<span>Neko</span></h1>
    <p>Game localization. Beautifully simple.</p></div>
    <img class="cat" src="${file('tools/manual-site/assets/logo.svg')}" alt="Cat with gamepad">
  </article>`;
}
const nav = Object.entries(buttons).map(([id,[label,icon]]) =>
  `<article class="button" id="${id}"><div><svg viewBox="0 0 24 24" fill="none" stroke="currentColor"
    stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${icon}</svg>${label}</div></article>`
).join('');
const cards = shots.map(({name,caption,source,thumbnail},i) => {
  const [a,b,c] = palette[Math.floor(i/2)%palette.length];
  return `<article class="card" id="${name}-card" style="--a:${a};--b:${b};--c:${c}">
    <figure><section><img src="${file('illustrated/'+(thumbnail || source))}" alt="${caption}"></section>
    <figcaption>${caption}<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"
      stroke-linecap="round" stroke-linejoin="round"><path d="M14.4 3.5h6v6m-17 5v6h6M20 4l-6.2 6.2M4 20l6.2-6.2"/></svg></figcaption>
    </figure></article>`;
}).join('');
// Capture the editor at 1:1, excluding the dim area outside the dialog.
async function jsonDialog(browser) {
  const page = await browser.newPage({viewport:{width:1428,height:888}, deviceScaleFactor:1, offline:true});
  await page.goto(file('illustrated/readme/design/cover.css'));
  await page.setContent(`<!doctype html><style>
    body { margin:0; background:white }
    section { overflow:hidden; width:1428px; height:888px; border-radius:17px }
    img { display:block; position:relative; top:-10px; left:-10px }
    </style><section><img src="${file('illustrated/screens/json-map.png')}" alt="JSON mapping"></section>`);
  await page.locator('img').evaluate(async img => {
    await img.decode();
    if (img.naturalWidth!==1448 || img.naturalHeight!==908) throw Error('Review JSON dialog bounds');
  });
  await page.screenshot({path:path.join(output,'json-fields.png')});
  await page.close();
}
async function main() {
  const browser = await chromium.launch({ headless:true });
  try {
    fs.mkdirSync(path.join(output, 'gallery'), {recursive:true});
    await jsonDialog(browser);
    const page = await browser.newPage({ viewport:{width:1440,height:1040}, deviceScaleFactor:2, reducedMotion:'reduce' });
    const network = [];
    await page.route(/^https?:/, route => {network.push(route.request().url()); return route.abort()});
    // A local document allows file URLs for the supplied font, screenshots and mascot.
    await page.goto(file('illustrated/readme/design/cover.css'));
    const layout = cover('banner') + cover('banner-mobile') + nav + headings + scene.replaceAll('SOURCE/', file('')+'/') + cards;
    await page.setContent(`<!doctype html><meta charset="utf-8"><style>${css}</style><body>${layout}</body>`);
    await page.evaluate(async () => {
      await document.fonts.ready;
      await Promise.all([...document.images].map(img => img.decode()));
      if (![...document.fonts].every(font => font.status === 'loaded')) throw Error('Font missing');
      for (const brand of document.querySelectorAll('.brand')) {
        const cat = brand.nextElementSibling;
        const word = brand.querySelector('span');
        const text = document.createRange();
        text.selectNodeContents(word);
        const reserve = word.getBoundingClientRect().right - text.getBoundingClientRect().right;
        if (text.getClientRects().length!==1 || reserve < parseFloat(getComputedStyle(word).fontSize)*.1)
          throw Error('Review ScriptNeko wordmark bounds');
        if (brand.getBoundingClientRect().right > cat.getBoundingClientRect().left) throw Error('Overlapping logo and type');
      }
    });
    const ids = await page.locator('article').evaluateAll(nodes => nodes.map(n => n.id));
    if (new Set(ids).size !== 16 + shots.length || network.length) throw Error('Unexpected image inventory');
    for (const id of ids) {
      const target = path.join(output, id.endsWith('-card')?'gallery':'',id+'.png');
      await page.locator('#'+id).screenshot({path:target,omitBackground:true,animations:'disabled',scale:id==='scene'?'css':'device'});
    }
    console.log('Rendered '+(ids.length+1)+' README images');
  } finally {await browser.close()}
}
main().catch(e => {console.error(e);process.exitCode=1});
