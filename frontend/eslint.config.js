// ESLint flat config: `npm run lint`. Rules from the React docs (rules of hooks, purity),
// typescript-eslint and jsx-a11y (the e2e tests find controls by role and label).
import js from '@eslint/js';
import globals from 'globals';
import reactHooks from 'eslint-plugin-react-hooks';
import reactRefresh from 'eslint-plugin-react-refresh';
import jsxA11y from 'eslint-plugin-jsx-a11y';
import tseslint from 'typescript-eslint';

export default tseslint.config(
  { ignores: ['dist'] },
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      js.configs.recommended,
      ...tseslint.configs.recommended,
      reactHooks.configs.flat.recommended,
      reactRefresh.configs.vite,
      jsxA11y.flatConfigs.recommended,
    ],
    languageOptions: { ecmaVersion: 2022, globals: globals.browser },
    rules: {
      // Flags every setState reached from an effect, including loading data from the API on mount or
      // when a parameter changes, which the React docs allow. Every case in this code is such a load.
      // Derived state and resets in effects are caught in review instead (feature-review checklist).
      'react-hooks/set-state-in-effect': 'off',
    },
  },
);
