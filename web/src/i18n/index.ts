import { useSyncExternalStore } from 'react';
import { en } from './en';

export type Texts = typeof en;
export type Language = 'en' | 'ru';

// Code to texts, read at the moment of use. Tests put a made-up second language in here.
export const LANGUAGES: Partial<Record<Language, Texts>> = { en };

let chosen: Language = 'en';
const listeners = new Set<() => void>();

// A language with no texts falls back to English.
export function language(): Language {
  return LANGUAGES[chosen] ? chosen : 'en';
}

export function texts(): Texts {
  return LANGUAGES[chosen] ?? en;
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useTexts(): Texts {
  return useSyncExternalStore(subscribe, texts);
}

export function setLanguage(next: Language): void {
  chosen = next;
  listeners.forEach((listener) => listener());
}
