'use strict';

const { chromium } = require('playwright');
const { isDeepStrictEqual } = require('node:util');
const { setTimeout: delay } = require('node:timers/promises');

async function run(browser,c,s,row) {
  const context = await browser.newContext({serviceWorkers:'block',acceptDownloads:false});
  const issue = (rule,msg)=>row.issue(rule,s.id,msg);
  const clicks = s.steps.flatMap((x,i)=>x.click ? [i+1] : []);
  const trigger = clicks[0] ?? s.steps.findIndex(x=>x.fill)+1;
  const expected = s.calls.map(x=>({...x,used:0,
    step:x.afterStep ?? (x.method==='GET' ? 0 : trigger)}));
  let action = 0;
  const at = p=>new URL(p,c.origin).href;
  let phase = '路由准备';
  try {
    context.setDefaultTimeout(c.timeoutMs);
    await context.routeWebSocket('**/*',socket=>{
      issue('network','测试页面尝试连接 WebSocket');
      return socket.close();
    });
    await context.route('**/*',async r=>{
      const req = r.request();
      const url = new URL(req.url());
      if (url.origin !== c.origin) {
        issue('network','跨源请求已拦截');
        return r.abort();
      }
      const match = expected.filter(x=>x.method===req.method() && at(x.path)===url.href);
      if (match.length) {
        const stub = match.find(x=>x.step===action && x.used<x.times);
        if (!stub) {
          if (!match.some(x=>x.step===action))
            issue('wrong-step','调用未发生在约定操作之后，已拦截');
          else issue('duplicate','超出约定调用次数 '+req.method()+'，已拦截');
          return r.abort();
        }
        stub.used++;
        if (stub.requestJson !== undefined) {
          let actual;
          try { actual=req.postDataJSON(); } catch { /* 匹配失败时不输出载荷 */ }
          if (!isDeepStrictEqual(actual,stub.requestJson))
            issue('payload','步骤 '+action+' 请求内容不符合预期');
        }
        return stub.abort ? r.abort(stub.abort) : r.fulfill({status:stub.status,json:stub.json});
      }
      if (!['GET','HEAD'].includes(req.method())) {
        issue('unexpected-write','未声明的写请求已拦截');
        return r.abort();
      }
      // 不跟随重定向，避免把浏览器送到未声明的站点。
      try {
        const response = await r.fetch({maxRedirects:0,timeout:c.timeoutMs});
        if (response.status()>=300 && response.status()!==304)
          issue('resource','测试环境返回 HTTP '+response.status());
        if (response.status()>=300 && response.status()<400) return r.abort();
        return await r.fulfill({response});
      } catch {
        issue('resource','测试资源请求失败');
        await r.abort().catch(()=>{});
      }
    });
    const page = await context.newPage();
    page.on('pageerror',()=>issue('page-error','页面有未捕获异常'));
    page.on('dialog',d=>{issue('dialog','意外原生弹窗'); d.dismiss().catch(()=>{});});
    phase = '页面就绪';
    const response = await page.goto(at(s.path));
    if (!response?.ok() || page.url()!==at(s.path)) throw Error('route');
    await page.locator(s.ready).waitFor({state:'visible'});
    if (page.url()!==at(s.path)) throw Error('redirect');
    function visible(step) {
      let locator = page.locator(step.visible);
      // 只匹配原生表单控件，避免把可见的普通容器视为可操作。
      if (step.enabled !== undefined)
        locator = locator.and(page.locator(step.enabled ? ':enabled' : ':disabled'));
      return step.contains ? locator.filter({hasText:step.contains}) : locator;
    }
    for (const [index,step] of s.steps.entries()) {
      phase='步骤 '+(index+1)+' '+Object.keys(step).find(k=>!['value','contains','enabled'].includes(k));
      if (step.click || step.fill) {
        const next = s.steps.findIndex((x,i)=>i>index && (x.click || x.fill));
        const checks = s.steps.slice(index+1,next<0 ? undefined : next).filter(x=>x.visible || x.hidden || x.url);
        const before = await Promise.all(checks.map(async x=>{
          if (x.url) return page.url()===at(x.url);
          if (x.hidden) return !await page.locator(x.hidden).isVisible();
          return visible(x).isVisible();
        }));
        if (before.length && before.every(Boolean))
          row.error(s.id,'步骤 '+(index+1)+' 操作前结果已成立，请提供可区分前后状态的断言');
        action = index+1;
      }
      if (step.click) await page.locator(step.click).click();
      if (step.fill) await page.locator(step.fill).fill(step.value);
      if (step.visible) await visible(step).waitFor({state:'visible'});
      if (step.hidden) await page.locator(step.hidden).waitFor({state:'hidden'});
      if (step.url) await page.waitForURL(url=>url.href===at(step.url));
    }
    await delay(s.settleMs);
    row.evidence.push(s.id+' · 完成 '+s.steps.length+' 步，模拟调用 '+
      expected.reduce((n,x)=>n+x.used,0)+' 次');
  } catch(e) {
    if (phase.startsWith('步骤') && e.name==='TimeoutError') issue('interaction',phase+' 未满足预期');
    else row.error(s.id,phase+' 未完成，请核对页面、选择器与环境');
  } finally {
    await context.close();
  }
  expected.forEach((x,i)=>{
    if (x.used!==x.times) issue('missing-call','步骤 '+x.step+' 第 '+(i+1)+' 组模拟调用预期 '+x.times+' 次，实际 '+x.used+' 次');
  });
}

module.exports = async function interaction(c,row) {
  const browser = await chromium.launch({executablePath:process.env.UI_GATE_CHROMIUM || undefined});
  try {
    for (const scenario of c.scenarios) await run(browser,c,scenario,row);
  } finally { await browser.close(); }
};
