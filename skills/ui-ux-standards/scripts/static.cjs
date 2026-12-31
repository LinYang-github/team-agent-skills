'use strict';

const fs = require('node:fs');
const path = require('node:path');
const babel = require('@babel/parser');
const { Parser } = require('htmlparser2');
const scss = require('postcss-scss');

const skip = new Set(['.git', 'node_modules', 'dist', 'build', 'coverage', 'test-results']);
const source = /\.(?:vue|html?|[cm]?[jt]sx?|s?css)$/i;
const rawColor = /#[a-f\d]{3,8}\b|\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(/i;
const spacing = /^(?:gap|(?:row|column)-gap|(?:padding|margin)(?:-[\w-]+)?)$/i;

function collect(file, files) {
  const stat = fs.lstatSync(file);
  if (stat.isSymbolicLink()) return;
  if (stat.isDirectory()) {
    for (const name of fs.readdirSync(file).sort())
      if (!skip.has(name)) collect(path.join(file, name), files);
  } else if (stat.isFile() && source.test(file) && !file.endsWith('.d.ts')) files.add(file);
}

function checkFile(file, code, config, emit) {
  const tokens = config.tokenFiles.includes(file);
  const breaks = [...code.matchAll(/\n/g)].map(m => m.index);
  function lineAt(index) {
    let low = 0, high = breaks.length;
    while (low < high) {
      const mid = (low + high) >>> 1;
      if (breaks[mid] < index) low = mid + 1;
      else high = mid;
    }
    return low + 1;
  }
  const issue = (rule, line, message) => emit(rule, file, message, {line});

  function asset(url, line) {
    if (!/^(?:https?:)?\/\//i.test(url.trim())) return;
    const origin = new URL(url, config.baseURL || 'https://localhost').origin;
    if (origin !== config.baseURL && !config.assetOrigins.includes(origin))
      issue('external-asset', line, '未批准的远程资源 ' + origin);
  }

  function declaration(name, value, line) {
    for (const m of value.matchAll(/url\(\s*['"]?([^'")\s]+)/gi)) asset(m[1], line);
    if (tokens) return;
    const literal = value.replace(/url\([^)]*\)/gi, '');
    if (rawColor.test(literal)) issue('raw-color', line, name + ' 应引用颜色令牌');
    const radius = /^border(?:-[\w-]+)?-radius$/i.test(name);
    if (!radius && !spacing.test(name)) return;
    for (const match of literal.matchAll(/(?:^|[\s/])(-?\d+(?:\.\d+)?)px\b/gi)) {
      if (!(radius ? config.radii : config.spacing).includes(Math.abs(Number(match[1]))))
        issue(radius ? 'radius' : 'spacing', line, name + ' 超出设计阶梯 ' + match[1] + 'px');
    }
  }

  function style(css, start) {
    const root = scss.parse(css, {from: undefined});
    root.walkDecls(d => declaration(d.prop, d.value, start + d.source.start.line - 1));
    root.walkAtRules('import', r => {
      const m = r.params.match(/^(?:url\(\s*)?['"]?([^'"\s)]+)/i);
      if (m) asset(m[1], start + r.source.start.line - 1);
    });
  }

  function native(name, attrs, line) {
    // Only built-in elements. A component named Select is not an HTML select.
    if (Object.hasOwn(attrs, 'hidden') || !/^(select|input|button|textarea|a|label|canvas|summary|div|span)$/.test(name)) return;
    const type = String(attrs.type || '').toLowerCase();
    if (name === 'input' && type === 'hidden') return;
    if (name === 'select' || name === 'input' && /^(date|time|datetime-local|month|week|range|color)$/.test(type))
      issue('native-control', line, '请替换默认选择面板或滑块 ' + (type || name));
    if (attrs.title?.trim()) issue('native-control', line, '请用公共提示组件替代 title');
  }

  function tag(name, attrs, line) {
    native(name, attrs, line);
    name = name.toLowerCase();
    if (config.forbiddenTags.some(t => t.toLowerCase() === name))
      issue('component', line, '请替换项目禁用的组件 ' + name);
    if (attrs.style) style('el{' + attrs.style + '}', line);
    for (const key of ['src', 'poster', 'srcset', 'href', 'xlink:href', 'data']) {
      if (key === 'href' && !['link', 'image', 'use'].includes(name)) continue;
      if (key === 'data' && name !== 'object') continue;
      if (attrs[key]) {
        if (key === 'srcset') {
          for (const url of attrs[key].split(',')) asset(url.trim().split(/\s+/)[0], line);
        } else asset(attrs[key], line);
      }
    }
    for (const [key, value] of Object.entries(attrs))
      if (/^(?:@|v-on:|on(?:click|change|submit|load))/i.test(key) &&
          /(?:^|[^\w$.])(?:window\.)?(?:alert|confirm)\s*\(/.test(value))
        issue('native-dialog', line, '事件中使用了原生弹窗');
  }

  function script(js, start, jsx) {
    const ast = babel.parse(js, {sourceType: 'unambiguous', plugins: [
      'typescript', 'decorators-legacy', ...(jsx ? ['jsx'] : [])
    ]});
    function visit(node) {
      if (!node?.type) return;
      const line = start + node.loc.start.line - 1;
      if (node.type === 'CallExpression' || node.type === 'OptionalCallExpression') {
        const callee = node.callee;
        const name = callee.type === 'Identifier' ? callee.name :
          ['window', 'globalThis'].includes(callee.object?.name) &&
          (callee.computed ? callee.property?.value : callee.property?.name);
        if (['alert', 'confirm'].includes(name))
          issue('native-dialog', line, '使用了原生 ' + name);
      }
      // HTML fragments in render functions, including concatenated opening tags.
      if (node.type === 'StringLiteral' || node.type === 'TemplateElement') {
        const raw = node.type === 'StringLiteral' ? node.value : node.value.cooked;
        if (raw && /<(?:select|input|button|textarea|a|label|canvas|summary|div|span)\b/i.test(raw)) {
          const fragment = new Parser({onopentag(name, attrs) {
            native(name, attrs, line + raw.slice(0, fragment.startIndex).split('\n').length - 1);
          }});
          fragment.end(raw + '>');
        }
      }
      if (node.type === 'JSXOpeningElement') {
        const attrs = Object.create(null);
        for (const a of node.attributes) {
          if (!a.name) continue;
          const val = a.value?.expression || a.value;
          if (a.name.name === 'hidden' && (!val || val.type === 'BooleanLiteral' && val.value)) attrs.hidden = '';
          if (val?.type === 'StringLiteral') attrs[a.name.name] = val.value;
          if (a.name.name === 'style' && val?.type === 'ObjectExpression') {
            for (const p of val.properties) {
              const key = p.key?.name || p.key?.value;
              if (key && ['StringLiteral', 'NumericLiteral'].includes(p.value?.type))
                declaration(key.replace(/[A-Z]/g, c => '-' + c.toLowerCase()),
                  p.value.value + (p.value.type === 'NumericLiteral' ? 'px' : ''), line);
            }
          }
        }
        tag(js.slice(node.name.start, node.name.end), attrs, line);
      }
      for (const child of Object.values(node)) {
        if (Array.isArray(child)) child.forEach(visit);
        else if (child && typeof child.type === 'string') visit(child);
      }
    }
    visit(ast.program);
  }

  if (/\.s?css$/i.test(file)) return style(code, 1);
  if (!/\.(?:vue|html?)$/i.test(file)) return script(code, 1, /x$/i.test(file));
  let block;
  const parser = new Parser({
    onopentag(name, attrs) {
      tag(name, attrs, lineAt(parser.startIndex));
      if (name === 'style' || name === 'script')
        block = {name, attrs, start: parser.endIndex + 1};
    },
    onclosetag(name) {
      if (!block || block.name !== name) return;
      const {attrs, start} = block;
      block = null;
      const body = code.slice(start, parser.startIndex);
      if (!body.trim()) return;
      if (name === 'style') style(body, lineAt(start));
      else if (!attrs.type || /javascript|ecmascript|^module$/.test(attrs.type))
        script(body, lineAt(start), /x$/i.test(attrs.lang || ''));
    }
  }, {recognizeSelfClosing: true});
  parser.end(code);
}

function scan(root, config, emit) {
  const files = new Set();
  for (const dir of config.sources) collect(path.resolve(root, dir), files);
  if (!files.size) throw Error('未找到可检查的前端文件');
  for (const abs of files) {
    const file = path.relative(root, abs).split(path.sep).join('/');
    try { checkFile(file, fs.readFileSync(abs, 'utf8'), config, emit); }
    catch (e) {
      emit('parse', file, '源码读取或解析失败 ' + (e.code || e.name),
        {line: e.line || e.loc?.line || 1}, 'error');
    }
  }
  return files.size;
}

module.exports = { scan };
