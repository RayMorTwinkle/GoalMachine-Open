// 目标机自定义 stylelint 规则（见 docs/ui-spec.md）
// 1. gm/only-legal-radius —— border-radius 只允许 0 / 50% / 999px / var(--r-*)
// 2. gm/no-hardcoded-color —— 组件样式禁止 hex/rgb()/hsl() 字面量（tokens.css 豁免）
import stylelint from 'stylelint';

const { report, ruleMessages, validateOptions } = stylelint.utils;

const radiusRuleName = 'gm/only-legal-radius';
const radiusMessages = ruleMessages(radiusRuleName, {
  rejected: (v) =>
    `非法圆角 "${v}"。几何法则：矩形 var(--r-rect)(=0)，圆形 var(--r-circle)，胶囊 var(--r-pill)`,
});
const LEGAL_RADIUS = new Set(['0', '50%', '999px', '0px']);

const colorRuleName = 'gm/no-hardcoded-color';
const colorMessages = ruleMessages(colorRuleName, {
  rejected: (v) => `禁止硬编码颜色 "${v}"——只能用 tokens.css 里的 var(--*)`,
});
const COLOR_PROP = /color|background|border|shadow|fill|stroke|caret|outline/i;
const COLOR_LITERAL = /#[0-9a-f]{3,8}\b|\b(?:rgb|hsl|oklch|oklab|lab|lch)a?\s*\(/i;

const radiusRule = stylelint.createPlugin(radiusRuleName, (primary) => {
  return (root, result) => {
    if (!validateOptions(result, radiusRuleName, { actual: primary })) return;
    root.walkDecls(/^border(-(top|bottom|left|right)(-(left|right))?)?-radius$|^border-radius$/i, (decl) => {
      const v = decl.value.trim();
      if (v.includes('var(')) return; // token 变量合法（合法值集合由 tokens.css 把关）
      v.split(/\s+/).forEach((part) => {
        const bare = part.replace(/!important$/, '');
        if (!LEGAL_RADIUS.has(bare)) {
          report({ message: radiusMessages.rejected(part), node: decl, result, ruleName: radiusRuleName });
        }
      });
    });
  };
});

const colorRule = stylelint.createPlugin(colorRuleName, (primary) => {
  return (root, result) => {
    if (!validateOptions(result, colorRuleName, { actual: primary })) return;
    const file = root.source?.input?.file || '';
    if (/tokens\.css$/.test(file)) return; // 令牌文件是唯一允许写字面量的地方
    root.walkDecls((decl) => {
      if (decl.prop.startsWith('--')) return; // 自定义属性定义豁免（仍建议只在 tokens.css 写）
      if (!COLOR_PROP.test(decl.prop)) return;
      const m = decl.value.match(COLOR_LITERAL);
      if (m) {
        report({ message: colorMessages.rejected(m[0]), node: decl, result, ruleName: colorRuleName });
      }
    });
  };
});

export default [radiusRule, colorRule];
