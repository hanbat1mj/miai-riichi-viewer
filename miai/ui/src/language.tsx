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
/// <reference types="vite/client" />
import React from 'react';
import {
  LANGUAGES,
  LANGUAGE_NAMES,
  chosenLanguageCookie,
  pageLanguage,
  type Catalog,
  type Language,
} from './i18n';
import { uiLabels } from './labels';
import { pageImport } from './pageImport';

interface LanguageState {
  language: Language;
  /** The player's explicit pick: switches every page and remembers it. */
  choose: (language: Language) => void;
}

const LanguageContext = React.createContext<LanguageState | null>(null);

/** Each language's Chinese or Japanese face (cjk-*.css, Noto Sans CJK for its region), loaded once it is the
 * page's language; English pages take the Simplified one for the players' names. Korean has no face of its own:
 * its pages draw in the system's Korean faces (tokens.css). Loaded here rather than imported
 * with tokens.css, so the rules never block the first paint: the page draws in the system face until the slices
 * arrive, on the same line box. */
const CJK_FACES: Readonly<Record<Language, () => Promise<unknown>>> = {
  en: () => import('../cjk-sc.css'),
  ko: () => Promise.resolve(),
  'zh-Hans': () => import('../cjk-sc.css'),
  'zh-Hant': () => import('../cjk-tc.css'),
  ja: () => import('../cjk-jp.css'),
};

/** Owns the page language. Wrap each app's root in it once: it starts from
 * the remembered choice or else the browser's languages, and keeps
 * `<html lang>` (which picks the CJK font stack in tokens.css) and the loaded
 * CJK face in step. */
export function LanguageProvider(props: { children: React.ReactNode }): JSX.Element {
  const [language, setLanguage] = React.useState<Language>(pageLanguage);

  React.useEffect(() => {
    document.documentElement.lang = language;
    void pageImport(CJK_FACES[language]());
  }, [language]);

  const state = React.useMemo<LanguageState>(() => ({
    language,
    choose(next: Language): void {
      document.cookie = chosenLanguageCookie(
        next, window.location.hostname, window.location.protocol === 'https:',
      );
      setLanguage(next);
    },
  }), [language]);

  return <LanguageContext.Provider value={state}>{props.children}</LanguageContext.Provider>;
}

export function useLanguage(): LanguageState {
  const state = React.useContext(LanguageContext);
  if (state === null) throw new Error('useLanguage needs a <LanguageProvider> above it.');
  return state;
}

/** The current language's table from `catalog`. */
export function useStrings<T>(catalog: Catalog<T>): T {
  return catalog[useLanguage().language];
}

/** Keeps `document.title` on `title` (pass the current language's text). */
export function useDocumentTitle(title: string): void {
  React.useEffect(() => {
    document.title = title;
  }, [title]);
}

/** The language picker: the five languages side by side, each in its own
 * words so anyone can find theirs. The current one is bold; every name
 * reserves its bold width (chrome.css), so none moves when the choice changes. */
export function LanguagePicker(): JSX.Element {
  const { language, choose } = useLanguage();
  const t = useStrings(uiLabels);
  return (
    <nav className="language-picker" aria-label={t.language}>
      {LANGUAGES.map((code, i) => (
        <React.Fragment key={code}>
          {i > 0 && <span className="language-picker-sep" aria-hidden="true">·</span>}
          <button
            type="button"
            lang={code}
            className={code === language ? 'language-picker-option is-current' : 'language-picker-option'}
            aria-current={code === language ? 'true' : undefined}
            data-label={LANGUAGE_NAMES[code]}
            onClick={() => choose(code)}
          >
            {LANGUAGE_NAMES[code]}
          </button>
        </React.Fragment>
      ))}
    </nav>
  );
}
