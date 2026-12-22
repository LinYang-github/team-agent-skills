'use strict';

const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const http = require('node:http');
const { once } = require('node:events');
const { spawn,execFileSync } = require('node:child_process');

function fixture(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(),'team-check-'));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  const root = path.join(dir,'project');
  const write = (file,value)=>{
    fs.mkdirSync(path.dirname(path.join(root,file)),{recursive:true});
    fs.writeFileSync(path.join(root,file),typeof value==='string'?value:JSON.stringify(value));
  };
  const run = async (config,status,...args)=>{
    write('delivery-gate.json',config);
    const dest = fs.mkdtempSync(path.join(dir,'result-'));
    const proc = spawn(process.execPath,[path.resolve(__dirname,'../scripts/delivery-gate.cjs'),
      '--output',dest,...args],{cwd:root,stdio:['ignore','ignore','inherit']});
    const [code] = await once(proc,'close');
    const output = path.join(dest,fs.readdirSync(dest)[0]);
    const md = fs.readFileSync(path.join(output,'report.md'),'utf8');
    const report = JSON.parse(fs.readFileSync(path.join(output,'report.json')));
    assert.equal(code,status,md);
    assert.ok(report.gates.length===5 || report.errors.length);
    const findings = report.gates.flatMap(g=>g.findings);
    return {md,report,has:rule=>findings.some(f=>f.rule===rule),findings};
  };
  const git = (...args)=>execFileSync('git',args,{cwd:root,encoding:'utf8',env:{
    ...Object.fromEntries(Object.entries(process.env).filter(([k])=>!k.startsWith('GIT_'))),
    GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:os.devNull
  }});
  return {run,write,git,root};
}

test('按项目选择，空配置、拼写错误、无理由降级、未验证项不能报通过',async t=>{
  const {run}=fixture(t);
  await run({},2);
  await run({build:{command:['false']}},2);
  await run({changes:{level:'fail'}},2);
  await run({interaction:{level:'off',reason:'本项目无界面'}},2);
  await run({changes:{}},2,'--only','contract');
  await run({delivery:{dir:'../outside',required:['secret']}},2);
  await run({contract:{openapi:'a.json'}},2);
});

const command = (code,id='build')=>({id,argv:[process.execPath,'-e',code]});
test('项目构建与类型检查使用实际退出码，支持仅提醒，默认不运行命令',async t=>{
  const {run,root}=fixture(t);
  const build={commands:[command("require('fs').writeFileSync('built','1')"),
    command("console.error('private-fixture');process.exit(3)",'types')]};
  await run({build},2);
  assert.equal(fs.existsSync(path.join(root,'built')),false);
  const failure=await run({build},1,'--allow-run');
  assert.ok(failure.has('command'));
  assert.doesNotMatch(JSON.stringify(failure.report),/private-fixture/);
  assert.equal(fs.existsSync(path.join(root,'built')),true);
  await run({build:{...build,level:'review',reason:'历史模块迁移'}},0,'--allow-run');
  await run({build:{commands:[command('process.exit(0)')]},changes:{}},0,'--allow-run','--only','build');
  await run({build:{commands:[{id:'bad',argv:['nonexistent-test-tool-4a3']}],level:'review',reason:'验证'}},2,'--allow-run');
  await run({build:{commands:[{...command('setTimeout(()=>{},5000)'),timeoutMs:80}]}},2,'--allow-run');
});

test('Git 基线只扫描增量，示例目录不屏蔽门禁改动、删测试和范围异常',async t=>{
  const {run,write,git,root}=fixture(t);
  const config={changes:{scope:['src','examples'],ignoreExamples:['examples'],maxFiles:4}};
  write('delivery-gate.json',config);
  write('src/old.js','return true;\n');
  write('test/a.js','assert(true);\n');
  write('test/b.js','expect(true);\n');
  write('examples/tsconfig.json','{}');
  git('init','-q');
  git('add','.');
  git('-c','user.name=Fixture','-c','user.email=test@example.invalid','commit','-qm','fixture');
  write('src/old.js','return true;\nrun();\n');
  write('src/fixture.test.js',`const sample="it.skip('fixture')";`);
  write('src/check.js','return true;\nreturn [];\nif (error) { return false; }\nconst re = /mockResponse|TODO/;\n');
  write('examples/example.js','return false;\n');
  assert.equal((await run(config,0)).findings.length,0);
  write('src/new.js','function handle() { return true; }\n');
  write('src/save.ts','const mockResponse = 1;\n');
  git('add','src/save.ts');
  write('examples/tsconfig.json','{"strict":false}');
  fs.unlinkSync(path.join(root,'test/a.js'));
  write('test/b.js','it.skip("todo");\n');
  const r=await run(config,0);
  for(const rule of ['volume','scope','policy','removed-test','assertion','test-filter','mock','stub'])
    assert.ok(r.has(rule),rule+r.md);
  assert.equal(r.findings.filter(f=>f.rule==='stub').length,1);
  await run({changes:{...config.changes,level:'fail',reason:'本次冻结修改范围'}},1);
  await run(config,2,'--base','missing-reference');
});

test('比对方法、必填参数、请求字段和嵌套返回类型，无法展开的结构单独报告',async t=>{
  const {run,write}=fixture(t);
  const json=schema=>({content:{'application/json':{schema}}});
  const ref={$ref:'#/components/schemas/Item'};
  const spec={openapi:'3.0.3',components:{schemas:{Item:{type:'object',required:['id'],properties:{
    id:{type:'integer'},name:{type:'string'}}}}},paths:{'/jobs/{key}':{
    parameters:[{name:'key',in:'path',required:true,schema:{type:'string'}}],
    post:{parameters:[{name:'page',in:'query',required:true,schema:{type:'integer'}}],
      requestBody:{required:true,...json(ref)},responses:{201:json({type:'object',properties:{
        data:{type:'array',items:ref}}})}}}}};
  const use={id:'jobs',path:'/jobs/{key}',method:'POST',status:201,
    params:{'path.key':'string','query.page':'integer'},body:{id:'integer'},response:{'data[].id':'number'}};
  const c={contract:{openapi:'spec.json',consumers:'calls.json'}};
  write('spec.json',spec);
  write('calls.json',[use]);
  await run(c,0);
  write('calls.json',[{...use,method:'GET'},{...use,id:'wrong',params:{'path.key':'integer'},
    body:{name:'string'},response:{'data[].id':'string','data[].absent':'integer'}}]);
  const r=await run(c,1);
  assert.equal(r.findings.length,6,r.md);
  write('calls.json',[{...use,status:200}]);
  await run(c,1);
  write('calls.json',[use]);
  spec.components.schemas.Item={oneOf:[{type:'string'}]};
  write('spec.json',spec);
  await run(c,2);
  write('spec.json','not-json');
  await run(c,2);
});

test('离线产物检查允许已批准的内网源，验证本地资源和制品命令',async t=>{
  const {run,write}=fixture(t);
  const delivery={dir:'bundle',required:['bin/service','www/index.html'],webRoot:'www'};
  await run({delivery},1);
  write('bundle/bin/service','binary');
  write('bundle/www/index.html','<link rel="stylesheet" href="./style.css?v=2"><script src="/app.js"></script>');
  write('bundle/www/style.css','a{background:url(icon.png)}');
  write('bundle/www/icon.png','PNG');
  write('bundle/www/app.js','fetch("/api")');
  await run({delivery},0);
  write('bundle/bin/service','');
  write('bundle/www/style.css','@import "https://fonts.invalid/f.css?token=testsecret"; a{background:url(no.png)}');
  const r=await run({delivery},1);
  for(const key of ['missing-file','missing-asset','remote-asset']) assert.ok(r.has(key));
  assert.doesNotMatch(r.md,/testsecret/);
  write('bundle/www/no.png','local');
  write('bundle/bin/service','binary');
  delivery.assetOrigins=['https://fonts.invalid'];
  delivery.commands=[{...command("require('fs').statSync('bin/service')",'smoke'),cwd:'bundle'}];
  await run({delivery},0,'--allow-run');
  delivery.commands=[command('process.exit(1)','smoke')];
  await run({delivery},1,'--allow-run');
});

test('断网加载交付页面，能发现运行时拼接的远程依赖与漏包',async t=>{
  const {run,write}=fixture(t);
  const c={delivery:{dir:'bundle',webRoot:'.',offlinePages:[{id:'offline',path:'/',ready:'#ready'}]}};
  write('bundle/index.html','<main>App</main><script src="app.js"></script>');
  const boot='document.querySelector("main").id="ready";';
  write('bundle/app.js',boot);
  await run(c,0,'--allow-run');
  write('bundle/app.js',boot+'for(const p of ["https://cdn.invalid/","/missing"]) (new Image()).src=p+"a.png";');
  const r=await run(c,1,'--allow-run');
  assert.ok(r.has('offline-network') && r.has('offline-missing'),r.md);
});

async function app(t) {
  let writes=0;
  const server=http.createServer((req,res)=>{
    if(req.method==='POST') writes++;
    res.setHeader('Content-Type','text/html; charset=utf-8');
    if(req.url==='/toggle') return res.end('<main><button onclick="this.disabled=true;document.querySelector(\'input\').disabled=false">Edit</button><input disabled></main>');
    if(req.url==='/dismiss') return res.end('<main><button onclick="document.querySelector(\'aside\').remove()">Close</button><aside>notice</aside></main>');
    if(req.url==='/early') return res.end('<main><input oninput="fetch(\'/save\',{method:\'POST\'}).catch(()=>{})"><button>Save</button><p>saved</p></main>');
    res.end('<main><input><button>Save</button><p>idle</p></main><script>'+
      'document.querySelector("button").onclick=async()=>{'+
      'const label=document.querySelector("p");const save=()=>fetch("/save",{method:"POST",body:JSON.stringify({title:document.querySelector("input").value})});'+
      'if(location.pathname==="/fake"){label.textContent="saved";return}'+
      'if(location.pathname==="/twice")save().catch(()=>{});'+
      'try{label.textContent=(await save()).ok?"saved":"retry"}catch{label.textContent="retry"}};</script>');
  });
  server.listen(0,'127.0.0.1');
  await once(server,'listening');
  t.after(()=>server.close());
  return {origin:'http://127.0.0.1:'+server.address().port,writes:()=>writes};
}

test('真实点击，模拟服务失败和网络中断，重试成功，写入不出浏览器',async t=>{
  const {run}=fixture(t);
  const {origin,writes}=await app(t);
  const call={method:'POST',path:'/save'};
  const scenario={id:'retry',path:'/',ready:'main',calls:[{...call,afterStep:2,status:503},{...call,afterStep:4,status:200,json:{ok:true}}],
    steps:[{fill:'input',value:'fixture'},{click:'button'},{visible:'p',contains:'retry'},
      {click:'button'},{visible:'p',contains:'saved'}]};
  const interaction={origin,scenarios:[scenario,{...scenario,id:'timeout',calls:[{...call,abort:'timedout'},scenario.calls[1]]}]};
  await run({interaction},2);
  await run({interaction},0,'--allow-run');
  assert.equal(writes(),0);
  await run({interaction:{origin,scenarios:[{id:'stale',path:'/fake',ready:'main',
    steps:[{click:'button'},{visible:'main'}]}]}},2,'--allow-run');
});

test('虚假成功、误发写请求、重复提交、结果不符均拦截',async t=>{
  const {run}=fixture(t);
  const {origin,writes}=await app(t);
  const s={id:'fake',path:'/fake',ready:'main',calls:[{method:'POST',path:'/save',status:200}],
    steps:[{click:'button'},{visible:'p',contains:'saved'}]};
  const r=await run({interaction:{origin,timeoutMs:1800,scenarios:[s,
    {...s,id:'twice',path:'/twice'}, {...s,id:'write',path:'/',calls:[],steps:[{click:'button'},{visible:'p',contains:'retry'}]},
    {...s,id:'wrong',steps:[{click:'button'},{visible:'p',contains:'retry'}]}]}},1,'--allow-run');
  for(const key of ['missing-call','unexpected-write','duplicate','interaction']) assert.ok(r.has(key),r.md);
  assert.equal(writes(),0);
});

test('五项联跑，示例配置可解析，提醒不掩盖阻断或未执行',async t=>{
  const {run,write,git}=fixture(t);
  const {policy}=require('../scripts/policy.cjs');
  for(const name of ['native-gate','delivery-gate'])
    policy(require('../examples/'+name+'.json'));
  const {origin,writes}=await app(t);
  const config={
    build:{commands:[command("require('fs').writeFileSync('index.html','<main>ok</main>')")]},
    changes:{scope:['src']},
    contract:{consumers:'consumers.json',openapi:'api.json'},
    interaction:{origin,scenarios:[{id:'save',path:'/',ready:'main',
      calls:[{method:'POST',path:'/save',status:201}],
      steps:[{click:'button'},{visible:'p',contains:'saved'}]}]},
    delivery:{dir:'.',required:['index.html']}
  };
  write('delivery-gate.json',config);
  write('consumers.json',[{id:'save',path:'/save',method:'POST',status:201}]);
  write('api.json',{openapi:'3.1.0',paths:{'/save':{post:{responses:{201:{description:'ok'}}}}}});
  write('.gitignore','index.html\n');
  git('init','-q');
  git('add','.');
  git('-c','user.name=Fixture','-c','user.email=test@example.invalid','commit','-qm','fixture');
  write('src/submit.js','function save() { return true; }');
  const ok=await run(config,0,'--allow-run');
  assert.deepEqual(ok.report.gates.map(g=>g.status),['通过','待复核','通过','通过','通过']);
  write('api.json',{openapi:'3.1.0',paths:{}});
  const failed=await run(config,1,'--allow-run');
  assert.ok(failed.has('contract') && failed.has('stub'));
  const incomplete=await run(config,2);
  assert.ok(incomplete.has('execution') && incomplete.has('contract'));
  assert.equal(writes(),0);
});

test('子门禁未完成不随 review 降级，其他工具沿用自身退出码',async t=>{
  const {run,write}=fixture(t);
  const check=(cmd,status)=>run({build:{commands:[cmd],level:'review',reason:'试行'}},status,'--allow-run');
  const cmd=command('process.exit(2)');
  await check(cmd,0);
  await check({...cmd,incompleteCodes:[2]},2);
  write('ui-gate.cjs','process.exit(2)');
  await check({id:'ui',argv:[process.execPath,'ui-gate.cjs']},2);
});

test('输入时提前调用不能证明点击生效，按步骤检查载荷',async t=>{
  const {run}=fixture(t);
  const {origin,writes}=await app(t);
  const check=(path,extra,code)=>run({interaction:{origin,scenarios:[{id:'save',path,ready:'main',
    calls:[{method:'POST',path:'/save',status:200,...extra}],
    steps:[{fill:'input',value:'test'},{click:'button'},{visible:'p',contains:'saved'}]}]}},code,'--allow-run');
  const early=await check('/early',{},2);
  assert.ok(early.has('wrong-step') && early.has('missing-call'),early.md);
  assert.ok((await check('/',{requestJson:{title:'unexpected'}},1)).has('payload'));
  await check('/',{requestJson:{title:'test'},afterStep:2},0);
  await check('/',{afterStep:3},2);
  assert.equal(writes(),0);
});

test('历史代码按路径解码，大小及跳过范围有依据且不屏蔽测试',async t=>{
  const {run,write,git,root}=fixture(t);
  write('legacy/文件.cpp','');
  git('init','-q');
  git('add','.');
  git('-c','user.name=Fixture','-c','user.email=test@example.invalid','commit','-qm','fixture');
  const bytes=Buffer.concat([Buffer.from('// '),Buffer.from([0xd6,0xd0,0xce,0xc4]),Buffer.from('\nfunction save() { return true; }\n')]);
  for (const name of ['文件.cpp','other.cpp']) fs.writeFileSync(path.join(root,'legacy',name),bytes);
  write('src/current.cpp','// 当前模块\n');
  await run({changes:{}},2);
  const changes={encodings:[{path:'legacy',encoding:'gbk'}]};
  const ok=await run({changes},0);
  assert.equal(ok.findings.filter(f=>f.rule==='stub').length,2,ok.md);
  write('generated/code.cpp','a'.repeat(128));
  await run({changes:{...changes,maxFileBytes:64}},2);
  await run({changes:{...changes,maxFileBytes:128}},0);
  const scoped={...changes,maxFileBytes:64,skipContent:[{path:'generated',reason:'由生成器专项验证'}]};
  const r=await run({changes:scoped},0);
  assert.match(r.md,/未扫描内容 generated\/code.cpp/);
  await run({changes:{...scoped,skipContent:[{path:'generated'}]}},2);
  await run({changes:{...scoped,skipContent:[{path:'.',reason:'过宽'}]}},2);
  write('generated/test/a.js','it.skip("case");');
  assert.ok((await run({changes:scoped},0)).has('test-filter'));
  write('generated2/code.cpp','b'.repeat(128));
  await run({changes:scoped},2);
  await run({changes:{...changes,maxFileBytes:64,ignoreExamples:['generated','generated2']}},0);
});

test('请求头不区分大小写，查询参数保持原义，数组方向和元素覆盖单独判断',async t=>{
  const {run,write}=fixture(t);
  const json=schema=>({content:{'application/json':{schema}}});
  const c={contract:{openapi:'spec.json',consumers:'calls.json'}};
  const array={type:'array',items:{type:'object',required:['id'],properties:{id:{type:'integer'},value:{type:'string'}}}};
  const root={type:'object',properties:{items:array}};
  const op={parameters:[{in:'header',name:'X-Request-ID',required:true,schema:{type:'string'}},
    {in:'query',name:'pageSize',required:true,schema:{type:'integer'}}],
    requestBody:json(root),responses:{200:json(root)}};
  const use={id:'a',path:'/a',method:'POST',status:200,params:{'header.x-request-id':'string','query.pageSize':'integer'},
    body:{'items[].id':'integer'},response:{'items[].id':'integer'}};
  const check=async (extra,code)=>{
    write('spec.json',{openapi:'3.0.3',paths:{'/a':{post:op}}});
    write('calls.json',[{...use,...extra}]);
    return run(c,code);
  };
  await check({},0);
  await check({params:{'header.X-REQUEST-ID':'string','query.pagesize':'integer'}},1);
  await check({body:{items:'array'}},2);
  await check({body:{'items[].value':'string'}},1);
  array.writeOnly=true;
  assert.match((await check({},1)).md,/response/);
  delete array.writeOnly;
  array.readOnly=true;
  assert.match((await check({},1)).md,/body/);
});

test('隐藏可作为独立结果，操作前已隐藏不构成证据',async t=>{
  const {run}=fixture(t);
  const {origin}=await app(t);
  const check=(path,steps,status)=>run({interaction:{origin,timeoutMs:1500,scenarios:[
    {id:'close',path,ready:'main',steps:[{click:'button'},...steps]}]}},status,'--allow-run');
  await check('/toggle',[{visible:'button',enabled:false},{visible:'input',enabled:true}],0);
  await check('/dismiss',[{hidden:'aside'}],0);
  await check('/dismiss',[{hidden:'aside'},{visible:'main'}],0);
  await check('/fake',[{hidden:'aside'}],2);
  await check('/fake',[{hidden:'p'}],1);
});

test('部署子路径同时映射静态与断网检查，前缀相似或越界路径不能混用',async t=>{
  const {run,write}=fixture(t);
  const delivery={dir:'dist',webRoot:'.',basePath:'/app/'};
  write('dist/index.html','<link rel="stylesheet" href="./assets/a.css"><main></main><script src="/app/assets/a.js"></script>');
  write('dist/assets/a.js','document.querySelector("main").textContent="ok"');
  write('dist/assets/a.css','main{background:url(./icon.svg)}');
  write('dist/assets/icon.svg','<svg xmlns="http://www.w3.org/2000/svg"/>');
  await run({delivery:{...delivery,offlinePages:[{id:'app',path:'/app/',ready:'main'}]}},0,'--allow-run');
  await run({delivery:{...delivery,basePath:'/../'}},2);
  write('dist/index.html','<script src="/app2/assets/a.js"></script>');
  assert.ok((await run({delivery},1)).has('missing-asset'));
  write('dist/index.html','<script src="/app/assets/missing.js"></script>');
  await run({delivery},1);
});
