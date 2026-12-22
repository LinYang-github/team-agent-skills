'use strict';

const { z } = require('zod');
const fs = require('node:fs');
const path = require('node:path');
const text = z.string().trim().min(1).refine(v => !v.includes('\0'));
const id = z.string().regex(/^[A-Za-z0-9._-]+$/);
const local = text.refine(s => !/^(?:\/|[A-Za-z]:)|\\|(?:^|\/)\.\.(?:$|\/)/.test(s));
const encoding = z.enum(['utf-8','gbk','gb18030']);
const mount = text.refine(v=>v.startsWith('/') && v.endsWith('/') &&
  (v==='/' || v.slice(1,-1).split('/').every(part=>part && part!=='.' && part!=='..' && /^[\p{L}\p{N}._~-]+$/u.test(part))));
const timeout = z.number().int().positive().max(86400000);
const command = z.object({
  id, argv: z.array(z.string()).nonempty().refine(a => a[0].trim().length > 0),
  cwd: local.default('.'), timeoutMs: timeout.default(300000),
  incompleteCodes: z.array(z.number().int().min(1).max(255)).default([])
}).strict();
const commands = z.array(command).nonempty();
const route = text.refine(p => /^\/(?![\\/])/.test(p) && !/[\\\x00-\x1f]/.test(p));
const call = z.object({
  method: z.enum(['GET','POST','PUT','PATCH','DELETE']), path: route,
  afterStep:z.number().int().nonnegative().optional(), requestJson:z.unknown().optional(),
  status: z.number().int().min(200).max(599).optional(),
  json: z.unknown().optional(), abort: z.enum(['timedout','failed']).optional(),
  times: z.number().int().positive().default(1)
}).strict().refine(x => Boolean(x.status) !== Boolean(x.abort) &&
  !(x.abort && x.json !== undefined));
const step = z.union([
  z.object({click:text}).strict(),
  z.object({fill:text, value:z.string()}).strict(),
  z.object({visible:text, contains:text.optional(), enabled:z.boolean().optional()}).strict(),
  z.object({hidden:text}).strict(),
  z.object({url:route}).strict()
]);
const scenario = z.object({
  id, path:route, ready:text, steps:z.array(step).nonempty(),
  calls:z.array(call).default([]), settleMs:z.number().int().min(0).max(60000).default(200)
}).strict().refine(s => {
  const i = s.steps.findLastIndex(x => x.click || x.fill);
  return i >= 0 && s.steps.slice(i+1).some(x => x.visible || x.hidden || x.url) && s.calls.every(call=>{
    if (call.afterStep===undefined) return true;
    if (!call.afterStep) return call.method==='GET';
    const trigger = s.steps[call.afterStep-1];
    return Boolean(trigger?.click || trigger?.fill);
  });
});
const site = text.refine(x => {
  try {
    const u = new URL(x);
    return /^https?:$/.test(u.protocol) && u.origin === x;
  } catch { return false; }
});
const baseGate = {
  level: z.enum(['review','fail']).optional(), reason: text.optional()
};
const external = {commands: commands.optional()};
const shapes = {
  build: {commands},
  changes: {
    base: text.default('HEAD'), scope:z.array(local).nonempty().optional(),
    ignoreExamples:z.array(local).default([]), watch:z.array(local).default([]),
    maxFiles:z.number().int().positive().optional(),
    maxFileBytes:z.number().int().positive().safe().default(4*1024*1024),
    encoding:encoding.default('utf-8'),
    encodings:z.array(z.object({path:local,encoding}).strict()).default([]),
    skipContent:z.array(z.object({path:local.refine(p=>p.split('/').some(x=>x && x!=='.')),reason:text}).strict()).default([])
  },
  contract: {...external, openapi:local.optional(), consumers:local.optional()},
  interaction: {...external, origin:site.optional(), scenarios:z.array(scenario).nonempty().optional(),
    timeoutMs:timeout.default(6000)},
  delivery: {...external, dir:local.optional(), required:z.array(local).nonempty().optional(),
    webRoot:local.optional(), basePath:mount.optional(), assetOrigins:z.array(site).default([]),
    offlinePages:z.array(z.object({
      id, path:route, ready:text, timeoutMs:timeout.default(6000),
      settleMs:z.number().int().min(0).max(60000).default(300)
    }).strict()).nonempty().optional()}
};
const names = Object.keys(shapes);
const disabled = z.object({level:z.literal('off'), reason:text}).strict();
const schema = z.object(Object.fromEntries(names.map(name => [name,
  z.union([disabled, z.object({...baseGate,...shapes[name]}).strict()]).optional()
]))).strict();

function policy(raw) {
  const p = schema.parse(raw);
  for (const [key,c] of Object.entries(p)) {
    if (c.level === 'off') continue;
    const standard = key === 'changes' ? 'review' : 'fail';
    c.level ??= standard;
    if (c.level !== standard && !c.reason) throw Error(key+' 调整级别需提供 reason');
    if (key === 'contract' && (Boolean(c.openapi) !== Boolean(c.consumers) || (!c.openapi && !c.commands)))
      throw Error('contract 需要 openapi 和 consumers，或项目契约命令');
    if (key === 'interaction' && (Boolean(c.origin) !== Boolean(c.scenarios) || (!c.origin && !c.commands)))
      throw Error('interaction 需要 origin 和 scenarios，或项目测试命令');
    if (key === 'delivery' && (Boolean(c.required || c.webRoot) !== Boolean(c.dir) ||
      (!c.dir && !c.commands) || ((c.assetOrigins.length || c.offlinePages || c.basePath) && !c.webRoot)))
      throw Error('delivery 需要 dir 配合 required 或 webRoot，或项目验收命令');
    for (const items of [c.commands,c.scenarios,c.offlinePages]) {
      if (items && new Set(items.map(x => x.id)).size !== items.length) throw Error(key+' 有重复 id');
    }
  }
  return p;
}

// 只在指定根目录内读文件。逐层检查，避免从符号链接意外读取外部文件。
function inside(root,relative) {
  const p = path.resolve(root,relative);
  const rel = path.relative(root,p);
  if (path.isAbsolute(rel) || rel.split(path.sep)[0] === '..') throw Error('路径超出检查目录');
  let cur = root;
  for (const part of rel.split(path.sep)) {
    cur = path.join(cur,part);
    if (fs.lstatSync(cur,{throwIfNoEntry:false})?.isSymbolicLink()) throw Error('路径包含符号链接');
  }
  return p;
}
module.exports = {names, policy, inside, text, id, route};
