// SPDX-License-Identifier: CPAL-1.0
//
// The contents of this file are subject to the Common Public Attribution License Version
// 1.0 (the “License”); you may not use this file except in compliance with the License.
// You may obtain a copy of the License at https://opensource.org/license/CPAL-1.0. The
// License is based on the Mozilla Public License Version 1.1 but Sections 14 and 15 have
// been added to cover use of software over a computer network and provide for limited
// attribution for the Original Developer. In addition, Exhibit A has been modified to be
// consistent with Exhibit B.
// Software distributed under the License is distributed on an “AS IS” basis, WITHOUT
// WARRANTY OF ANY KIND, either express or implied. See the License for the specific
// language governing rights and limitations under the License.
// The Original Code is Miai Riichi Viewer.
// The Initial Developer of the Original Code is nanomena.
// All portions of the code written by nanomena are Copyright (c) 2026 nanomena. All Rights
// Reserved.
/** The language model shared by every Miai app: the five languages, how the
 * first visit picks one, where an explicit choice is remembered, and the
 * completeness check every app's string tables run in their tests.
 *
 * Pure TypeScript (no React) so node test scripts can import it; the React
 * side (provider, hooks, the picker) lives in language.tsx. */

import { choiceCookie, readCookie } from './cookie.js';

export const LANGUAGES = ['en', 'ko', 'zh-Hans', 'zh-Hant', 'ja'] as const;
export type Language = (typeof LANGUAGES)[number];

/** Each language in its own words, so the picker reads the same in all five. */
export const LANGUAGE_NAMES: Readonly<Record<Language, string>> = {
  en: 'English',
  ko: '한국어',
  'zh-Hans': '简体中文',
  'zh-Hant': '繁體中文',
  ja: '日本語',
};

/** One app's strings in all five languages. Each app writes `en` as a plain
 * object and annotates the others with its type (`const ja: typeof en`), so a
 * missing key, a stray key or a mismatched function signature fails `tsc`. */
export type Catalog<T> = Readonly<Record<Language, T>>;

export function isLanguage(value: string): value is Language {
  return (LANGUAGES as readonly string[]).includes(value);
}

/** The first of the browser's preferred languages (BCP 47 tags, most
 * preferred first) that one of ours covers; English when none does.
 * Traditional Chinese is zh-Hant or a region that writes it (TW, HK, MO). */
export function detectLanguage(preferred: readonly string[]): Language {
  for (const tag of preferred) {
    const parts = tag.toLowerCase().split(/[-_]/);
    if (parts[0] === 'en') return 'en';
    if (parts[0] === 'ja') return 'ja';
    if (parts[0] === 'ko') return 'ko';
    if (parts[0] === 'zh') {
      if (parts.includes('hant') || parts.some(p => p === 'tw' || p === 'hk' || p === 'mo')) {
        return 'zh-Hant';
      }
      return 'zh-Hans';
    }
  }
  return 'en';
}

/** Cookie holding an explicit choice. Set only when the player picks a
 * language; scoped to `.miai.moe` there so one pick covers every game. */
export const LANGUAGE_COOKIE = 'miai_lang';

/** The remembered choice in a `document.cookie` string, or null when there is
 * none. A value that is not one of our languages counts as none: it can only
 * come from outside this code, and the browser language is the honest answer. */
export function readChosenLanguage(cookie: string): Language | null {
  const value = readCookie(cookie, LANGUAGE_COOKIE);
  return value !== null && isLanguage(value) ? value : null;
}

/** Used by the entry before paint and by the provider on mount. */
export function initialLanguage(cookie: string, preferred: readonly string[]): Language {
  return readChosenLanguage(cookie) ?? detectLanguage(preferred);
}

/** The `document.cookie` assignment that remembers `language` on `hostname`. */
export function chosenLanguageCookie(language: Language, hostname: string, secure: boolean): string {
  return choiceCookie(LANGUAGE_COOKIE, language, hostname, secure);
}

export function pageLanguage(): Language {
  const { miaiDesktop } = window as Window & { miaiDesktop?: { languages: readonly string[] } };
  return initialLanguage(document.cookie, miaiDesktop ? miaiDesktop.languages : navigator.languages);
}

type Entry = string | ((...args: never[]) => string);

export interface CatalogCheckOptions {
  /** Keys whose text is rightly the same as English in some language (a
   * brand, a card symbol). Everything else must differ, which catches a
   * line copied over and never translated. */
  sameAsEnglish?: readonly string[];
}

/** Every way `catalog` falls short: keys missing or extra against English,
 * empty texts, a function where English has a string (or the reverse) or with
 * a different parameter count, and untranslated copies of the English text. */
export function catalogProblems(
  name: string,
  catalog: Catalog<Record<string, Entry>>,
  options: CatalogCheckOptions = {},
): string[] {
  const problems: string[] = [];
  const sameAsEnglish = new Set(options.sameAsEnglish ?? []);
  const en = catalog.en;
  const enKeys = Object.keys(en);
  for (const key of sameAsEnglish) {
    if (!(key in en)) problems.push(`${name}: sameAsEnglish names unknown key ${key}`);
  }
  for (const language of LANGUAGES) {
    const table = catalog[language];
    const keys = new Set(Object.keys(table));
    for (const key of enKeys) {
      if (!keys.has(key)) problems.push(`${name}.${language}: missing ${key}`);
    }
    for (const key of keys) {
      if (!(key in en)) problems.push(`${name}.${language}: extra ${key}`);
    }
    for (const key of enKeys) {
      if (!keys.has(key)) continue;
      const base = en[key];
      const entry = table[key];
      if (typeof base !== typeof entry) {
        problems.push(`${name}.${language}: ${key} is a ${typeof entry}, English has a ${typeof base}`);
        continue;
      }
      if (typeof entry === 'string') {
        if (entry.trim() === '') problems.push(`${name}.${language}: ${key} is empty`);
        if (language !== 'en' && entry === base && !sameAsEnglish.has(key)) {
          problems.push(`${name}.${language}: ${key} is still the English text`);
        }
      } else if (typeof base === 'function' && entry.length !== base.length) {
        problems.push(`${name}.${language}: ${key} takes ${entry.length} arguments, English takes ${base.length}`);
      }
    }
  }
  return problems;
}

/** `YYYY-MM-DD` as a short month and day in `language` ("Oct 18", "10月18日"). */
export function formatShortDate(isoDate: string, language: Language): string {
  const m = isoDate.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (m === null) throw new Error(`Expected a YYYY-MM-DD date, got ${JSON.stringify(isoDate)}.`);
  const date = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
  return new Intl.DateTimeFormat(language, { month: 'short', day: 'numeric', timeZone: 'UTC' }).format(date);
}
