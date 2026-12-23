import js from '@eslint/js'
import { globalIgnores } from 'eslint/config'
import { defineConfigWithVueTs, vueTsConfigs } from '@vue/eslint-config-typescript'
import pluginVue from 'eslint-plugin-vue'
import skipFormatting from '@vue/eslint-config-prettier/skip-formatting'

// To allow more languages other than `ts` in `.vue` files, uncomment the following lines:
// import { configureVueProject } from '@vue/eslint-config-typescript'
// configureVueProject({ scriptLangs: ['ts', 'tsx'] })
// More info at https://github.com/vuejs/eslint-config-typescript/#advanced-setup

export default defineConfigWithVueTs(
  {
    name: 'app/files-to-lint',
    files: ['**/*.{ts,mts,tsx,vue}'],
  },

  globalIgnores(['**/dist/**', '**/dist-ssr/**', '**/coverage/**']),

  // ESLint recommended rules
  js.configs.recommended,

  // Vue 3 recommended rules
  ...pluginVue.configs['flat/recommended'],

  vueTsConfigs.recommended,
  skipFormatting,

  // Custom rules (after skipFormatting to override)
  {
    rules: {
      // 禁止使用分号
      semi: ['error', 'never'],
      // 强制使用单引号
      quotes: ['error', 'single'],
      // 禁用基础的no-unused-vars规则，使用TypeScript版本
      'no-unused-vars': 'off',
      // 允许以下划线开头的未使用变量
      '@typescript-eslint/no-unused-vars': [
        'error',
        {
          argsIgnorePattern: '^_',
          varsIgnorePattern: '^_',
          destructuredArrayIgnorePattern: '^_',
          caughtErrorsIgnorePattern: '^_',
        },
      ],
      // 允许空的catch块
      'no-empty': ['error', { allowEmptyCatch: true }],
      // 强制使用LF换行符
      'linebreak-style': ['error', 'unix'],
      // 允许使用any类型
      '@typescript-eslint/no-explicit-any': 'off',
    },
  },
)
