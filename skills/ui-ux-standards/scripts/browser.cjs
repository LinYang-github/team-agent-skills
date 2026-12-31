'use strict';

const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');
const axe = require('axe-core');
const { PNG } = require('pngjs');
const inspect = require('./dom.cjs');

function compare(bytes, baseline, name, root, emit) {
  const file = path.resolve(root, baseline.dir, name);
  if (!fs.existsSync(file)) return emit('baseline', name, '缺少已批准的截图基线', {}, 'error');
  const a = PNG.sync.read(fs.readFileSync(file)), b = PNG.sync.read(bytes);
  if (a.width !== b.width || a.height !== b.height)
    return emit('screenshot', name, '截图尺寸与基线不同');
  let changes = 0;
  for (let i = 0; i < a.data.length; i += 4)
    if (a.data.readUInt32BE(i) !== b.data.readUInt32BE(i)) changes++;
  const ratio = changes / (a.width * a.height);
  if (ratio > baseline.maxDiffRatio)
    emit('screenshot', name, '变化像素占比 ' + ratio.toFixed(6) + ' 超过 ' + baseline.maxDiffRatio);
  return ratio;
}

async function checkAX(page, emit, timeout) {
  await page.evaluate(axe.source);
  const results = await page.evaluate(async ms => {
    const result = await Promise.race([
      window.axe.run(document, {
        runOnly: {type: 'rule', values: ['color-contrast', 'button-name', 'link-name', 'label']},
        iframes: false, resultTypes: ['violations', 'incomplete']
      }),
      new Promise((_, reject) => setTimeout(() => reject(Error('axe timeout')), ms))
    ]);
    return ['violations', 'incomplete'].flatMap(type => result[type].flatMap(r => r.nodes.map(n => ({
      level: type === 'violations' ? 'fail' : 'review', rule: r.id,
      selector: n.target.join(' > '), ratio: n.any.find(c => c.data?.contrastRatio)?.data?.contrastRatio
    }))));
  }, timeout);
  const messages = {
    'color-contrast': '文字对比度', 'button-name': '按钮可访问名称',
    'link-name': '链接可访问名称', label: '表单标签'
  };
  for (const f of results) emit(f.rule, f.selector, messages[f.rule] +
    (f.ratio ? ' ' + f.ratio + ':1' : '') + (f.level === 'fail' ? '不达标' : '待复核'), {}, f.level);
}

// Never infer permission to click from the DOM. Only explicit, unique, read-only triggers.
async function checkPickers(page, selectors, item, output, masks, emit) {
  const triggers = page.locator('[role=combobox]:visible,[aria-haspopup=listbox]:visible');
  const allowed = await Promise.all(selectors.map(async selector => {
    const match = page.locator(selector).and(triggers);
    if (await match.count() !== 1 || !await match.isEnabled() ||
        await match.evaluate(el => el.matches('select,button[type=submit],a[href]') ||
          el instanceof HTMLButtonElement && el.form && el.type === 'submit')) {
      emit('picker-evidence', selector, '未找到唯一可用的只读选择器');
      return null;
    }
    return match;
  }));
  for (const trigger of await triggers.all()) {
    if (!await trigger.isEnabled()) continue;
    let covered = false;
    for (const match of allowed) if (match && await trigger.and(match).count()) covered = true;
    if (!covered) emit('picker-evidence', 'combobox', '可用选择器缺少显式展开配置，未点击');
  }
  for (const [i, match] of allowed.entries()) {
    if (!match) continue;
    await match.click();
    const open = match.and(page.locator('[aria-expanded=true][aria-controls]'));
    await open.waitFor({state:'visible'});
    const id = await open.getAttribute('aria-controls');
    const panel = id && page.locator('[id=' + JSON.stringify(id) + '][role=listbox]');
    if (panel) await panel.locator('[role=option]:visible').first().waitFor({state:'visible'});
    if (!panel || !await panel.evaluate(el => {
          const b = el.getBoundingClientRect();
          const hit = document.elementFromPoint(b.x + b.width/2, b.y + b.height/2);
          return b.left >= -1 && b.top >= -1 && b.right <= innerWidth+1 && b.bottom <= innerHeight+1 &&
            el.contains(hit) && getComputedStyle(el).opacity !== '0' &&
            [...el.querySelectorAll('[role=option]')].some(o => o.checkVisibility({checkOpacity:true}) &&
              o.getBoundingClientRect().bottom > b.top && o.getBoundingClientRect().top < b.bottom);
        })) {
      emit('picker-evidence', selectors[i], '展开面板、关联选项或视口可见性不合格');
    } else {
      const file = item.id + '-picker-' + (i+1) + '.png';
      await page.screenshot({animations:'disabled', caret:'hide', mask:masks, path:path.join(output,file)});
      (item.pickers ||= []).push({selector:selectors[i], image:file});
    }
    await page.keyboard.press('Escape');
    if (panel) await panel.waitFor({state:'hidden'});
    if (await match.getAttribute('aria-expanded') !== 'false' ||
        !await match.evaluate(el => el === document.activeElement))
      emit('picker-evidence', selectors[i], 'Esc 关闭或焦点返回失败');
  }
}

async function capture(browser, config, route, viewport, theme, output, root, item, emit) {
  const context = await browser.newContext({
    viewport, colorScheme: theme, deviceScaleFactor: 1, serviceWorkers: 'block',
    reducedMotion: 'reduce', storageState: process.env.UI_GATE_STORAGE_STATE || undefined
  });
  try {
    context.setDefaultTimeout(config.timeoutMs);
    if (config.themeStorageKey) await context.addInitScript(({key, value, origin}) => {
      if (location.origin === origin) localStorage.setItem(key, value);
    }, {key: config.themeStorageKey, value: config.themeValues?.[theme] || theme, origin: config.baseURL});
    let checkingPickers = false;
    const blocked = new WeakSet();
    await context.route('**/*', handler => {
      const req = handler.request();
      if (checkingPickers && (!['GET','HEAD','OPTIONS'].includes(req.method()) || req.isNavigationRequest())) {
        blocked.add(req);
        emit('picker-evidence', 'window', '展开期间阻止了导航或非只读请求', {}, 'error');
        return handler.abort();
      }
      const url = new URL(req.url());
      if (['http:', 'https:'].includes(url.protocol) && url.origin !== config.baseURL) {
        const api = ['xhr', 'fetch', 'eventsource'].includes(req.resourceType());
        if (req.isNavigationRequest() || !(api ? config.apiOrigins : config.assetOrigins).includes(url.origin)) {
          blocked.add(req);
          emit('external-request', req.resourceType(), '未授权请求 ' + url.origin);
          return handler.abort();
        }
      }
      return handler.continue();
    });
    const page = await context.newPage();
    page.on('dialog', async d => {
      emit('native-dialog', 'window', d.type() + ' 弹窗');
      await d.dismiss().catch(() => {});
    });
    page.on('pageerror', e => emit('page-error', 'window', '页面未捕获异常 ' + e.name));
    page.on('requestfailed', r => {
      if (!blocked.has(r) && r.failure()?.errorText !== 'net::ERR_ABORTED')
        emit('resource', r.resourceType(), '网络请求失败 ' + (r.failure()?.errorText || ''));
    });
    page.on('response', r => {
      if (r.status() >= 400) emit('resource', r.request().resourceType(), '请求返回 HTTP ' + r.status());
    });

    item.step = '打开页面';
    const url = new URL(route.path, config.baseURL);
    const response = await page.goto(url.href, {waitUntil: 'load'});
    if (!response?.ok()) throw Error('navigation');
    item.step = '验证路由与就绪元素';
    await page.locator(route.ready).waitFor({state: 'visible'});
    const verifyURL = () => {
      const actual = new URL(page.url());
      if (actual.href !== url.href) throw Error('unexpected-route');
    };
    verifyURL();
    item.step = '等待字体与渲染';
    await page.waitForFunction(() => document.fonts.status === 'loaded');
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    item.step = '截图与基线';
    const name = item.id + '.png';
    const masks = route.mask.map(selector => page.locator(selector));
    for (const mask of masks) await mask.first().waitFor({state: 'attached'});
    const bytes = await page.screenshot({
      animations: 'disabled', caret: 'hide', mask: masks, path: path.join(output, name)
    });
    item.image = name;
    if (config.baseline) item.diffRatio = compare(bytes, config.baseline, name, root, emit);
    item.step = '布局与主题';
    const observation = await page.evaluate(inspect, {
      heights: config.heights, radii: config.radii, minFont: config.minFont, fullHeight: route.fullHeight,
      themeProbe: config.themeProbe, contrast: route.contrast
    });
    item.themeSample = observation.theme;
    for (const f of observation.findings) emit(f.rule, f.target, f.message, {}, f.level);
    item.step = 'axe 无障碍检查';
    await checkAX(page, emit, config.timeoutMs);
    item.step = '关键操作可用性';
    for (const selector of route.actions) {
      try {
        await page.locator(selector).click({trial: true, timeout: Math.min(config.timeoutMs, 3000)});
      } catch {
        emit('action', selector, '关键操作缺失、不唯一、不可见、被覆盖或未启用');
      }
    }
    item.step = '选择器展开态';
    checkingPickers = true;
    await checkPickers(page, route.pickers, item, output, masks, emit);
    verifyURL();
    item.step = '完成';
  } finally { await context.close(); }
}

async function browse(config, output, root, report, record) {
  const browser = await chromium.launch({executablePath: process.env.UI_GATE_CHROMIUM || undefined});
  try {
    report.browser = browser.version();
    for (const route of config.pages) {
      for (const viewport of config.viewports) {
        let previous;
        for (const theme of config.themes) {
          const id = [route.id, viewport.width + 'x' + viewport.height, theme].join('-');
          const item = {id, step: '初始化'};
          report.cases.push(item);
          const emit = (rule, target, message, meta, level) => record(
            rule, route.id + ' ' + target, message, {...meta, case: id}, level);
          try {
            await capture(browser, config, route, viewport, theme, output, root, item, emit);
            if (previous && item.themeSample === previous)
              emit('theme-unchanged', config.themeProbe, '两种主题取样颜色相同，无法确认切换', {}, 'error');
            previous = item.themeSample;
          } catch (error) {
            emit('browser-check', route.id, item.step + '失败 (' + error.name + ')', {}, 'error');
          }
        }
      }
    }
  } finally { await browser.close(); }
}
module.exports = { browse };
