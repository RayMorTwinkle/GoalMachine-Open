import gmRules from './lint/stylelint-gm-rules.mjs';

export default {
  plugins: gmRules,
  rules: {
    // 几何法则：矩形直角 / 圆 / 胶囊，禁止任意圆角
    'gm/only-legal-radius': true,
    // 颜色只能来自 tokens.css 的 var(--*)
    'gm/no-hardcoded-color': true,
    'color-no-hex': true,
    // 禁 !important（层级用选择器结构表达）
    'declaration-no-important': true,
    // 4px 网格外的裸像素值不强制（边框 1px、字阶等在 tokens/规范里约定）
  },
  overrides: [
    {
      files: ['src/tokens.css', 'src/desk/tokens.css'],
      rules: { 'color-no-hex': null },
    },
  ],
};
