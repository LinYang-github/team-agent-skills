'use strict';

const { z } = require('zod');
const text = z.string().trim().min(1);
const local = text.refine(x => !/^(?:[\\/]|[A-Za-z]:)|(?:^|[\\/])\.\.(?:[\\/]|$)/.test(x),
  '请使用项目内的相对路径');
const num = z.number().int().positive();
const pixels = z.array(z.number().nonnegative()).nonempty();
// 风格差异与疑似遮挡默认交给评审。检查本身未执行时，不能通过规则降级。
const reviewRules = ['raw-color', 'spacing', 'radius', 'small-font', 'control-height',
  'control-radius', 'text-clipped', 'text-covered', 'dialog-bounds'];
const adjustable = z.enum([...reviewRules, 'native-dialog', 'horizontal-overflow', 'workbench-scroll',
  'button-name', 'link-name', 'label', 'color-contrast', 'non-text-contrast', 'component',
  'screenshot', 'resource', 'page-error', 'action', 'external-request', 'external-asset']);
const origin = text.refine(x => {
  try {
    const url = new URL(x);
    return /^https?:$/.test(url.protocol) && url.origin === x;
  } catch { return false; }
}, '请填完整的 HTTP(S) 源，不含路径和末尾斜杠');
const page = z.object({
  id: z.string().regex(/^[a-zA-Z0-9_-]+$/),
  path: text.regex(/^\/(?![\\/])/),
  ready: text,
  actions: z.array(text).default([]),
  pickers: z.array(text).default([]),
  fullHeight: z.boolean().default(false),
  mask: z.array(text).default([]),
  contrast: z.array(z.object({
    selector: text, part: z.enum(['backgroundColor', 'borderTopColor', 'color']),
    against: text
  }).strict()).default([])
}).strict();

const schema = z.object({
  sources: z.array(local).nonempty(),
  tokenFiles: z.array(local).default([]),
  assetOrigins: z.array(origin).default([]),
  apiOrigins: z.array(origin).default([]),
  forbiddenTags: z.array(text).default([]),
  spacing: pixels.default([0, 2, 4, 8, 12, 16, 20, 24, 32]),
  radii: pixels.default([0, 2, 4, 6, 8]),
  heights: pixels.default([28, 32, 36]),
  minFont: num.default(12),
  rules: z.record(adjustable, z.object({
    level: z.enum(['fail', 'review']), reason: text
  }).strict()).default({}),
  exceptions: z.array(z.object({
    rule: z.union([adjustable, z.literal('native-control')]), target: text, caseId: text.optional(), reason: text, count: num.default(1)
  }).strict()).default([]),
  baseURL: origin.optional(),
  pages: z.array(page).nonempty().optional(),
  viewports: z.array(z.object({width: num.max(8192), height: num.max(8192)}).strict())
    .nonempty().default([{width: 1280, height: 720}, {width: 1920, height: 1080}]),
  themes: z.array(z.enum(['light', 'dark'])).nonempty().default(['light', 'dark']),
  scopeReason: text.optional(),
  themeProbe: text.default('body'),
  themeStorageKey: text.optional(),
  themeValues: z.object({light: text, dark: text}).strict().optional(),
  timeoutMs: num.max(120000).default(10000),
  baseline: z.object({dir: local, maxDiffRatio: z.number().min(0).lt(1)}).strict().optional()
}).strict();

function config(input, staticOnly) {
  const result = schema.safeParse(input);
  if (!result.success) {
    throw Error('配置不合法 ' + result.error.issues.map(e => e.path.join('.') + ' ' + e.message).join(' / '));
  }
  const c = result.data;
  if (c.themeValues && !c.themeStorageKey) throw Error('自定义主题值需要 themeStorageKey');
  if (!staticOnly) {
    if (!c.baseURL || !c.pages) throw Error('完整门禁需要 baseURL 和 pages');
    if (new Set(c.themes).size !== c.themes.length) throw Error('主题重复');
    if ((c.themes.length < 2 || c.viewports.length < 2) && !c.scopeReason)
      throw Error('单主题或单窗口请在 scopeReason 说明项目依据');
    if (new Set(c.pages.map(p => p.id.toLowerCase())).size !== c.pages.length)
      throw Error('页面 id 重复');
    if (new Set(c.viewports.map(v => v.width + 'x' + v.height)).size !== c.viewports.length)
      throw Error('窗口尺寸重复');
    for (const p of c.pages) {
      if (new URL(p.path, c.baseURL).origin !== c.baseURL) throw Error('页面必须与 baseURL 同源');
    }
  }
  return c;
}

module.exports = { config, reviewRules };
