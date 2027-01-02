import type { Language } from './index';

export interface PluralForms {
  en: { one: string; other: string };
  ru: { one: string; few: string; many: string; other: string };
}

const rules = new Map<Language, Intl.PluralRules>();

export function plural<L extends Language>(language: L, count: number, forms: PluralForms[L]): string {
  let rule = rules.get(language);
  if (!rule) rules.set(language, (rule = new Intl.PluralRules(language)));
  const byCategory: Partial<Record<Intl.LDMLPluralRule, string>> = forms;
  return byCategory[rule.select(count)] ?? forms.other;
}
