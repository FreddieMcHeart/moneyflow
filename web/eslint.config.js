import js from '@eslint/js';
import tseslint from 'typescript-eslint';
import reactHooks from 'eslint-plugin-react-hooks';

// A text a person reads lives in src/i18n (MF-58). Lower case single words can't be told from codes.
const LETTER = '/\\p{L}/u';
const CAPITAL_FIRST = '/^[^\\p{L}\\p{N}]*\\p{Lu}\\p{Ll}/u';
const TWO_WORDS = `/(^|\\s)[\\p{L}'’]+[,.:]?\\s+[\\p{L}'’]+($|[\\s,.:!?…])/u`;
const ONE_WORD = '/(^|\\s)\\p{L}{2,}($|[\\s,.:!?])/u';
const KEY = '/^(Enter|Escape|Tab|Home|End|Arrow(Up|Down|Left|Right))$/';
const NOT_TEXT =
  `:not(:matches(TSLiteralType, ImportDeclaration) > Literal):not(JSXAttribute[name.name="className"] *):not(BinaryExpression > Literal[value=${KEY}])`;
const ATTRIBUTE = 'JSXAttribute[name.name=/^(aria-label|placeholder|title|alt)$/]';
const SHOWN = `:matches(JSXElement, JSXFragment, ${ATTRIBUTE}) > JSXExpressionContainer`;
const PICKED = ':matches(ConditionalExpression, LogicalExpression, BinaryExpression[operator="+"])';

const noTexts = [
  `JSXText[value=${LETTER}]`,
  `${ATTRIBUTE} > Literal[value=${LETTER}]`,
  `${SHOWN} > Literal[value=${LETTER}]`,
  `${SHOWN} > ${PICKED} > Literal[value=${LETTER}]`,
  `${SHOWN} > ${PICKED} > ${PICKED} > Literal[value=${LETTER}]`,
  `${ATTRIBUTE} TemplateElement[value.cooked=${LETTER}]`,
  `Literal[value=${CAPITAL_FIRST}]${NOT_TEXT}`,
  `Literal[value=${TWO_WORDS}]${NOT_TEXT}`,
  `TemplateElement[value.cooked=${CAPITAL_FIRST}]${NOT_TEXT}`,
  `TemplateElement[value.cooked=${TWO_WORDS}]${NOT_TEXT}`,
  // two words with a value between them
  `TemplateElement[value.cooked=${ONE_WORD}] ~ TemplateElement[value.cooked=${ONE_WORD}]${NOT_TEXT}`,
].map((selector) => ({ selector, message: 'A text a person reads goes to src/i18n.' }));

export default tseslint.config(
  { ignores: ['dist', 'node_modules', 'test-results', 'playwright-report'] },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  reactHooks.configs.flat.recommended,
  {
    // screens/ joins in MF-58/T4
    files: ['src/{components,shell}/**/*.{ts,tsx}', 'src/{App,QueryState}.tsx', 'src/{format,accountKinds}.ts'],
    ignores: ['**/*.test.{ts,tsx}'],
    rules: { 'no-restricted-syntax': ['error', ...noTexts] },
  },
);
