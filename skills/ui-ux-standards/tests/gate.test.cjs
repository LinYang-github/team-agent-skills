'use strict';

const { test } = require('node:test');
const assert = require('node:assert/strict');
const http = require('node:http');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawn } = require('node:child_process');
const { once } = require('node:events');

function project(t, files) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'ui-gate-'));
  t.after(() => fs.rmSync(root, {recursive: true, force: true}));
  fs.mkdirSync(path.join(root, 'src'));
  for (const [name, source] of Object.entries(files))
    fs.writeFileSync(path.join(root, 'src', name), source);
  return async (settings, expected, ...args) => {
    const config = path.join(root, 'ui-gate.json');
    fs.writeFileSync(config, JSON.stringify({sources: ['src'], ...settings}));
    const output = fs.mkdtempSync(path.join(root, 'result-'));
    const child = spawn(process.execPath, [path.resolve(__dirname, '../scripts/ui-gate.cjs'),
      '--config', config, '--output', output, ...args], {env: {...process.env, UI_GATE_STORAGE_STATE: ''}});
    let logs = '';
    for (const stream of [child.stderr, child.stdout]) stream.on('data', b => logs += b);
    const [code] = await once(child, 'close');
    const folder = fs.readdirSync(output)[0];
    assert.ok(folder, logs);
    const dir = path.join(output, folder);
    const read = name => fs.readFileSync(path.join(dir, name), 'utf8');
    const report = JSON.parse(read('report.json'));
    assert.equal(code, expected, logs + read('report.md').slice(0, 1400));
    return {report, md: read('report.md'), dir, root, has: rule => report.findings.some(f => f.rule === rule)};
  };
}

test('项目设计差异默认提示，可升级；例外只覆盖指定目标及数量', async t => {
  const run = project(t, {
    'Page.vue': '<template><button>进入</button></template><style scoped>.a{color:#fff;margin:7px;border-radius:10px}</style>',
    'tokens.css': ':root{--accent:#456789}',
    'form.tsx': 'export const F = () => <input style={{color:"rgb(0 0 0)"}}/>',
    'app.ts': '// alert("test")\nconst x = "confirm()"; const disabled: boolean = false;'
  });
  const c = {tokenFiles: ['src/tokens.css']};
  const first = await run(c, 0, '--static');
  assert.equal(first.report.counts.review, 4);
  assert.equal(first.report.files, 4);
  assert.match(first.md, /仅检查静态/);
  const rules = {'raw-color': {level: 'fail', reason: '只允许令牌'}};
  const next = await run({...c, rules, radii: [10], spacing: [7],
    exceptions: [{rule: 'raw-color', target: 'src/Page.vue', reason: '迁移旧样式'}]}, 1, '--static');
  assert.deepEqual(next.report.counts, {fail: 1, review: 0, excepted: 1, error: 0});
});

test('离线资源、禁用组件和原生弹窗，业务 API 与本地资源放行', async t => {
  const run = project(t, {
    'Main.vue': '<template><XDate/><img src="https://cdn.invalid/a.png?secret=x"><a href="https://support.invalid">帮助</a></template>' +
      '<script setup lang="ts">const v: number=1; window.confirm("继续")</script>',
    'app.scss': '/* #abc */.x{background:url(//cdn.invalid/a.png)}',
    'api.ts': 'fetch("https://backend.invalid/x");',
    'local.html': '<script src="/app.js"></script>'
  });
  const r = await run({forbiddenTags: ['XDate']}, 1, '--static');
  assert.equal(r.report.counts.fail, 4);
  assert.ok(r.has('native-dialog') && r.has('component') && r.has('external-asset'));
  assert.doesNotMatch(r.md, /secret|backend|support/);
  const ok = await run({assetOrigins: ['https://cdn.invalid'],
    rules: {'native-dialog': {level: 'review', reason: '迁移期'}}}, 0, '--static');
  assert.equal(ok.report.counts.review, 1);
});

test('无源码、解析失败、配置拼写错误和范围缺失不能假通过', async t => {
  const run = project(t, {'broken.ts': 'const broken = ;'});
  assert.ok((await run({}, 2, '--static')).has('parse'));
  for (const c of [{sources: ['missing']}, {unknown: true}, {rules: {typo: {level:'review', reason:'test'}}}])
    assert.ok((await run(c, 2, '--static')).has('execution'));
  await run({}, 2);
  await run({baseURL:'http://localhost', pages:[{id:'a',path:'/',ready:'main'}], themes:['light']}, 2);
});

const page = '<!doctype html><html lang="zh"><title>测试</title><style>' +
  'body{color:black;background:white} @media(prefers-color-scheme:dark){body{color:white;background:black}}' +
  'button{font:16px sans-serif;height:32px;border-radius:4px;color:inherit;background:inherit}' +
  '</style><main><button id="go" onclick="throw Error()">进入</button></main>';
async function fixture(t) {
  const server = http.createServer((req, res) => {
    if (req.url === '/redirect') return res.writeHead(302,{location:'/'}).end();
    if (req.url === '/missing') return res.writeHead(404).end();
    res.setHeader('Content-Type', 'text/html; charset=utf-8');
    if (req.url === '/native') return res.end('<main><input type=checkbox aria-label="测试"><select hidden></select></main>');
    if (req.url === '/picker') return res.end('<main><button role="combobox" aria-label="范围" aria-expanded="false" aria-controls="opts" type="button" id="pick" ' +
      'onclick="opts.hidden=false; this.setAttribute(\'aria-expanded\',true)" ' +
      'onkeydown="if(event.key===\'Escape\'){opts.hidden=true;this.setAttribute(\'aria-expanded\',false)}">范围</button>' +
      '<div id="opts" role="listbox" hidden><div role="option">全部</div></div></main>');
    if (req.url === '/plain') return res.end('<main>单主题</main>');
    if (req.url === '/long') return res.end(page + '<section style="height:2000px"></section>');
    // 让文字对比度样本完整落在视口内，避免依赖 CI 的中文字体。横向溢出单独制造。
    if (req.url === '/bad') return res.end(page + '<p style="font:16px sans-serif;color:#aaa;background:white">Low contrast 低对比度</p>' +
      '<div style="width:5000px;height:2px"></div>' +
      '<div style="overflow:hidden;width:5px;white-space:nowrap">过长文字</div>' +
      '<div id="icon" style="height:20px;background:#eee"></div>' +
      '<img src="https://cdn.invalid/secret?token=abc"><img src="/missing">' +
      '<script>document.querySelector("button").disabled=true;throw Error("secret")</script>');
    res.end(page);
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => server.close());
  return {baseURL: 'http://127.0.0.1:' + server.address().port, timeoutMs: 5000};
}

test('真实 Chromium 双主题双窗口，不触发真实点击，保存截图并检出基线变化', async t => {
  const run = project(t, {'index.html':'<main></main>'});
  const c = {...await fixture(t), pages:[{id:'home',path:'/',ready:'main',actions:['#go']}]};
  const result = await run(c, 0);
  assert.equal(result.report.cases.length, 4);
  for (const item of result.report.cases) assert.ok(fs.statSync(path.join(result.dir, item.image)).size);
  const baseline = {dir:path.relative(result.root, result.dir), maxDiffRatio:0};
  const [light, dark] = result.report.cases;
  fs.copyFileSync(path.join(result.dir, dark.image), path.join(result.dir, light.image));
  const changed = await run({...c, baseline}, 1);
  assert.ok(changed.has('screenshot'));
  assert.ok(changed.report.cases[0].diffRatio > .1);
  assert.equal(changed.report.cases[1].diffRatio, 0);
});

test('定制窗口及单主题，阻断对比度、不可点击、溢出、脚本与网络错误', async t => {
  const run = project(t, {'main.ts':'export {}'});
  const c = {...await fixture(t), themes:['light'], viewports:[{width:1024,height:768}],scopeReason:'仅配浅色终端'};
  const result = await run({...c, pages:[{id:'bad',path:'/bad',ready:'main',actions:['#go'],
    contrast:[{selector:'#icon', part:'backgroundColor', against:'body'}]}]}, 1);
  for (const rule of ['color-contrast','action','resource','external-request','page-error',
    'horizontal-overflow','non-text-contrast','text-clipped']) assert.ok(result.has(rule),rule + result.md);
  assert.ok(result.report.findings.some(f => f.rule === 'color-contrast' && f.level === 'fail'), result.md);
  assert.match(result.md, /仅配浅色终端/);
  assert.doesNotMatch(result.md, /secret|token=abc/);
  await run({...c, pages:[{id:'plain',path:'/plain',ready:'main'}]}, 0);
});

test('伪双主题、登录跳转不能通过', async t => {
  const run = project(t, {'app.ts':'export {}'});
  const c = {...await fixture(t), viewports:[{width:900,height:700}],scopeReason:'固定终端'};
  const result = await run({...c,pages:[{id:'one',path:'/plain',ready:'main'},
    {id:'two',path:'/redirect',ready:'main'}]}, 2);
  assert.ok(result.has('theme-unchanged') && result.has('browser-check'));
});

test('同一项目按页面区分长文与固定工作台，例外不扩散到其他窗口', async t => {
  const run = project(t, {'app.ts':'export {}'});
  const c = {...await fixture(t), themes:['light'], scopeReason:'浅色终端',
    pages:[{id:'article',path:'/long',ready:'main'},
      {id:'board',path:'/long',ready:'main',fullHeight:true}]};
  const original = await run(c, 1);
  const failures = original.report.findings.filter(f => f.rule === 'workbench-scroll');
  assert.equal(failures.length, 2);
  assert.equal(failures[0].target, 'board html:nth-child(1)');
  assert.ok(failures.every(f => f.case.startsWith('board-')));
  const r = await run({...c, exceptions:[{rule:'workbench-scroll',target:failures[0].target,
    caseId:failures[0].case, count:2, reason:'低高度窗口允许纵向滚动'}]}, 1);
  assert.equal(r.report.counts.excepted, 1);
  assert.equal(r.report.counts.fail, 1);
});

test('模板、JS 字符串及 JSX 检出系统面板，隐藏字段和公共组件可用', async t => {
  const run = project(t, {
    'a.html':'<select></select><input type=date><button title="帮助"></button>',
    'b.jsx':'const a = <select/>; const b = <Select/>; const c = <select hidden/>;',
    'c.js':"const markup='<select '+attrs+'>';",
    'd.vue':'<template><select hidden></select><input type=file></template>'
  });
  const r = await run({},1,'--static');
  assert.equal(r.report.findings.filter(f=>f.rule==='native-control').length,5);
  await run({rules:{'native-control':{level:'review',reason:'全局放行'}}},2,'--static');
  const ok = project(t,{'a.html':'<select hidden></select><input type=file><button>选择</button>'});
  await ok({},0,'--static');
  const exception = project(t,{'page.html':'<select></select>'});
  await exception({exceptions:[{rule:'native-control',target:'src/page.html',reason:'经确认的系统选择页'}]},0,'--static');
});

test('浏览器检查真实外观，缺少展开证据时失败，显式只读选择器留存展开截图',async t => {
  const run = project(t,{'a.js':'export {}'});
  const c = {...await fixture(t),themes:['dark'],viewports:[{width:640,height:480}],scopeReason:'专用终端'};
  const main = {id:'pick',path:'/picker',ready:'main'};
  assert.ok((await run({...c,pages:[{...main,path:'/native'}]},1)).has('native-control'));
  assert.ok((await run({...c,pages:[main]},1)).has('picker-evidence'));
  const r = await run({...c,pages:[{...main,pickers:['#pick']}]},0);
  assert.ok(fs.existsSync(path.join(r.dir,'pick-640x480-dark-picker-1.png')));
});
