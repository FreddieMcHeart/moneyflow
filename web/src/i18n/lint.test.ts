// @vitest-environment node
import { ESLint } from 'eslint';
import { describe, expect, it } from 'vitest';

const eslint = new ESLint();
const FILE = 'src/components/Planted.tsx';

async function lint(source: string, filePath: string) {
  const [result] = await eslint.lintText(source, { filePath });
  return (result?.messages ?? []).map((m) => ({ ruleId: m.ruleId, message: m.message }));
}

const jsx = (element: string) => `export const Planted = () => ${element};\n`;

const REFUSED: [string, string][] = [
  ['JSX text', jsx('<p>planted</p>')],
  ['aria-label', jsx('<button aria-label="planted" />')],
  ['aria-label in braces', jsx("<button aria-label={'planted'} />")],
  ['placeholder', jsx('<input placeholder="planted" />')],
  ['title', jsx('<span title="planted" />')],
  ['alt', jsx('<img alt="planted" />')],
  ['a word in braces', jsx("<p>{'planted'}</p>")],
  ['a word in a condition', jsx("<p>{n > 1 ? 'planted' : null}</p>").replace('()', '({ n }: { n: number })')],
  ['a word glued to a value', jsx("<button aria-label={'planted ' + n} />").replace('()', '({ n }: { n: number })')],
  ['two words with an apostrophe', "export const label = 'can’t plant';\n"],
  ['two words with dots after them', "export const label = 'planted words…';\n"],
  ['a capital letter after a sign', "export const label = '“Planted”';\n"],
  ['two words with a value between them', 'export const label = (n: number) => `planted ${n} words`;\n'],
  ['a string with a capital first letter', "export const label = 'Planted';\n"],
  ['a template with a capital first letter', 'export const label = (n: number) => `Planted ${n}`;\n'],
  ['a string with two words', "export const label = 'planted words';\n"],
  ['a template with two words', 'export const label = (n: number) => `planted words ${n}`;\n'],
];

const EVERY_TEXT = [
  "export const label = 'Planted words';",
  'export const count = (n: number) => `planted words ${n}`;',
  'export const Planted = () => <p title="planted">planted</p>;',
  '',
].join('\n');

describe('the lint rule on texts (MF-58/T3)', { timeout: 30_000 }, () => {
  it.each(REFUSED)('refuses %s', async (_form, source) => {
    expect((await lint(source, FILE)).map((m) => m.ruleId)).toContain('no-restricted-syntax');
  });

  it.each(['src/screens/Planted.tsx', 'src/planted.ts'])('covers %s', async (filePath) => {
    expect((await lint("export const label = 'Planted words';\n", filePath)).map((m) => m.ruleId)).toContain('no-restricted-syntax');
  });

  it.each([
    ['a string', jsx('<div className="planted words" />')],
    ['a template', 'export const Planted = (p: { on: string }) => <div className={`planted words ${p.on}`} />;\n'],
  ])('passes a className with two words, %s', async (_form, source) => {
    expect(await lint(source, FILE)).toEqual([]);
  });

  it('passes the name of a keyboard key in a comparison only', async () => {
    expect(await lint("export const on = (key: string) => key === 'Enter';\n", FILE)).toEqual([]);
    expect((await lint("export const label = 'Enter';\n", FILE)).map((m) => m.ruleId)).toContain('no-restricted-syntax');
  });

  it.each(['src/i18n/planted.tsx', 'src/components/Planted.test.tsx', 'src/mocks/planted.tsx'])(
    'passes texts in %s',
    async (filePath) => {
      expect(await lint(EVERY_TEXT, filePath)).toEqual([]);
    },
  );
});
