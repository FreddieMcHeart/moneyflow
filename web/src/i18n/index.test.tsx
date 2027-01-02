import { act, render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { LANGUAGES, language, setLanguage, texts, useTexts, type Texts } from './index';

const MADE_UP = { madeUp: 'second language' } as unknown as Texts;
const real = LANGUAGES.ru;

function Word() {
  const t = useTexts() as { madeUp?: string };
  return <p>{t.madeUp ?? 'first language'}</p>;
}

describe('the language of the page (MF-58/T3)', () => {
  beforeEach(() => {
    LANGUAGES.ru = MADE_UP;
  });
  afterEach(() => {
    act(() => setLanguage('en'));
    LANGUAGES.ru = real;
    localStorage.clear();
  });

  it('a component with useTexts() draws again when the language changes, both ways', () => {
    const { container } = render(<Word />);
    expect(container.textContent).toBe('first language');
    act(() => setLanguage('ru'));
    expect(container.textContent).toBe('second language');
    act(() => setLanguage('en'));
    expect(container.textContent).toBe('first language');
  });

  it('texts() and language() give the new language after a change', () => {
    const first = texts();
    act(() => setLanguage('ru'));
    expect(texts()).toBe(MADE_UP);
    expect(language()).toBe('ru');
    act(() => setLanguage('en'));
    expect(texts()).toBe(first);
    expect(language()).toBe('en');
  });
});
