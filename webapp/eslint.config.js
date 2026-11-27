import js from '@eslint/js';
import tseslint from 'typescript-eslint';
import reactHooks from 'eslint-plugin-react-hooks';

export default tseslint.config(
  { ignores: ['dist', 'node_modules', 'lint'] },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ['src/**/*.{ts,tsx}'],
    plugins: { 'react-hooks': reactHooks },
    rules: {
      ...reactHooks.configs.recommended.rules,
      // fetch-in-effect 是本项目的数据加载范式，v7 这条规则误报过多
      'react-hooks/set-state-in-effect': 'off',
      // catch (e) { /* 静默 */ } 是存量风格，不强制改名
      '@typescript-eslint/no-unused-vars': ['error', { caughtErrors: 'none' }],
      // 已退役材质库：复古 OS 风格不使用液态玻璃/毛玻璃折射
      'no-restricted-imports': [
        'error',
        {
          paths: [
            {
              name: 'liquid-glass-react',
              message: '液态玻璃已退役（复古 OS 全直角硬阴影），禁止引入',
            },
          ],
        },
      ],
    },
  },
);
