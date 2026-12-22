'use strict';

const { z } = require('zod');
const fs = require('node:fs');
const { inside, id, route } = require('./policy.cjs');
const type = z.enum(['integer','number','boolean','string','object','array']);
const field = z.string().regex(/^(?:\$(?:\[\])?|[\w-]+(?:\[\])?)(?:\.[\w-]+(?:\[\])?)*$/);
const consumer = z.array(z.object({
  id, method:z.enum(['GET','POST','PUT','DELETE','PATCH','HEAD','OPTIONS']),
  path:route.refine(p=>!/[?#]/.test(p)), status:z.number().int().min(100).max(599),
  params:z.record(z.string().regex(/^(query|path|header|cookie)\.[\w-]+$/),type).default({}),
  body:z.record(field,type).optional(), response:z.record(field,type).optional()
}).strict()).nonempty();
// Header 名不区分大小写，查询、路径、Cookie 和 JSON 字段保留原义。
const paramKey = k=>k.startsWith('header.') ? k.toLowerCase() : k;
const own = (v,k)=>v && Object.hasOwn(v,k) ? v[k] : undefined;

module.exports = function contract(root,c,row) {
  const read = p=>JSON.parse(fs.readFileSync(inside(root,p),'utf8'));
  const spec = read(c.openapi);
  const uses = consumer.parse(read(c.consumers));
  if (!/^3\.[01]\./.test(spec.openapi) || !spec.paths || Array.isArray(spec.paths) ||
      typeof spec.paths !== 'object') return row.error('openapi','需要 OpenAPI 3.0/3.1 JSON');
  if (new Set(uses.map(x=>x.id)).size !== uses.length) return row.error('consumers','操作 id 重复');
  function resolve(node) {
    const seen = new Set();
    while (node?.$ref) {
      const ref = node.$ref;
      if (!ref.startsWith('#/') || seen.has(ref)) throw Error('ref');
      seen.add(ref);
      node = ref.slice(2).split('/').reduce((v,k)=>own(v,k.replace(/~1/g,'/').replace(/~0/g,'~')),spec);
      if (!node) throw Error('ref');
    }
    if (node && (node.oneOf || node.allOf || node.anyOf || Array.isArray(node.type))) throw Error('union');
    return node;
  }
  for (const u of uses) {
    const issue = (where,what)=>row.issue('contract',u.id+' '+where,what);
    const compare = (key,want,node,input)=>{
      const actual = resolve(node)?.type ?? (resolve(node)?.properties ? 'object' : undefined);
      if (!actual) throw Error('schema');
      if (want!==actual && !(input ? want==='integer' && actual==='number' :
          actual==='integer' && want==='number'))
        issue(key,'前端 '+want+'，后端 '+actual);
    };
    function fields(key,content,props,input) {
      if (!Object.keys(props).length) throw Error('empty');
      const schema = content?.['application/json']?.schema;
      if (!schema) return issue(key,'没有声明 application/json 结构');
      const checked = new Set();
      function required(node,prefix) {
        if (!input || checked.has(prefix)) return;
        checked.add(prefix);
        for (const k of node.required || []) {
          if (resolve(own(node.properties,k))?.readOnly) continue;
          const name = prefix+k;
          if (!Object.keys(props).some(p=>p===name || p.startsWith(name+'.') || p.startsWith(name+'[]')))
            issue(key+'.'+name,'缺少必填请求字段');
        }
      }
      const forbidden = node=>input ? node?.readOnly : node?.writeOnly;
      const root = resolve(schema);
      if (forbidden(root)) return issue(key,'根结构方向不符');
      required(root,'');
      for (const [name,want] of Object.entries(props)) {
        let node = resolve(schema), prefix = '';
        for (const part of name.split('.')) {
          const k = part.replace(/\[\]$/,'');
          if (k!=='$') node = resolve(own(node.properties,k));
          // 进入 items 前检查容器自身的方向，不能让数组下标绕过限制。
          if (!node || forbidden(node)) { node=null; break; }
          if (part.endsWith('[]')) {
            node = resolve(node.items);
            if (!node || forbidden(node)) { node=null; break; }
          }
          prefix += part+'.';
          required(node,prefix);
        }
        if (!node) issue(key+'.'+name,'字段不存在或方向不符');
        else {
          compare(key+'.'+name,want,node,input);
          if (node.type==='array' && !Object.keys(props).some(p=>p===name+'[]' || p.startsWith(name+'[].'))) {
            const item = resolve(node.items);
            const needsFields = input && item?.required?.some(k=>!resolve(own(item.properties,k))?.readOnly);
            if (needsFields) row.error(u.id+' '+name,'仅声明数组，元素必填字段未覆盖，请补充 '+name+'[].字段');
            else row.evidence.push(u.id+' · '+key+'.'+name+' 仅校验数组类型，未覆盖元素');
          }
        }
      }
    }
    try {
      const path = resolve(own(spec.paths,u.path));
      const op = path?.[u.method.toLowerCase()];
      if (!op) { issue(u.method,'找不到对应路径与方法'); continue; }
      const params = new Map();
      for (const p of [...path.parameters || [],...op.parameters || []].map(resolve))
        params.set(paramKey(p.in+'.'+p.name),p);
      const supplied = new Map();
      for (const [name,t] of Object.entries(u.params)) {
        const k = paramKey(name);
        if (supplied.has(k)) row.error(u.id,'重复的请求头 '+k);
        supplied.set(k,t);
      }
      for (const [k,p] of params)
        if ((p.required || p.in==='path') && !supplied.has(k)) issue(k,'缺少必填参数');
      for (const [k,v] of supplied) {
        if (!params.has(k)) issue(k,'服务端未声明参数');
        else compare(k,v,params.get(k).schema,true);
      }
      const req = resolve(op.requestBody);
      if (u.body) fields('body',req?.content,u.body,true);
      else if (req?.required) issue('body','缺少请求体');
      const res = resolve(op.responses?.[u.status] || op.responses?.[String(u.status)[0]+'XX']);
      if (!res) issue(String(u.status),'未声明该响应状态码');
      else if (u.response) fields('response',res.content,u.response,false);
      row.evidence.push(u.id+' · 已比对参数 '+Object.keys(u.params).length+' 项，请求字段 '+
        Object.keys(u.body || {}).length+' 项，响应字段 '+Object.keys(u.response || {}).length+' 项');
    } catch {
      row.error(u.id,'无法解析契约的引用、组合类型或字段，请改用项目契约测试');
    }
  }
};
