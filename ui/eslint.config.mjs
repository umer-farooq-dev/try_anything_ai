// Lints the website/console JS served from backend/static (docs/13 §4: ES modules, JSDoc on exports).
// Run from the repo root (see package.json "lint") so both backend/static and ui/tests are in scope.
import js from '@eslint/js';
import globals from 'globals';

export default [
  { ignores: ['**/*.min.js', '**/vendor/**'] },
  js.configs.recommended,
  {
    files: ['backend/static/storefront/js/**/*.js', 'ui/tests/**/*.js'],
    languageOptions: { ecmaVersion: 2023, sourceType: 'module', globals: { ...globals.browser } },
  },
  {
    files: ['backend/static/storefront/js/**/*.worker.js'],
    languageOptions: { globals: { ...globals.worker } },
  },
];
