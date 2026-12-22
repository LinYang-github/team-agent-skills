'use strict';

const fs = require('node:fs');
const path = require('node:path');
const { Parser } = require('htmlparser2');
const postcss = require('postcss');
const { inside } = require('./policy.cjs');

function nonempty(file) {
  const stat = fs.statSync(file,{throwIfNoEntry:false});
  return Boolean(stat?.isFile() && stat.size);
}

// 只将配置的挂载目录映射到制品根，保留目录边界，禁止解码后越界。
function relativeAsset(url,basePath) {
  const pathname = decodeURIComponent(url.pathname);
  if (!pathname.startsWith(basePath)) return null;
  return pathname.slice(basePath.length);
}

function scan(web,c,row) {
  const mount = c.basePath || '/';
  const root = 'https://artifact.invalid';
  let files = 0, refs = 0;
  function visit(dir) {
    for (const item of fs.readdirSync(dir,{withFileTypes:true})) {
      const file = path.join(dir,item.name);
      const rel = path.relative(web,file).split(path.sep).join('/');
      if (item.isSymbolicLink()) { row.error(rel,'未检查符号链接'); continue; }
      if (item.isDirectory()) { visit(file); continue; }
      if (!item.isFile() || !/\.(?:html?|css)$/i.test(item.name)) continue;
      files++;
      const content = fs.readFileSync(file,'utf8');
      if (content.includes('\uFFFD')) { row.error(rel,'请提供 UTF-8 产物'); continue; }
      const entry = new URL(mount+rel.split('/').map(encodeURIComponent).join('/'),root);
      let base = entry;
      const check = value=>{
        if (!value || /^\s*(?:data:|#|blob:)/i.test(value)) return;
        refs++;
        const url = new URL(value,base);
        if (url.origin!==root || /^(?:https?:)?\/\//i.test(value.trim())) {
          if (!c.assetOrigins.includes(url.origin)) row.issue('remote-asset',rel,'引用未批准的外部资源 '+url.origin);
          return;
        }
        const dest = relativeAsset(url,mount);
        if (dest===null) return row.issue('missing-asset',rel,'引用超出部署路径 '+mount);
        if (!nonempty(inside(web,dest))) row.issue('missing-asset',rel,'本地资源缺失或为空 '+dest);
      };
      function css(source) {
        const ast = postcss.parse(source);
        const urls = s=>{
          for (const m of s.matchAll(/url\(\s*(?:"([^"]*)"|'([^']*)'|([^)'"]+))\s*\)/gi))
            check((m[1] ?? m[2] ?? m[3]).trim());
        };
        ast.walkDecls(d=>urls(d.value));
        ast.walkAtRules('import',r=>{
          const quoted = r.params.match(/^["']([^"']+)["']/);
          if (quoted) check(quoted[1]); else urls(r.params);
        });
      }
      if (/\.css$/i.test(file)) { css(content); continue; }
      let style;
      const parser = new Parser({
        onopentag(name,a) {
          if (name==='base' && a.href) {
            base=new URL(a.href,entry);
            if (base.origin!==root && !c.assetOrigins.includes(base.origin))
              row.issue('remote-asset',rel,'外部 base 未批准');
          }
          if (name==='style') style='';
          if (a.style) css('x{'+a.style+'}');
          if (['script','img','video','audio','source','embed','track','input'].includes(name)) check(a.src);
          if (name==='video') check(a.poster);
          if (name==='link' && /\b(stylesheet|icon|preload|modulepreload|preconnect|dns-prefetch)\b/i.test(a.rel))
            check(a.href);
          if (name==='image' || name==='use') check(a.href || a['xlink:href']);
          if (a.srcset && !a.srcset.includes('data:'))
            for (const src of a.srcset.split(',')) check(src.trim().split(/\s+/)[0]);
        },
        ontext(s) { if (style!==undefined) style+=s; },
        onclosetag(name) { if (name==='style') { css(style); style=undefined; } }
      });
      parser.end(content);
    }
  }
  visit(web);
  if (!files) row.error('webRoot','未找到可检查的 HTML 或 CSS');
  row.evidence.push('扫描 '+files+' 个 HTML/CSS 文件，检查 '+refs+' 处资源引用');
}

// 测试编译后的静态站点。浏览器只能从交付目录取资源，不启动真实服务。
async function offline(web,pages,row,mount) {
  const { chromium } = require('playwright');
  const { setTimeout: delay } = require('node:timers/promises');
  const browser = await chromium.launch({executablePath:process.env.UI_GATE_CHROMIUM || undefined});
  const origin = 'https://artifact.invalid';
  try {
    for (const p of pages) {
      const ctx = await browser.newContext({serviceWorkers:'block',offline:true});
      try {
        ctx.setDefaultTimeout(p.timeoutMs);
        await ctx.routeWebSocket('**/*',socket=>{
          row.issue('offline-network',p.id,'离线页面尝试连接 WebSocket');
          return socket.close();
        });
        await ctx.route('**/*',async route=>{
          const request = route.request();
          const url = new URL(request.url());
          if (url.origin!==origin || request.method()!=='GET') {
            row.issue('offline-network',p.id,'存在非本地静态请求 '+request.resourceType());
            return route.abort();
          }
          try {
            const relative = relativeAsset(url,mount);
            if (relative===null) {
              row.issue('offline-missing',p.id,'请求超出部署路径 '+mount);
              return route.abort();
            }
            const file = relative+(url.pathname.endsWith('/') ? 'index.html' : '');
            const target = inside(web,file);
            if (!nonempty(target)) {
              row.issue('offline-missing',p.id,'离线运行缺少 '+file);
              return route.abort();
            }
            await route.fulfill({path:target});
          } catch {
            row.error(p.id,'离线资源无法安全读取');
            await route.abort().catch(()=>{});
          }
        });
        const page = await ctx.newPage();
        page.on('pageerror',()=>row.issue('offline-script',p.id,'脚本异常'));
        await page.goto(new URL(p.path,origin).href);
        await page.locator(p.ready).waitFor({state:'visible'});
        await delay(p.settleMs);
        if (page.url()!==new URL(p.path,origin).href || !await page.locator(p.ready).isVisible())
          row.issue('offline-ready',p.id,'离线页面跳转或就绪标志消失');
        else row.evidence.push(p.id+' · 离线页面达到指定就绪状态');
      } catch (e) {
        if (e.name==='TimeoutError') row.issue('offline-ready',p.id,'离线页面就绪超时');
        else row.error(p.id,'离线页面执行异常');
      } finally { await ctx.close(); }
    }
  } finally { await browser.close(); }
}

module.exports = async function delivery(root,c,row,allowRun) {
  const dist = inside(root,c.dir);
  if (!fs.statSync(dist,{throwIfNoEntry:false})?.isDirectory())
    return row.issue('missing-package',c.dir,'交付目录缺失');
  for (const file of c.required || []) {
    if (!nonempty(inside(dist,file))) row.issue('missing-file',file,'必需文件缺失或为空');
  }
  if (c.required) row.evidence.push('核对必需文件 '+c.required.length+' 项');
  if (c.webRoot) {
    const web=inside(dist,c.webRoot);
    scan(web,c,row);
    if (c.offlinePages) {
      if (allowRun) await offline(web,c.offlinePages,row,c.basePath || '/');
      else row.error('offlinePages','执行交付页面需显式传入 --allow-run');
    }
  }
  if (!c.commands) row.evidence.push('未运行服务安装、启动或整机断网测试');
};
