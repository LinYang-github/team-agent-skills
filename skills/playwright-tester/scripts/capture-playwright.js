#!/usr/bin/env node

const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const { spawn } = require('node:child_process');

const SOURCE_EXTENSIONS = new Set(['.js', '.jsx', '.ts', '.tsx', '.vue']);
const IGNORED_DIRS = new Set(['.git', 'node_modules', 'dist', 'build', 'coverage', 'playwright-tester-create', 'test-results']);
const RISKY_WORDS = /重启|关机|作废|强制|授权|冻结|解锁|reset|restart|shutdown|grant|发布|审批|支付|停用|启用|重置|执行|运行|发送|启动|确认|approve|reset|run|publish|send|pay|disable|enable|删除|移除|撤销|清空|退出|注销|登出|新建|创建|保存|确定|提交|导入|导出|delete|remove|revoke|logout|sign.?out|create|save|submit|import|export/i;

function fail(message) {
  console.error(message);
  process.exit(1);
}

function readText(file) {
  try {
    return fs.readFileSync(file, 'utf8');
  } catch {
    return '';
  }
}

function parseArgs(argv) {
  const args = {
    projectDir: null,
    baseUrl: null,
    routes: [],
    storageState: null,
    allowActions: [],
    expectedNavigation: new Map(),
    startCommand: null,
    headed: false,
    allowDestructive: false,
    maxActions: 40,
    waitMs: 500,
    screenshots: false,
    outputDir: null,
    browser: null,
  };
  for (let index = 0; index < argv.length; index += 1) {
    const value = argv[index];
    if (value === '--project-dir') args.projectDir = argv[++index];
    else if (value === '--base-url') args.baseUrl = argv[++index];
    else if (value === '--route') args.routes.push(argv[++index]);
    else if (value === '--storage-state') args.storageState = argv[++index];
    else if (value === '--allow-action') args.allowActions.push(argv[++index]);
    else if (value === '--expect-navigation') {
      const match = /^([/][^?#=\\]*)=([45]\d\d)$/.exec(argv[++index] || '');
      if (!match || match[1].startsWith('//') || args.expectedNavigation.has(match[1]))
        fail('--expect-navigation 需指定唯一的同源 /路径=4xx 或 /路径=5xx');
      args.expectedNavigation.set(match[1],Number(match[2]));
    }
    else if (value === '--start-command') args.startCommand = argv[++index];
    else if (value === '--headed') args.headed = true;
    else if (value === '--allow-destructive') args.allowDestructive = true;
    else if (value === '--max-actions') args.maxActions = Number(argv[++index]);
    else if (value === '--wait-ms') args.waitMs = Number(argv[++index]);
    else if (value === '--screenshots') args.screenshots = true;
    else if (value === '--output-dir') args.outputDir = argv[++index];
    else if (value === '--browser') args.browser = argv[++index];
    else if (value === '--help' || value === '-h') args.help = true;
    else fail('不支持该参数，请使用 --help。登录请使用 --storage-state。');
  }
  return args;
}

function printHelp() {
  console.log(`用法:
  node scripts/capture-playwright.js --project-dir <前端工程> [选项]

说明:
  按源码发现的静态路由访问真实页面，记录可安全点击的控件并生成版本化 spec。

选项:
  --base-url <URL>          覆盖 Playwright 配置中的 baseURL
  --route <路径>            只捕获指定路由，可重复；默认按源码路由顺序
  --storage-state <文件>    使用已有登录状态
  --allow-action <名称>     额外允许的精确控件名称，需指定单一路由
  --expect-navigation <值>  仅对指定目标路径预期错误状态，如 /denied=403，需指定单一路由
  --start-command <命令>    启动本次服务，结束后只停止该进程
  --headed                  使用有头浏览器
  --allow-destructive       授权指定高风险点击，仍禁止业务写请求
  --max-actions <数量>      每个路由最多捕获的操作数，默认 40
  --wait-ms <毫秒>          点击后等待页面稳定，默认 500
  --screenshots             保存路由和点击后的截图
  --browser <类型>          chromium、firefox 或 webkit，默认 chromium
  --output-dir <目录>       指定输出目录
`);
}

function timestamp() {
  const now = new Date();
  const pad = value => String(value).padStart(2, '0');
  return `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}`;
}

function listSourceFiles(root) {
  const result = [];
  function walk(directory) {
    for (const entry of fs.readdirSync(directory, { withFileTypes: true })) {
      if (entry.name.startsWith('.') || IGNORED_DIRS.has(entry.name)) continue;
      const absolute = path.join(directory, entry.name);
      if (entry.isDirectory()) walk(absolute);
      else if (SOURCE_EXTENSIONS.has(path.extname(entry.name).toLowerCase())) result.push(absolute);
    }
  }
  walk(root);
  return result.sort();
}

function matchingEnd(text, start, open, close) {
  let depth = 0;
  let quote = null;
  let escaped = false;
  for (let index = start; index < text.length; index += 1) {
    const char = text[index];
    const next = text[index + 1];
    if (quote) {
      if (escaped) escaped = false;
      else if (char === '\\') escaped = true;
      else if (char === quote) quote = null;
      continue;
    }
    if (char === '"' || char === "'" || char === '`') {
      quote = char;
      continue;
    }
    if (char === '/' && next === '/') {
      const newline = text.indexOf('\n', index + 2);
      index = newline === -1 ? text.length : newline;
      continue;
    }
    if (char === '/' && next === '*') {
      const end = text.indexOf('*/', index + 2);
      index = end === -1 ? text.length : end + 1;
      continue;
    }
    if (char === open) depth += 1;
    else if (char === close) {
      depth -= 1;
      if (depth === 0) return index;
    }
  }
  return -1;
}

function propertyText(objectText, name) {
  const match = new RegExp(`(?:^|[,\\n])\\s*${name}\\s*:\\s*`, 'm').exec(objectText);
  if (!match) return null;
  const start = match.index + match[0].length;
  let end = start;
  let quote = null;
  let brace = 0;
  let bracket = 0;
  let paren = 0;
  for (; end < objectText.length; end += 1) {
    const char = objectText[end];
    if (quote) {
      if (char === quote && objectText[end - 1] !== '\\') quote = null;
      continue;
    }
    if (char === '"' || char === "'" || char === '`') quote = char;
    else if (char === '{') brace += 1;
    else if (char === '}') brace -= 1;
    else if (char === '[') bracket += 1;
    else if (char === ']') bracket -= 1;
    else if (char === '(') paren += 1;
    else if (char === ')') paren -= 1;
    else if (char === ',' && brace === 0 && bracket === 0 && paren === 0) break;
  }
  return objectText.slice(start, end).trim();
}

function stringValue(value) {
  return String(value || '').match(/^["'`]([^"'`]*)["'`]/)?.[1] || null;
}

function extractObjects(arrayText) {
  const objects = [];
  for (let index = 0; index < arrayText.length;) {
    if (arrayText[index] !== '{') {
      index += 1;
      continue;
    }
    const end = matchingEnd(arrayText, index, '{', '}');
    if (end === -1) break;
    objects.push(arrayText.slice(index + 1, end));
    index = end + 1;
  }
  return objects;
}

function findRouteArrays(text) {
  const arrays = [];
  for (const pattern of [/\broutes\s*:\s*\[/g, /\b(?:const|let|var)\s+routes\s*=\s*\[/g]) {
    for (const match of text.matchAll(pattern)) {
      const start = text.indexOf('[', match.index);
      const end = matchingEnd(text, start, '[', ']');
      if (end !== -1) arrays.push(text.slice(start + 1, end));
    }
  }
  return arrays;
}

function discoverRoutes(projectDir) {
  const files = listSourceFiles(projectDir);
  const routeFile = files.find(file => /createRouter|routes\s*[:=]/.test(readText(file)));
  if (!routeFile) return { routeFile: null, routes: [], skipped: [] };
  const text = readText(routeFile);
  const routes = [];
  function visit(arrayText, parentPath = '') {
    for (const objectText of extractObjects(arrayText)) {
      const routePath = stringValue(propertyText(objectText, 'path'));
      if (!routePath) continue;
      const fullPath = routePath.startsWith('/')
        ? routePath
        : `${parentPath.replace(/\/$/, '')}/${routePath}`.replace(/\/+/g, '/');
      routes.push({ path: fullPath || '/', routeFile });
      const childrenValue = propertyText(objectText, 'children');
      if (childrenValue?.startsWith('[')) {
        const end = matchingEnd(childrenValue, 0, '[', ']');
        if (end !== -1) visit(childrenValue.slice(1, end), fullPath);
      }
    }
  }
  for (const array of findRouteArrays(text)) visit(array);
  const seen = new Set();
  const unique = routes.filter(route => {
    if (seen.has(route.path)) return false;
    seen.add(route.path);
    return true;
  });
  return {
    routeFile,
    routes: unique.filter(route => !route.path.includes(':') && !route.path.includes('*')),
    skipped: unique.filter(route => route.path.includes(':') || route.path.includes('*')),
  };
}

function readPlaywrightConfig(projectDir) {
  const candidates = ['playwright.config.ts', 'playwright.config.js', 'playwright.config.mjs', 'playwright.config.cjs'];
  const configFile = candidates.map(name => path.join(projectDir, name)).find(fs.existsSync) || null;
  const text = configFile ? readText(configFile) : '';
  const baseUrl = text.match(/(?:baseURL\s*[:=]|const\s+baseURL\s*=)\s*["']([^"']+)["']/)?.[1] || null;
  const channel = text.match(/channel\s*:\s*["']([^"']+)["']/)?.[1] || null;
  const executablePath = text.match(/executablePath\s*:\s*["']([^"']+)["']/)?.[1] || null;
  const hasWebServer = /\bwebServer\s*:/.test(text);
  return { configFile, baseUrl, channel, executablePath, hasWebServer };
}

function safeName(value) {
  return String(value || 'element').replace(/\s+/g, ' ').trim().slice(0, 80) || 'element';
}

function normalizePath(urlValue) {
  try {
    return new URL(urlValue).pathname;
  } catch {
    return urlValue;
  }
}

// 保持函数自包含，捕获和生成的测试共用同一套拦截规则。
async function readOnly(context, baseURL, blocked) {
  if (!baseURL) throw Error('缺少 baseURL');
  const origin = new URL(baseURL).origin;
  await context.routeWebSocket('**/*', socket => {
    blocked.push('WebSocket');
    return socket.close();
  });
  await context.route('**/*', async route => {
    const request = route.request();
    if (new URL(request.url()).origin !== origin || !['GET','HEAD'].includes(request.method())) {
      blocked.push(request.method());
      return route.abort();
    }
    try {
      const response = await route.fetch({ maxRedirects: 0 });
      if (response.status() >= 300 && response.status() < 400 && response.status() !== 304) {
        blocked.push('redirect');
        return route.abort();
      }
      await route.fulfill({ response });
    } catch {
      blocked.push('resource');
      await route.abort().catch(() => {});
    }
  });
}

async function collectActions(page, options, skipped) {
  const raw = await page.locator('button, a[href], [role="button"], [role="link"], input[type="button"], input[type="submit"]')
    .evaluateAll(elements => elements.map((element, index) => {
      const style = getComputedStyle(element);
      const rect = element.getBoundingClientRect();
      const visible = style.visibility !== 'hidden' && style.display !== 'none' && rect.width > 0 && rect.height > 0;
      const tag = element.tagName.toLowerCase();
      const role = element.getAttribute('role') || (tag === 'a' ? 'link' : 'button');
      const name = element.getAttribute('aria-label') || element.getAttribute('title') || element.innerText?.trim() || element.value || element.getAttribute('href') || '';
      const className = [...element.classList].filter(Boolean).join('.');
      return {
        index,
        submit: element.type === 'submit' && Boolean(element.form),
        href: tag === 'a' ? element.href : null,
        visible,
        disabled: element.hasAttribute('disabled') || element.getAttribute('aria-disabled') === 'true',
        role,
        name,
        testId: element.getAttribute('data-testid'),
        id: element.id || null,
        css: className ? `.${className}` : null,
      };
    }));
  const seen = new Set();
  return raw.filter(item => {
    if (!item.visible || item.disabled || !item.name) return false;
    const key = `${item.role}|${item.name}|${item.testId || ''}|${item.id || ''}`;
    if (seen.has(key)) return false;
    seen.add(key);
    item.risky = item.submit || RISKY_WORDS.test(item.name) || (item.href ? RISKY_WORDS.test(new URL(item.href).pathname) : false);
    const approved = options.allowActions.includes(item.name);
    const standard = /^(?:查看|详情|查看详情|预览|展开|收起|帮助|下一页|上一页|view|details|preview|expand|collapse|help|next|previous)$/i.test(item.name);
    let reason;
    if (!['button','link'].includes(item.role)) reason = '非标准角色';
    else if (item.href && new URL(item.href).origin !== new URL(options.baseUrl).origin) reason = '非同源链接';
    else if (item.risky && !(approved && options.allowDestructive)) reason = '高风险操作';
    else if (!approved && !standard) reason = '未列入只读操作';
    if (reason) skipped.push({ name:safeName(item.name), reason });
    return !reason;
  });
}

function loadPlaywright(projectDir) {
  try {
    return createRequire(path.join(projectDir, 'package.json'))('playwright');
  } catch {
    try {
      return createRequire(path.join(projectDir, 'package.json'))('@playwright/test');
    } catch {
      fail('目标工程未发现本地 playwright 或 @playwright/test 依赖，请先安装项目依赖。');
    }
  }
}

function waitForServer(baseUrl, timeoutMs = 30000) {
  const started = Date.now();
  return new Promise((resolve, reject) => {
    const poll = async () => {
      try {
        const response = await fetch(baseUrl, {redirect:'manual'});
        if (response.status < 500) return resolve();
      } catch {}
      if (Date.now() - started >= timeoutMs) return reject(new Error(`服务未在 ${timeoutMs}ms 内可访问: ${baseUrl}`));
      setTimeout(poll, 500);
    };
    poll();
  });
}

function sourceLanguage(projectDir) {
  return fs.existsSync(path.join(projectDir, 'playwright.config.ts')) || fs.existsSync(path.join(projectDir, 'tsconfig.json')) ? 'ts' : 'js';
}

function writeSpec(route, capture, outputDir, language) {
  const title = `捕获 ${route.path}`;
  const lines = language === 'ts'
    ? ["import { test, expect } from '@playwright/test';", '', `const route = ${JSON.stringify(route.path)};`, '', `test.describe(${JSON.stringify(title)}, () => {`]
    : [`const { test, expect } = require('@playwright/test');`, '', `const route = ${JSON.stringify(route.path)};`, '', `test.describe(${JSON.stringify(title)}, () => {`];
  const guard = language === 'ts' ? readOnly.toString()
    .replace('context, baseURL, blocked)', "context: import('@playwright/test').BrowserContext, baseURL: string | undefined, blocked: string[])")
    : readOnly.toString();
  lines.splice(2, 0, guard, "test.use({ serviceWorkers: 'block', acceptDownloads: false });");
  function begin(name) {
    lines.push('  test('+JSON.stringify(name)+', async ({ page, baseURL }) => {',
      language === 'ts' ? '    const blocked: string[] = [];' : '    const blocked = [];',
      '    await readOnly(page.context(), baseURL, blocked);',
      '    const response = await page.goto(route);',
      '    expect(response?.ok()).toBe(true);',
      '    await expect(page).toHaveURL(url => url.pathname === route);');
  }
  function end() { lines.push('    expect(blocked).toEqual([]);', '  });', ''); }
  begin('访问'+route.path);
  end();
  for (const [index, action] of capture.actions.entries()) {
    if (action.risky || !action.changed) continue;
    begin('点击'+action.name+' ('+(index+1)+')');
    if (action.dialogVisible) lines.push("    await expect(page.getByRole('dialog').first()).toBeHidden();");
    lines.push(language==='ts' ? "    const documents: Array<{path:string,status:number}> = [];" : "    const documents = [];",
      "    page.on('response', res => {",
      "      if (res.request().isNavigationRequest() && res.request().frame() === page.mainFrame())",
      "        documents.push({path:new URL(res.url()).pathname, status:res.status()});",
      "    });");
    lines.push('    await page.getByRole('+JSON.stringify(action.target.role)+', { name: '+JSON.stringify(action.name)+', exact: true }).click();');
    if (action.observedPath !== capture.initialPath)
      lines.push('    await expect(page).toHaveURL(url => url.pathname === '+JSON.stringify(action.observedPath)+');');
    if (action.dialogVisible) lines.push("    await expect(page.getByRole('dialog').first()).toBeVisible();");
    if (action.navigationStatus>=400) {
      const expected = JSON.stringify({path:action.observedPath,status:action.navigationStatus});
      lines.push('    expect(documents.at(-1)).toEqual('+expected+');',
        '    expect(documents.slice(0,-1).every(d => d.status < 400)).toBe(true);');
    } else {
      // 普通导航允许成功状态之间变化，仅负向用例锁定具体状态码。
      if (action.navigationStatus!==undefined)
        lines.push('    expect(documents.length).toBeGreaterThan(0);');
      lines.push('    expect(documents.every(d => d.status < 400)).toBe(true);');
    }
    end();
  }
  lines.push('});', '');
  const fileName = `${String(route.index).padStart(3, '0')}-${route.path === '/' ? 'root' : route.path.slice(1).replace(/[^\p{L}\p{N}_-]+/gu, '-').replace(/^-+|-+$/g, '') || 'page'}.spec.${language}`;
  const file = path.join(outputDir, fileName);
  fs.writeFileSync(file, lines.join('\n'), 'utf8');
  return fileName;
}

async function captureRoute(browser, route, options, outputDir) {
  const result = { path: route.path, initialPath: null, observedPath: null, actions: [], skipped_actions: [], errors: [] };
  async function visit(action) {
    const context = await browser.newContext({ baseURL:options.baseUrl, storageState:options.storageState || undefined,
      serviceWorkers:'block', acceptDownloads:false });
    const blocked = [];
    try {
      await readOnly(context, options.baseUrl, blocked);
      const page = await context.newPage();
      page.on('pageerror', () => blocked.push('pageerror'));
      const response = await page.goto(route.path, {waitUntil:'domcontentloaded',timeout:30000});
      await page.waitForTimeout(options.waitMs);
      if (!response?.ok() || normalizePath(page.url()) !== route.path || blocked.length) throw Error();
      if (!action) {
        const actions = await collectActions(page,options,result.skipped_actions);
        result.initialPath = result.observedPath = normalizePath(page.url());
        if (options.screenshots) await page.screenshot({path:path.join(outputDir,'route-'+route.index+'-initial.png'),fullPage:true});
        return actions;
      }
      const dialogs = page.getByRole('dialog').first();
      const before = await dialogs.isVisible();
      const fresh = await collectActions(page,options,[]);
      if (fresh.filter(x=>x.name===action.name && x.role===action.role && x.risky===action.risky).length!==1) throw Error();
      const locator = page.getByRole(action.role,{name:action.name,exact:true});
      if (await locator.count() !== 1) throw Error();
      // SPA 内部切换不会产生 document 响应，不能把 URL 变化当作 HTTP 成功。
      const documents = [];
      page.on('response', response=>{
        const request = response.request();
        if (request.isNavigationRequest() && request.frame()===page.mainFrame())
          documents.push({path:normalizePath(response.url()),status:response.status()});
      });
      await locator.click({timeout:10000});
      await page.waitForTimeout(options.waitMs);
      if (blocked.length) throw Error();
      const observedPath = normalizePath(page.url());
      const expected = options.expectedNavigation?.get(observedPath);
      const final = documents.at(-1);
      if (documents.some(doc=>doc.status>=400 && (doc!==final || doc.status!==expected || doc.path!==observedPath)) ||
          (expected!==undefined && (final?.path!==observedPath || final.status!==expected))) {
        result.errors.push({action:action.name,message:'主文档状态不符合预期',
          expected:expected ?? '成功',actual:final?.status ?? '无文档响应'});
        return [];
      }
      const dialogVisible = !before && await dialogs.isVisible();
      const changed = observedPath !== result.initialPath || dialogVisible;
      result.actions.push({name:action.name,risky:action.risky,target:{role:action.role,name:action.name},
        observedPath,dialogVisible,changed,navigationStatus:final?.status});
      if (!changed || action.risky) result.skipped_actions.push({name:action.name,reason:action.risky?'高风险不生成回放':'未观察到新弹窗或路径变化'});
      if (options.screenshots) await page.screenshot({path:path.join(outputDir,'route-'+route.index+'-action-'+result.actions.length+'.png'),fullPage:true});
    } catch {
      result.errors.push({action:action?.name,message:blocked.length?'已拦截请求或页面异常':'页面或控件未能核实',blocked});
      return [];
    } finally { await context.close(); }
  }
  const actions = await visit();
  for (const action of actions.slice(0,options.maxActions)) await visit(action);
  if (actions.length>options.maxActions) result.skipped_actions.push({reason:'超过 max-actions',count:actions.length-options.maxActions});
  return result;
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  if (args.help) return printHelp();
  if (!args.projectDir) fail('请使用 --project-dir 指定前端工程。');
  const projectDir = path.resolve(args.projectDir);
  if (!fs.existsSync(projectDir) || !fs.statSync(projectDir).isDirectory()) fail(`工程目录不存在: ${projectDir}`);
  if (!Number.isInteger(args.maxActions) || args.maxActions < 1) fail('--max-actions 必须是正整数。');
  const outputDir = path.resolve(args.outputDir || path.join(projectDir, 'tests', 'playwright-tester-create', timestamp()));
  const config = readPlaywrightConfig(projectDir);
  const baseUrl = args.baseUrl || config.baseUrl;
  if (!baseUrl) fail('未找到 baseURL，请通过 --base-url 指定业务系统地址。');
  const base = new URL(baseUrl);
  if (!/^https?:$/.test(base.protocol) || base.username || base.password || base.search || base.hash) fail('baseURL 需为无凭据的 HTTP(S) 地址');
  if ((args.allowActions.length && args.routes.length!==1) || (args.allowDestructive && !args.allowActions.length))
    fail('额外点击需指定一个 --route 和具体 --allow-action');
  if (args.expectedNavigation.size && args.routes.length!==1) fail('预期错误页需限定单一 --route');
  const discovery = discoverRoutes(projectDir);
  const routes = args.routes.length
    ? args.routes.map(routePath => ({ path: routePath, routeFile: discovery.routeFile }))
    : discovery.routes;
  if (!routes.length) fail('未发现可访问的静态路由。');
  if (routes.some(r => !r.path || new URL(r.path,base).origin!==base.origin || new URL(r.path,base).pathname!==r.path))
    fail('仅支持同源静态路径，请用 --route 指定具体页面');
  routes.forEach((route, index) => { route.index = index + 1; });
  fs.mkdirSync(path.dirname(outputDir), {recursive:true});
  if (fs.existsSync(outputDir) && fs.readdirSync(outputDir).length) fail('输出目录非空，请换用新目录。');
  fs.mkdirSync(outputDir, {recursive:true,mode:0o700});
  let server = null, browser;
  const warnings = [];
  if (config.executablePath && !fs.existsSync(config.executablePath)) warnings.push(`Playwright executablePath 不存在，已忽略: ${config.executablePath}`);
  if (config.hasWebServer && !args.startCommand) warnings.push('检测到 webServer 配置；capture 不自动执行配置中的命令，请确认服务已运行或传入 --start-command。');
  try {
    if (args.startCommand) {
      server = spawn(args.startCommand, { cwd: projectDir, shell: true, stdio: 'inherit' });
      await waitForServer(baseUrl);
    } else {
      await waitForServer(baseUrl, 5000).catch(error => { throw new Error(`${error.message}；请先启动服务或传入 --start-command。`); });
    }
    const playwright = loadPlaywright(projectDir);
    const browserType = playwright[args.browser || 'chromium'];
    if (!browserType) fail(`不支持的浏览器类型: ${args.browser}`);
    const launchOptions = { headless: !args.headed };
    const browserName = args.browser || 'chromium';
    if (browserName === 'chromium' && fs.existsSync(config.executablePath || '')) launchOptions.executablePath = config.executablePath;
    else if (browserName === 'chromium' && config.channel) launchOptions.channel = config.channel;
    browser = await browserType.launch(launchOptions);
    const captures = [];
    for (const route of routes) {
      const capture = await captureRoute(browser, route, {
        ...args,
        baseUrl,
        storageState: (args.storageState ? path.resolve(projectDir, args.storageState) : null),
      }, outputDir);
      captures.push(capture);
    }
    for (const [target,status] of args.expectedNavigation) {
      if (!captures.some(c=>c.actions.some(a=>a.observedPath===target && a.navigationStatus===status)))
        captures[0].errors.push({message:'预期错误页面未被验证',target,status});
    }
    const language = sourceLanguage(projectDir);
    const generated = [];
    for (const [index, capture] of captures.entries()) {
      if (capture.actions.length || capture.observedPath) generated.push(writeSpec({ ...routes[index], index: index + 1 }, capture, outputDir, language));
    }
    const report = {
      generated_at: new Date().toISOString(),
      project_dir: projectDir,
      base_url: baseUrl,
      route_file: discovery.routeFile,
      route_order: routes.map(route => route.path),
      skipped_dynamic_routes: discovery.skipped,
      warnings,
      safe_mode: !args.allowDestructive,
      allowed_actions: args.allowActions,
      generated_files: generated,
      captures,
    };
    if (captures.some(c=>c.errors.length)) process.exitCode = 2;
    fs.writeFileSync(path.join(outputDir, 'capture-report.json'), `${JSON.stringify(report, null, 2)}\n`, 'utf8');
    console.log(JSON.stringify({ output_dir: outputDir, generated, warnings, skipped_dynamic_routes: discovery.skipped }, null, 2));
  } finally {
    await browser?.close().catch(() => {});
    if (server && !server.killed) server.kill('SIGTERM');
  }
}

module.exports = {captureRoute, writeSpec};
if (require.main === module) main().catch(error => fail(error.message));
