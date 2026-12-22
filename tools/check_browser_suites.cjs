/* Collect every Playwright configuration, including those outside push CI.
 * On release tags and manual builds execute each additional file once. */
'use strict';
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {spawnSync} = require('node:child_process');
const {check} = require('./test_inventory.cjs');

function plan(inventory, workflow, scripts) {
    const calls = [...workflow.matchAll(/\bpnpm (test[\w:-]+)/g)].map(m => scripts[m[1]] || '');
    const commands = [workflow,...calls].join('\n');
    const regular = new Set([...commands.matchAll(/--config[= ]([\w./-]+\.cjs)/g)].map(m => m[1]));
    if (commands.includes('pnpm exec playwright test --shard=')) regular.add('playwright.config.cjs');
    const covered = new Set(inventory.configs.filter(item => regular.has(item.path)).flatMap(item => item.files));
    const suites = inventory.configs.map(item => {
        const extra = item.files.filter(file => !covered.has(file));
        extra.forEach(file => covered.add(file));
        return {...item,extra};
    });
    const missing = inventory.playwright.filter(file => !covered.has(file));
    if (missing.length) throw Error('Unscheduled browser files: ' + missing.join(', '));
    return suites;
}

// Playwright can terminate the Python fixture before TemporaryDirectory
// exits on Windows. Own the child temp root for exactly one suite so copies
// of the plugin collection do not accumulate across dozens of servers.
function withSuiteTemp(action) {
    const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'scriptneko-suite-'));
    try {
        return action({...process.env, TMPDIR:directory, TMP:directory, TEMP:directory});
    } finally {
        fs.rmSync(directory, {recursive:true, force:true, maxRetries:5, retryDelay:200});
    }
}

function main(shard, count) {
    if (![shard,count].every(Number.isSafeInteger) || shard < 1 || shard > count)
        throw Error('Expected shard and total shard count');
    const root = path.resolve(__dirname,'..');
    const suites = plan(check(root), fs.readFileSync(path.join(root,'.github/workflows/checks.yml'),'utf8'),
        require('../package.json').scripts).filter((_,i) => i % count === shard - 1);
    const cli = require.resolve('@playwright/test/cli');
    const full = process.env.FULL_BROWSER_CHECK === 'true';
    const failed = [];
    for (const suite of suites) {
        const args = [cli,'test','--config',suite.path];
        const list = spawnSync(process.execPath,[...args,'--list','--reporter=list'],
            {cwd:root,encoding:'utf8',maxBuffer:16*1024*1024});
        const names = list.stdout?.replaceAll('\\','/') || '';
        const absent = suite.files.filter(file => !names.includes(path.basename(file)+':'));
        if (list.status !== 0 || absent.length) {
            console.error(suite.path,list.error || list.stderr,names,'Missing:',absent);
            failed.push(suite.path);
            continue;
        }
        console.log(suite.path, 'collected',suite.files.length,'supplemental',suite.extra.length);
        if (!full || !suite.extra.length) continue;
        const output = path.join(root,'.artifacts/supplemental-browser',path.basename(suite.path));
        // This step runs on the Chromium worker. Some fixture configs also
        // declare Firefox and WebKit, which have their own V3 matrix jobs.
        const projects = names.includes('[chromium] ›') ? ['--project=chromium'] : [];
        const run = withSuiteTemp(env => spawnSync(process.execPath,[...args,...projects,'--output',output,'--reporter=list',
            ...suite.extra.map(file => path.basename(file).replaceAll('.', '\\.')+'$')],
            {cwd:root,stdio:'inherit',env}));
        if (run.signal) throw Error('Browser check interrupted: '+run.signal);
        if (run.status !== 0) failed.push(suite.path);
    }
    if (failed.length) throw Error('Failed browser suites: '+failed.join(', '));
}
module.exports = {plan,withSuiteTemp};
if (require.main === module) main(Number(process.argv[2] || 1),Number(process.argv[3] || 1));
