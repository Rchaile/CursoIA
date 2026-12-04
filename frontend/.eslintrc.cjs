/* ESLint 8 (config clásica): compatible con Node 18.15 del entorno actual. */
module.exports = {
  root: true,
  env: { browser: true, es2022: true },
  parser: "@typescript-eslint/parser",
  parserOptions: { ecmaVersion: "latest", sourceType: "module", ecmaFeatures: { jsx: true } },
  settings: { react: { version: "18.3" } },
  plugins: ["@typescript-eslint", "react", "react-hooks", "jsx-a11y", "react-refresh"],
  extends: [
    "eslint:recommended",
    "plugin:@typescript-eslint/recommended",
    "plugin:react/recommended",
    "plugin:react/jsx-runtime",
    "plugin:react-hooks/recommended",
    "plugin:jsx-a11y/strict",
  ],
  ignorePatterns: ["dist", "node_modules", ".eslintrc.cjs"],
  rules: {
    // CLAUDE.md / docs/07 (OWASP LLM05): el texto del modelo se renderiza como texto plano.
    "react/no-danger": "error",
    "react/no-danger-with-children": "error",
    "no-restricted-syntax": [
      "error",
      {
        selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']",
        message: "Prohibido dangerouslySetInnerHTML: renderizá texto plano.",
      },
      {
        selector: "AssignmentExpression[left.property.name=/^(innerHTML|outerHTML)$/]",
        message: "Prohibido asignar innerHTML/outerHTML.",
      },
    ],
    "no-eval": "error",
    "no-implied-eval": "error",
    "react/prop-types": "off",
    "react-refresh/only-export-components": ["warn", { allowConstantExport: true }],
    "@typescript-eslint/no-unused-vars": ["error", { argsIgnorePattern: "^_" }],
    "@typescript-eslint/consistent-type-imports": "error",
  },
  overrides: [
    {
      files: ["vite.config.ts", "vitest.config.ts"],
      env: { node: true, browser: false },
    },
  ],
};
