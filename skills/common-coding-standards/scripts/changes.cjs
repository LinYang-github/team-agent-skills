'use strict';

const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const { inside } = require('./policy.cjs');

const tests = /(?:^|\/)(?:__tests__|tests?|specs?)\/|[._-](?:spec|tests?)\.[^/]+$|(?:^|\/)test_[^/]+$|Tests?\.[^/]+$/;
const controls = /(?:^|\/)(?:\.github\/workflows\/|\.githooks\/|(?:delivery-gate|quality-gates|ui-gate|tsconfig[^/]*)\.json$|(?:eslint|vitest|playwright)\.config\.|\.gitlab-ci\.yml$)/;
const signals = [
  ['placeholder',/^\s*(?:(?:\/\/|#|\/\*|\*)\s*(?:TODO\b|FIXME\b|尚未实现|待实现)|(?:throw|raise)\s+(?:new\s+)?NotImplemented\w*|(?:unimplemented|todo)!\s*\()/i],
  ['mock',/^\s*(?:(?:export|async|const|let|var|function|def|func)\s+)*(?:mock|fake|dummy|stub|simulateProgress)\w*\s*(?:[:=(]|$)/i],
  // 仅检查整行可辨认的空实现，避免把正常分支的提前返回当成占位。
  ['stub',/^\s*(?:(?:export\s+)?(?:async\s+)?(?:function\s+)?(?!(?:if|for|while|switch|catch)\b)\w+\s*\([^()]*\)\s*\{\s*(?:return\s+(?:true|false|null|0|\{\s*\}|\[\s*\]|['"](?:success|ok)['"])\s*;?\s*)?\}\s*;?|(?:async\s+)?def\s+\w+\([^)]*\):\s*pass)\s*$/i],
  ['fake-progress',/^\s*(?:window\.)?(?:setTimeout|setInterval)\s*\(.*(?:success|progress|成功|进度)/i]
];

module.exports = function changes(root,c,row) {
  function gitBytes(...args) {
    return execFileSync('git',['--no-optional-locks','--literal-pathspecs',...args],{
      cwd:root,maxBuffer:Math.max(32*1024*1024,3*c.maxFileBytes),stdio:['ignore','pipe','pipe'],timeout:30000
    });
  }
  const git = (...args)=>gitBytes(...args).toString('utf8');
  if (git('rev-parse','--show-prefix').trim()) return row.error('git','变更检查配置需放在仓库根目录');
  const base = git('rev-parse','--verify','--end-of-options',c.base+'^{commit}').trim();
  const diff = ['diff','--no-color','--no-ext-diff','--no-textconv','--no-renames'];
  const changed = git(...diff,'--name-only','-z',base,'--').split('\0').filter(Boolean);
  const untracked = new Set(git('ls-files','--others','--exclude-standard','-z').split('\0').filter(Boolean));
  const files = new Set([...changed,...[...untracked].filter(p=>!p.startsWith('test-results/delivery-gate/'))]);
  if (c.ignoreExamples.length) row.evidence.push('占位检查排除范围 '+c.ignoreExamples.join(', '));
  row.evidence.push('Git 基线 '+base+'，对比当前工作区，含未跟踪文件，共 '+files.size+' 个路径');
  if (c.maxFiles && files.size>c.maxFiles) row.issue('volume','git','变更超过 '+c.maxFiles+' 个路径');
  for (const file of files) {
    const matches = list => list.some(x=>{
      const prefix = x.replace(/^\.\//,'').replace(/\/+$/,'');
      return prefix==='.' || file===prefix || file.startsWith(prefix+'/');
    });
    if (c.scope && !matches(c.scope)) row.issue('scope',file,'超出本次任务预期目录');
    if (controls.test(file) || matches(c.watch)) row.issue('policy',file,'检查规则或关注文件有改动');
    const test = tests.test(file);
    const p = inside(root,file);
    const stat = fs.lstatSync(p,{throwIfNoEntry:false});
    if (!stat) {
      if (test) row.issue('removed-test',file,'测试文件被删除或改名，请确认覆盖仍在');
      continue;
    }
    if (!stat.isFile() || !/\.(?:[cm]?[jt]sx?|vue|svelte|py|go|rs|java|kt|cs|c|cc|cpp|h|hpp|rb|php|swift|scala)$/i.test(file)) continue;
    // 测试、策略和范围变化仍应可见，例外只针对源码内容扫描。
    const skip = c.skipContent.find(x=>matches([x.path]));
    if (skip && !test && !controls.test(file)) {
      row.evidence.push('未扫描内容 '+file+' · '+skip.reason);
      continue;
    }
    if (matches(c.ignoreExamples) && !test) continue;
    if (stat.size > c.maxFileBytes) { row.error(file,'超过 '+c.maxFileBytes+' 字节，未检查'); continue; }
    const fresh = untracked.has(file);
    const charset = c.encodings.find(x=>matches([x.path]))?.encoding || c.encoding;
    const bytes = fresh ? fs.readFileSync(p) : gitBytes(...diff,'--unified=0',base,'--',file);
    // Git 元数据含 UTF-8 文件名，旧工程只按指定编码解码实际增删行。
    let body;
    try {
      const decoder = new TextDecoder(charset,{fatal:true});
      if (bytes.includes(0)) throw Error('binary');
      if (fresh) body = decoder.decode(bytes);
      else {
        const diffText = bytes.toString('latin1');
        if (/^Binary files /m.test(diffText)) throw Error('binary');
        const first = diffText.search(/^@@ /m);
        body = first===-1 ? '' : decoder.decode(bytes.subarray(first));
      }
    } catch {
      row.error(file,'无法按 '+charset+' 读取变更，请核对编码、二进制属性或配置替代检查');
      continue;
    }
    if (charset!=='utf-8') row.evidence.push(file+' · 按 '+charset+' 读取');
    let line = 0;
    for (const raw of body.split(/\r?\n/)) {
      if (!fresh) {
        const hunk = raw.match(/^@@ -\d+(?:,\d+)? \+(\d+)/);
        if (hunk) { line=Number(hunk[1])-1; continue; }
        if (test && /^-.*\b(?:assert\w*|expect|should|verify)\s*[.(]/i.test(raw))
          row.issue('assertion',file,'移除或替换断言，请核对验证强度');
        if (!raw.startsWith('+') || raw.startsWith('+++ ')) continue;
      }
      line++;
      const s = fresh ? raw : raw.slice(1);
      const at = file+':'+line;
      if (test && /^(?:\s*(?:await\s+)?[\w.]*\.(?:skip|only)\s*\(|\s*@(?:Disabled|Ignore)\b|\s*@?pytest\.mark\.skip|\s*t\.Skip\()/.test(s))
        row.issue('test-filter',at,'新增跳过或只运行部分测试的标记');
      if (test) continue;
      for (const [rule,re] of signals) {
        if (re.test(s)) row.issue(rule,at,'疑似占位或模拟逻辑，请结合实际数据流和测试复核');
      }
    }
  }
};
