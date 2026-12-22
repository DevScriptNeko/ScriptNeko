'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const {imports,discover,check}=require('../tools/test_inventory.cjs');
const {plan,withSuiteTemp}=require('../tools/check_browser_suites.cjs');

test('supplemental suite cleanup owns only its temporary files, even on failure',()=>{
    const parent=[process.env.TMPDIR,process.env.TMP,process.env.TEMP];
    let child;
    withSuiteTemp(outer=>{
        const sentinel=path.join(outer.TMP,'sentinel');
        fs.writeFileSync(sentinel,'keep');
        assert.throws(()=>withSuiteTemp(env=>{
            child=env.TMP;
            assert.equal(child,env.TMPDIR);
            assert.equal(child,env.TEMP);
            assert.notEqual(child,outer.TMP);
            fs.mkdirSync(path.join(child,'plugins'));
            fs.writeFileSync(path.join(child,'plugins','fixture'),'test');
            throw Error('server failed');
        }),/server failed/);
        assert.equal(fs.existsSync(child),false);
        assert.equal(fs.readFileSync(sentinel,'utf8'),'keep');
    });
    assert.deepEqual([process.env.TMPDIR,process.env.TMP,process.env.TEMP],parent);
});

test('release plan covers omitted files once even with overlapping configs',()=>{
    const files=['tests/test_main.cjs','tests/test_video.cjs','tests/test_extra.cjs'];
    const inventory={playwright:files,configs:[
        {path:'tests/one.cjs',files},
        {path:'tests/two.cjs',files:[files[2]]},
        {path:'playwright.config.cjs',files:[files[0]]},
        {path:'tests/videos.cjs',files:[files[1]]}
    ]};
    const workflow='pnpm exec playwright test --shard=1/4\npnpm test:video';
    const scripts={'test:video':'playwright test --config tests/videos.cjs'};
    assert.deepEqual(plan(inventory,workflow,scripts).flatMap(item=>item.extra),[files[2]]);
    assert.throws(()=>plan({...inventory,playwright:[...files,'missing']},workflow,scripts),/Unscheduled/);
});

function fixture(t,files) {
    // Worktrees and QA checkouts can be under a hidden parent directory.
    const root=fs.mkdtempSync(path.join(os.tmpdir(),'.scriptneko-test-inventory-'));
    t.after(()=>fs.rmSync(root,{recursive:true,force:true}));
    for(const name of ['tests','tools'])fs.mkdirSync(path.join(root,name));
    for(const [name,source] of Object.entries(files))fs.writeFileSync(path.join(root,name),source);
    return root;
}

test('AST discovery ignores import-shaped text in strings and comments',()=>{
    assert.deepEqual(imports(`// require('node:test')\nconst text="require('@playwright/test')"; const assert=require('node:assert');`),['node:assert']);
});

test('explicit Node ownership permits real Playwright browser drivers and expectations',t=>{
    const root=fixture(t,{'tests/test_driver.cjs':`const test=require('node:test');const {chromium,expect}=require('@playwright/test');`});
    assert.deepEqual(discover(root),{node:['tests/test_driver.cjs'],playwright:[]});
});

test('browser framework ownership follows a shared public helper',t=>{
    const root=fixture(t,{'tests/test_browser.cjs':`const {test}=require('./helper.cjs');`,'tests/helper.cjs':`module.exports=require('@playwright/test');`});
    assert.deepEqual(discover(root),{node:[],playwright:['tests/test_browser.cjs']});
});

test('mixed test owners fail before either runner starts',t=>{
    const root=fixture(t,{'tests/test_mixed.cjs':`const nodeTest=require('node:test');const {test:browserTest}=require('@playwright/test');`});
    assert.throws(()=>discover(root),/expected one test framework, found node, playwright/);
});

test('a test with no known framework fails closed',t=>{
    const root=fixture(t,{'tests/test_unknown.cjs':`const assert=require('node:assert');`});
    assert.throws(()=>discover(root),/test_unknown.cjs: expected one test framework/);
});

test('a browser file absent from all fixture configurations is rejected',t=>{
    const root=fixture(t,{'tests/test_missing.cjs':`const {test}=require('@playwright/test');`});
    assert.throws(()=>check(root),/Browser tests without a fixture configuration:\ntests\/test_missing.cjs/);
});

test('root configurations also cover installation and project automation fixtures',t=>{
    const root=fixture(t,{
        'tests/test_setup.cjs':"const {test}=require('@playwright/test');",
        'tests/test_automation.cjs':"const {test}=require('@playwright/test');",
        'playwright.setup.config.cjs':"module.exports={testDir:'./tests',testMatch:'test_setup.cjs'};",
        'playwright.automation.config.cjs':"module.exports={testDir:'./tests',testMatch:'test_automation.cjs'};"
    });
    assert.deepEqual(check(root).configs.flatMap(config=>config.files).sort(),discover(root).playwright);
});

const browserSource="const {test}=require('@playwright/test');";

test('wizard fixture coverage is the union of per-project matches without a top-level testMatch',t=>{
    const root=fixture(t,{
        'tests/test_admin.cjs':browserSource,
        'tests/test_layout.cjs':browserSource,
        'tests/test_access.cjs':browserSource,
        'tests/playwright.wizard-migration.config.cjs':`module.exports={projects:[
            {name:'recovery',testMatch:'test_admin.cjs'},
            {name:'layout',testMatch:['test_layout.cjs','test_admin.cjs']},
            {name:'access',testMatch:'test_access.cjs'}
        ]};`
    });
    assert.deepEqual(check(root).configs[0].files,['tests/test_access.cjs','tests/test_admin.cjs','tests/test_layout.cjs']);
});

test('projects inherit or replace each of testDir, testMatch and testIgnore independently',t=>{
    const root=fixture(t,{
        'tests/test_main.cjs':browserSource,
        'tests/test_extra.cjs':browserSource,
        'tests/test_skip.cjs':browserSource,
        'tests/test_override.cjs':browserSource,
        'playwright.config.cjs':`module.exports={testDir:'tests',testMatch:'test_*.cjs',testIgnore:['test_extra.cjs','test_skip.cjs'],projects:[
            {name:'main',testIgnore:/extra|override|skip/},
            {name:'inherits-ignore',testMatch:'test_skip.cjs'},
            {name:'extra',testMatch:'test_extra.cjs',testIgnore:[]},
            {name:'other-dir',testDir:'tools',testMatch:'test_override.cjs'}
        ]};`,
        'tests/playwright.others.config.cjs':`module.exports={testMatch:['test_skip.cjs','test_override.cjs']};`
    });
    assert.deepEqual(check(root).configs[0].files,['tests/test_extra.cjs','tests/test_main.cjs']);
});

test('a top-level match cannot hide files excluded from every project',t=>{
    const root=fixture(t,{
        'tests/test_missing.cjs':browserSource,
        'tests/playwright.config.cjs':`module.exports={testMatch:'test_missing.cjs',projects:[
            {testMatch:'test_other.cjs'}, {testIgnore:'test_*.cjs'}, {testMatch:[]}
        ]};`
    });
    assert.throws(()=>check(root),/Browser tests without a fixture configuration:\ntests\/test_missing.cjs/);
});

test('file matchers support repeated global regexes, path globs and the default Playwright suffixes',t=>{
    const root=fixture(t,{
        'tests/test_a.cjs':browserSource,
        'tests/test_b.cjs':browserSource,
        'tests/test_other.spec.cjs':browserSource,
        'tests/test_path.cjs':browserSource,
        'playwright.config.cjs':String.raw`module.exports={projects:[
            {testMatch:/\/tests\/test_[ab]\.cjs$/g}, {testMatch:'tests/TEST_P*.cjs'}, {}
        ]};`
    });
    assert.deepEqual(check(root).configs[0].files,discover(root).playwright);
});

test('fixture coverage includes explicit tool acceptance configs and preserves caller environment',t=>{
    const root=fixture(t,{
        'tests/test_acceptance.cjs':`const {test}=require('@playwright/test');`,
        'tools/load.config.cjs':`process.env.SCRIPTNEKO_TEST_INVENTORY_TEMP='fixture';module.exports={testDir:'../tests',testMatch:['test_acceptance.cjs']};`
    });
    const before=process.env.SCRIPTNEKO_TEST_INVENTORY_TEMP;
    assert.equal(check(root).configs[0].files[0],'tests/test_acceptance.cjs');
    assert.equal(process.env.SCRIPTNEKO_TEST_INVENTORY_TEMP,before);
});
