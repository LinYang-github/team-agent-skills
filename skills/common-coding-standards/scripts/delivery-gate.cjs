#!/usr/bin/env node
'use strict';

const path = require('node:path');
const fs = require('node:fs');
const { parseArgs } = require('node:util');
const { spawn } = require('node:child_process');
const { policy, inside, names } = require('./policy.cjs');

async function execute(root, cmd, row, log) {
  const [program,...args] = cmd.argv;
  const cwd = inside(root,cmd.cwd);
  if (!fs.statSync(cwd).isDirectory()) throw Error('命令工作目录无效');
  const start = Date.now();
  const detail = {id:cmd.id};
  row.commands.push(detail);
  await new Promise(resolve => {
    // Windows 的 npm.cmd 不是普通可执行文件；通过 npm-cli.js 调用，避免拼接 shell。
    const npm = process.platform === 'win32' && program === 'npm';
    const child = spawn(npm ? process.execPath : program,
      npm ? [path.join(path.dirname(process.execPath),'node_modules/npm/bin/npm-cli.js'),...args] : args,
      {cwd, shell:false, stdio:log ? ['ignore','inherit','inherit'] : 'ignore',
       detached:process.platform !== 'win32'});
    let expired = false;
    const timer = setTimeout(() => {
      expired = true;
      if (!child.pid) return;
      if (process.platform === 'win32') {
        const stop = spawn('taskkill',['/pid',String(child.pid),'/t','/f'],{stdio:'ignore'});
        stop.on('error',()=>child.kill());
        stop.on('exit',code=>{ if (code) child.kill(); });
      } else {
        try { process.kill(-child.pid,'SIGKILL'); } catch { child.kill('SIGKILL'); }
      }
    },cmd.timeoutMs);
    child.once('error',err => { detail.error = err.code || 'spawn'; });
    child.once('close',(code,signal)=>{
      clearTimeout(timer);
      detail.ms = Date.now()-start;
      detail.code = code;
      if (expired || signal || detail.error || code === null || code < 0)
        row.error(cmd.id, expired ? '命令超时' : '命令未正常执行 '+(detail.error || signal || ''));
      else if (cmd.incompleteCodes.includes(code) ||
          (code===2 && args.some(x=>/(?:^|[\\/])(?:ui|delivery)-gate\.cjs$/.test(x))))
        row.error(cmd.id,'子检查未完成，退出码 '+code);
      else if (code !== 0) row.issue('command',cmd.id,'命令退出码 '+code);
      resolve();
    });
  });
}

function save(report,dir) {
  const escape = s => String(s).replace(/[\x00-\x1f]/g,' ').replace(/[\\<>[\]_*|!]/g,'\\$&');
  const lines = ['# 研发交付门禁','',report.status,''];
  for (const g of report.gates) {
    lines.push('## '+g.name+' · '+g.status,'');
    if (g.reason) lines.push(escape(g.reason));
    for (const cmd of g.commands) lines.push('- '+cmd.id+' · 退出码 '+cmd.code+' · '+cmd.ms+' ms');
    for (const s of g.evidence) lines.push('- '+escape(s));
    for (const f of g.findings) lines.push('- **'+f.level+'** '+escape([f.rule,f.target,f.message].join(' · ')));
    lines.push('');
  }
  for (const message of report.errors) lines.push('- '+escape(message));
  fs.mkdirSync(dir,{recursive:true});
  const out = fs.mkdtempSync(path.join(dir,'run-'));
  fs.writeFileSync(path.join(out,'report.json'),JSON.stringify(report,null,2)+'\n');
  fs.writeFileSync(path.join(out,'report.md'),lines.join('\n')+'\n');
  console.log(report.status, path.join(out,'report.md'));
}

async function main() {
  const {values:o} = parseArgs({options:{
    config:{type:'string',default:'delivery-gate.json'},output:{type:'string'},
    only:{type:'string'},base:{type:'string'},'allow-run':{type:'boolean'},verbose:{type:'boolean'}
  }});
  const file = path.resolve(o.config);
  const root = fs.realpathSync(path.dirname(file));
  const report = {errors:[],gates:[],status:'未验证'};
  let config;
  try {
    const raw = JSON.parse(fs.readFileSync(file,'utf8'));
    config = policy(raw);
  } catch(e) {
    const detail = e.issues ? e.issues.map(i=>i.path.join('.')||'顶层字段').join(', ') :
      e instanceof SyntaxError || e.code ? '读取或 JSON 解析失败' : e.message;
    report.errors.push('配置无效 '+detail);
  }
  const selected = o.only === undefined ? names : o.only.split(',');
  if (selected.some(n=>!names.includes(n))) report.errors.push('检查项名称无效');
  if (o.base !== undefined && !o.base.trim()) report.errors.push('基线为空');
  if (!report.errors.length) {
    let executed = 0;
    for (const name of names) {
      const c = config[name];
      const row = {name,status:'未配置',commands:[],evidence:[],findings:[]};
      report.gates.push(row);
      if (!selected.includes(name)) { row.status='本次未选'; continue; }
      if (!c || c.level === 'off') {
        if (c) { row.reason=c.reason; row.status='已关闭'; }
        if (o.only !== undefined) report.errors.push(name+' 未启用');
        continue;
      }
      executed++;
      row.level = c.level;
      row.reason = c.reason;
      row.issue = (rule,target,message) => row.findings.push({level:c.level,rule,target,message});
      row.error = (target,message) => row.findings.push({level:'error',rule:'execution',target,message});
      try {
        if (c.commands) {
          if (!o['allow-run']) row.error(name,'需审阅项目命令并显式传入 --allow-run');
          else for (const cmd of c.commands) await execute(root,cmd,row,o.verbose);
        }
        if (name === 'changes') require('./changes.cjs')(root,{...c,base:o.base ?? c.base},row);
        if (c.openapi) require('./contract.cjs')(root,c,row);
        if (c.scenarios) {
          if (!o['allow-run']) row.error(name,'浏览器操作需显式传入 --allow-run');
          else await require('./interaction.cjs')(c,row);
        }
        if (c.dir) await require('./delivery.cjs')(root,c,row,o['allow-run']);
      } catch (e) {
        const hint = e.issues ? '输入无效 '+e.issues[0].path.join('.') :
          e.code || (e instanceof SyntaxError ? 'JSON 解析失败' : name==='changes' ?
            '请核对 Git 仓库、基线和文件权限' : '检查未完成，请核对输入、浏览器和执行环境');
        row.error(name,hint);
      }
      row.status = row.findings.some(f=>f.level==='error') ? '未完成' :
        row.findings.length ? (c.level==='fail' ? '阻断' : '待复核') : '通过';
    }
    if (!executed) report.errors.push('没有启用任何检查');
  }
  const has = s=>report.gates.some(g=>g.status===s);
  const code = report.errors.length || has('未完成') ? 2 : has('阻断') ? 1 : 0;
  report.status = code===2 ? '验证未完成' : code===1 ? '存在阻断项' :
    has('待复核') ? '已执行项无阻断，仍需复核' : '已执行项通过';
  save(report,o.output ? path.resolve(o.output) : path.join(root,'test-results/delivery-gate'));
  process.exitCode = code;
}
main().catch(()=>{ console.error('请检查命令参数、配置路径和报告目录'); process.exitCode=2; });
