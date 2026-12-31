#!/usr/bin/env node
'use strict';

const fs = require('node:fs');
const path = require('node:path');
const { parseArgs } = require('node:util');

function recorder(config, report) {
  const { reviewRules } = require('./config.cjs');
  report.policy = {
    rules: config.rules, reviewRules, exceptions: config.exceptions.map(e => ({...e, used: 0})),
    sources: config.sources, tokenFiles: config.tokenFiles, assetOrigins: config.assetOrigins,
    apiOrigins: config.apiOrigins, forbiddenTags: config.forbiddenTags,
    spacing: config.spacing, radii: config.radii, heights: config.heights, minFont: config.minFont
  };
  return (rule, target, message, meta = {}, level) => {
    const item = {rule, target, message, ...meta};
    const setting = config.rules[rule];
    item.level = level || (reviewRules.includes(rule) ? 'review' : 'fail');
    if (item.level !== 'error') {
      // axe 无法判定和复杂背景不能按确定性违规处理。
      const uncertain = level === 'review' && !reviewRules.includes(rule);
      if (setting && !uncertain) {
        item.level = setting.level;
        item.reason = setting.reason;
      }
      const exception = report.policy.exceptions.find(e =>
        e.rule === rule && e.target === target && (!e.caseId || e.caseId === meta.case) && e.used < e.count);
      if (exception) {
        exception.used++;
        item.level = 'excepted';
        item.reason = exception.reason;
      }
    }
    report.findings.push(item);
  };
}

function markdown(report) {
  const escape = str => String(str).replace(/[\r\n]+/g, ' ').replace(/[\\<>[\]_*|!]/g, '\\$&');
  const rows = [
    '# UI/UX 质量门禁', '',
    '**' + report.status + '** · 源文件 ' + report.files + ' · 页面组合 ' +
      report.cases.filter(c => c.step === '完成').length + '/' + report.planned, '',
    '阻断 ' + report.counts.fail + ' · 执行异常 ' + report.counts.error +
      ' · 待复核 ' + report.counts.review + ' · 例外 ' + report.counts.excepted, '',
    '范围：' + escape(report.scope), '',
    '## 问题与例外', ''
  ];
  for (const f of report.findings) {
    const where = [f.case, f.target, f.line && '行 ' + f.line].filter(Boolean).join(' · ');
    rows.push('- **' + f.level + '** ' + escape(f.rule + ' · ' + where + ' · ' + f.message) +
      (f.reason ? '（' + escape(f.reason) + '）' : ''));
  }
  if (!report.findings.length) rows.push('已执行的规则未发现问题。');
  if (report.policy) {
    for (const [rule, setting] of Object.entries(report.policy.rules))
      rows.push('- 项目策略 ' + rule + ' → ' + setting.level + '，' + escape(setting.reason));
    for (const e of report.policy.exceptions.filter(e => !e.used))
      rows.push('- 未命中例外，请核对适用范围 ' + e.rule + ' · ' + escape(e.target));
  }
  if (report.cases.length) {
    rows.push('', '## 页面覆盖', '');
    for (const p of report.plan) rows.push('- ' + p.id + ' · 关键操作 ' + p.actions +
      ' · 非文本对比度指定项 ' + p.contrast + ' · 截图遮罩 ' + p.masks +
      (p.fullHeight ? ' · 固定工作台' : ' · 允许页面纵向滚动'));
    rows.push('', '## 截图审查（待执行）', '',
      '按页面任务核对主次操作、信息层级、长文本、主题及间距。对照不同窗口检查遮挡、截断与滚动。',
      '逐项记录截图、位置、影响和建议。画布、复杂背景和未走到的交互需单独验证。', '');
    for (const c of report.cases) {
      rows.push('- ' + (c.image ? '[' + c.id + '](' + c.image + ')' : c.id)
        + ' · ' + c.step + (c.diffRatio === undefined ? '' : ' · 差异占比 ' + c.diffRatio.toFixed(6)));
      for (const p of c.pickers || []) rows.push('  - [展开态 ' + escape(p.selector) + '](' + p.image + ')');
    }
  }
  return rows.join('\n') + '\n';
}

async function main() {
  const { values } = parseArgs({options: {
    config: {type: 'string', default: 'ui-gate.json'}, static: {type: 'boolean'},
    output: {type: 'string'}, help: {type: 'boolean'}
  }});
  if (values.help) {
    console.log('node ui-gate.cjs [--config ui-gate.json] [--static] [--output <报告父目录>]');
    return;
  }
  const source = path.resolve(values.config);
  const root = path.dirname(source);
  const parent = values.output ? path.resolve(values.output) : path.join(root, 'test-results/ui-gate');
  fs.mkdirSync(parent, {recursive: true, mode: 0o700});
  const output = fs.mkdtempSync(path.join(parent, new Date().toISOString().replace(/[:.]/g, '-') + '-'));
  const report = {version: require('../package.json').version, files: 0, planned: 0,
    scope: '配置未验证', cases: [], findings: []};
  let step = '配置';
  try {
    const {config} = require('./config.cjs');
    const c = config(JSON.parse(fs.readFileSync(source, 'utf8')), values.static);
    const record = recorder(c, report);
    report.scope = '仅检查静态源码，浏览器与视觉未验证';
    if (!values.static) {
      report.planned = c.pages.length * c.themes.length * c.viewports.length;
      report.scope = c.themes.join('、') + ' · ' + c.viewports.map(v => v.width + '×' + v.height).join('、')
        + (c.scopeReason ? '。范围例外 ' + c.scopeReason : '')
        + (c.baseline ? '。已配置截图基线' : '。未启用截图基线对比')
        + '。未配置的页面、操作和非文本颜色对不在检查范围。';
      report.plan = c.pages.map(p => ({id: p.id, actions: p.actions.length, contrast: p.contrast.length,
        fullHeight: p.fullHeight, masks: p.mask.length}));
    }
    step = '静态扫描';
    report.files = require('./static.cjs').scan(root, c, record);
    if (!values.static) {
      step = '浏览器启动或运行';
      await require('./browser.cjs').browse(c, output, root, report, record);
      if (report.cases.length !== report.planned) throw Error('页面组合未覆盖');
    }
  } catch (e) {
    const reason = e.code === 'MODULE_NOT_FOUND' ? '缺少依赖，请按门禁说明安装' :
      e.code === 'ENOENT' && step === '配置' ? '找不到配置文件，请使用 --config 指定项目配置' :
      e.code || (e instanceof SyntaxError ? 'JSON 格式错误' :
        step === '配置' ? e.message : step === '静态扫描' ? '请核对源码路径和文件范围' : '请核对 Chromium、浏览器依赖与运行环境');
    report.findings.push({rule: 'execution', target: step, message: reason, level: 'error'});
  }
  report.counts = Object.fromEntries(['fail', 'error', 'review', 'excepted'].map(level =>
    [level, report.findings.filter(f => f.level === level).length]));
  const code = report.counts.error ? 2 : report.counts.fail ? 1 : 0;
  report.status = ['已执行的硬门禁通过', '硬门禁未通过', '验证未完成'][code];
  fs.writeFileSync(path.join(output, 'report.json'), JSON.stringify(report, null, 2) + '\n');
  fs.writeFileSync(path.join(output, 'report.md'), markdown(report));
  console.log(report.status, report.counts);
  for (const f of report.findings.filter(f => ['fail', 'error'].includes(f.level)).slice(0, 10))
    console.error(f.rule, f.case || '', f.target, f.line || '', f.message);
  console.log('报告 ' + path.join(output, 'report.md'));
  process.exitCode = code;
}

main().catch(e => { console.error(e.message); process.exitCode = 2; });
