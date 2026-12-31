'use strict';

// 此函数序列化到 Chromium，所有依赖必须在函数内声明。
module.exports = function inspect({heights, radii, minFont, fullHeight, contrast, themeProbe}) {
  const findings = [];
  const doc = document.documentElement;
  const visible = el => el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})
    && el.getClientRects().length > 0;
  function target(el) {
    const parts = [];
    while (el) {
      if (el.id) {
        parts.unshift('#' + CSS.escape(el.id));
        break;
      }
      const siblings = [...el.parentNode.children];
      parts.unshift(el.localName + ':nth-child(' + (siblings.indexOf(el) + 1) + ')');
      el = el.parentElement;
    }
    return parts.join(' > ');
  }
  const add = (rule, el, message, level = 'fail') =>
    findings.push({rule, target: target(el), message, level});
  if (doc.scrollWidth > doc.clientWidth + 1)
    add('horizontal-overflow', doc, '根页面横向溢出 ' + (doc.scrollWidth - doc.clientWidth) + 'px');
  if (fullHeight && doc.scrollHeight > doc.clientHeight + 1)
    add('workbench-scroll', doc, '固定工作台出现根页面纵向滚动');

  const controls = 'button, input:not([type]), input[type=text], input[type=password], select, [role=button]';
  for (const el of document.querySelectorAll('body,body *')) {
    if (!visible(el)) continue;
    const s = getComputedStyle(el);
    if (el instanceof HTMLElement && (el.matches('select,input[type=date],input[type=time],input[type=datetime-local],input[type=month],input[type=week],input[type=color]') ||
        (el.matches('input[type=checkbox],input[type=radio],input[type=range]') && s.appearance !== 'none') ||
        el.getAttribute('title')?.trim() || el.matches('input[list]')))
      add('native-control', el, '可见控件使用系统面板、默认外观或 title 提示');
    const box = el.getBoundingClientRect();
    const text = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    if ((text || el.matches('input,textarea,select')) && parseFloat(s.fontSize) < minFont)
      add('small-font', el, '可见文字小于 ' + minFont + 'px，实际 ' + s.fontSize);
    if (el.matches(controls)) {
      if (!heights.includes(Math.round(box.height)))
        add('control-height', el, '核对控件高度 ' + box.height.toFixed(1) + 'px', 'review');
      if (!s.borderTopLeftRadius.includes('%') && !radii.includes(parseFloat(s.borderTopLeftRadius)))
        add('control-radius', el, '核对控件圆角 ' + s.borderTopLeftRadius, 'review');
    }
    if (el.matches('dialog[open],[role=dialog],[role=alertdialog]') &&
        (box.left < -1 || box.top < -1 || box.right > innerWidth + 1 || box.bottom > innerHeight + 1))
      add('dialog-bounds', el, '弹窗超出视口，核对是否可滚动及操作', 'review');
    if (!text || !(el instanceof HTMLElement) || box.width <= 0 || box.height <= 0) continue;
    const clippedX = ['hidden','clip'].includes(s.overflowX) && el.scrollWidth > el.clientWidth + 1;
    const clippedY = ['hidden','clip'].includes(s.overflowY) && el.scrollHeight > el.clientHeight + 1;
    if ((clippedX && s.textOverflow !== 'ellipsis') || (clippedY && s.webkitLineClamp === 'none'))
      add('text-clipped', el, '可能存在裁切，请复核长文本', 'review');
    // 只对视口内可见文字取样，允许正常的浮层、滚动与省略。
    if (box.bottom < 0 || box.top > innerHeight || s.pointerEvents === 'none') continue;
    const range = document.createRange();
    for (const child of el.childNodes) {
      if (child.nodeType !== 3 || !child.textContent.trim()) continue;
      range.selectNodeContents(child);
      const r = range.getBoundingClientRect();
      if (!r.width) continue;
      const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      if (hit && !el.contains(hit) && !hit.contains(el) && !hit.closest('dialog,[role=dialog],[role=alertdialog]')) {
        add('text-covered', el, '文字中点与其他元素重叠，请复核', 'review');
        break;
      }
    }
  }

  // 非文本只验证项目明确指定的相邻纯色，复杂合成背景交人工复核。
  function luminance(el, prop) {
    const s = getComputedStyle(el);
    const match = s[prop].match(/^rgb\((\d+), (\d+), (\d+)\)$/);
    if (!match || s.backgroundImage !== 'none') return null;
    for (let p = el; p; p = p.parentElement) {
      const style = getComputedStyle(p);
      if (style.opacity !== '1' || style.filter !== 'none' || style.mixBlendMode !== 'normal') return null;
    }
    const [r, g, b] = match.slice(1).map(v => v / 255)
      .map(v => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4);
    return .2126 * r + .7152 * g + .0722 * b;
  }
  for (const pair of contrast) {
    const items = [...document.querySelectorAll(pair.selector)].filter(visible);
    const backgrounds = [...document.querySelectorAll(pair.against)].filter(visible);
    if (!items.length || backgrounds.length !== 1) {
      add('contrast-target', doc, '非文本对比度检查缺少可见控件或唯一背景 ' + pair.selector, 'error');
      continue;
    }
    const b = luminance(backgrounds[0], 'backgroundColor');
    for (const el of items) {
      const a = luminance(el, pair.part);
      if (a === null || b === null) {
        add('non-text-contrast', el, '背景或颜色须人工核对', 'review');
        continue;
      }
      const ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
      if (ratio < 3) add('non-text-contrast', el, '非文本对比度 ' + ratio.toFixed(2) + '，要求至少 3:1');
    }
  }
  const probes = [...document.querySelectorAll(themeProbe)].filter(visible);
  if (probes.length !== 1) {
    add('theme-probe', doc, '主题取样点须唯一可见', 'error');
    return {findings};
  }
  const style = getComputedStyle(probes[0]);
  return {findings, theme: [style.backgroundColor, style.color].join('/')};
};
