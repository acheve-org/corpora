import { locale } from './locale.svelte';
import { en } from './locales/en';
import { es } from './locales/es';
import { it } from './locales/it';
import type { Messages } from './locales/types';

export { LANGS, LANG_NAMES, locale, setLang } from './locale.svelte';
export type { Lang } from './locale.svelte';

export const catalogues: Record<'en' | 'es' | 'it', Messages> = { en, es, it };

/**
 * Look up a UI string in the current language; `{name}` placeholders are filled from vars.
 * A key missing from the language falls back to English; an unknown key returns the key.
 * Reading `locale.code` makes every template that calls `t` re-render when the language changes.
 */
export function t(key: string, vars?: Record<string, string | number>): string {
  const s = catalogues[locale.code][key] ?? en[key];
  if (s === undefined) return key;
  return vars ? s.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m)) : s;
}

/** A number in the conventions of the interface language (1.234,5 in es and it; 1,234.5 in en). */
export function fmt(n: number, opts?: Intl.NumberFormatOptions): string {
  return n.toLocaleString(locale.code, opts);
}

/**
 * A stored UTC timestamp (SQLite `CURRENT_TIMESTAMP`, "YYYY-MM-DD HH:MM:SS") as a local date and time in the
 * conventions of the interface language. Anything that is not such a timestamp is returned unchanged.
 */
export function fmtDateTime(utc: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?/.exec(utc);
  if (!m) return utc;
  const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +(m[6] ?? 0)));
  return d.toLocaleString(locale.code, { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' });
}
