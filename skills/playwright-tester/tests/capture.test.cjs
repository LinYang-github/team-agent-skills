const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const { once } = require('node:events');
const { spawnSync } = require('node:child_process');
const { chromium } = require('playwright');
const { captureRoute, writeSpec } = require('../scripts/capture-playwright.js');

test('拒绝命令行密码，不回显值',()=>{
  const r = spawnSync(process.execPath,[require.resolve('../scripts/capture-playwright.js'),'--login-password','test-secret'],{encoding:'utf8'});
  assert.equal(r.status,1);
  assert.doesNotMatch(r.stderr,/test-secret/);
});

test('只读捕获和回放排除越界、未授权及无变化动作',async t=>{
  const requests=[];
  const server=http.createServer((req,res)=>{
    requests.push(req.method+' '+req.url);
    if(req.url==='/redirect') return res.writeHead(302,{Location:'/out'}).end();
    res.setHeader('Content-Type','text/html; charset=utf-8');
    res.end(`<button onclick="document.querySelector('dialog').showModal()">详情</button>
      <dialog>ok</dialog><button>帮助</button><button>保存</button><button>自定义</button>
      <button onclick="fetch('/write',{method:'POST'}).catch(()=>{})">预览</button>
      <a href="/redirect">下一页</a>`);
  });
  server.listen(0,'127.0.0.1');
  await once(server,'listening');
  t.after(()=>server.close());
  const browser=await chromium.launch({executablePath:process.env.UI_GATE_CHROMIUM || undefined});
  t.after(()=>browser.close());
  const dir=fs.mkdtempSync(require('node:path').join(require('node:os').tmpdir(),'capture-'));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  const route={index:1,path:'/'};
  const result=await captureRoute(browser,route,{baseUrl:'http://127.0.0.1:'+server.address().port,
    allowActions:[],maxActions:10,waitMs:120},dir);
  assert.deepEqual([...new Set(requests)],['GET /','GET /redirect']);
  assert.deepEqual(result.errors.map(e=>e.action),['预览','下一页']);
  assert.deepEqual(result.skipped_actions.map(e=>e.name),['保存','自定义','帮助']);
  assert.ok(result.actions[0].dialogVisible);
  const spec=fs.readFileSync(dir+'/'+writeSpec(route,result,dir,'js'),'utf8');
  assert.match(spec,/点击详情/);
  assert.match(spec,/routeWebSocket/);
  assert.doesNotMatch(spec,/点击帮助|点击保存|点击预览/);
  new Function(spec);
});

test('主文档错误不生成成功跳转，预期错误仅对指定路径及状态生效',async t=>{
  const server=http.createServer((req,res)=>{
    res.setHeader('Content-Type','text/html; charset=utf-8');
    if(req.url==='/') return res.end('<a href="/detail">详情</a><a href="/gone">预览</a><a href="/denied">帮助</a>');
    res.statusCode=({'/detail':200,'/gone':404,'/denied':403})[req.url] || 404;
    res.end('<main>response</main>');
  });
  server.listen(0,'127.0.0.1');
  await once(server,'listening');
  t.after(()=>server.close());
  const browser=await chromium.launch({executablePath:process.env.UI_GATE_CHROMIUM || undefined});
  t.after(()=>browser.close());
  const dir=fs.mkdtempSync(require('node:path').join(require('node:os').tmpdir(),'capture-'));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  const route={index:1,path:'/'};
  const options={baseUrl:'http://127.0.0.1:'+server.address().port,allowActions:[],maxActions:10,waitMs:100};
  const result=await captureRoute(browser,route,{...options,expectedNavigation:new Map([['/denied',403]])},dir);
  assert.deepEqual(result.errors.map(e=>e.actual),[404]);
  assert.deepEqual(result.actions.map(a=>a.navigationStatus),[200,403]);
  for(const lang of ['js','ts']) {
    const spec=fs.readFileSync(dir+'/'+writeSpec(route,result,dir,lang),'utf8');
    assert.match(spec,/点击详情/);
    assert.match(spec,/点击帮助/);
    assert.match(spec,/"status":403/);
    assert.doesNotMatch(spec,/点击预览/);
    if(lang==='js') new Function(spec);
  }
});
