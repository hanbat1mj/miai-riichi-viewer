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
import React from 'react';
import { API_ORIGIN, LanguagePicker, ThemeCorner, uiLabels, useDocumentTitle, useStrings } from '@miai/ui';
import { ISSUES, ORIGINAL, SOURCE, WEB } from './edition';
import { webStrings } from './strings';

const outside = { target: '_blank', rel: 'noopener noreferrer' } as const;
const CHECK_MS = 60_000;

/** Whether the server answers: asked at once and every minute while the page shows. */
export function useServerOff(enabled: boolean): boolean {
  const [off, setOff] = React.useState(false);
  React.useEffect(() => {
    if (!enabled) return undefined;
    let live = true;
    const ask = (): void => {
      if (document.hidden) return;
      fetch(`${API_ORIGIN}/up`, { cache: 'no-store' }).then(answer => answer.ok, () => false)
        .then(up => { if (live) setOff(!up); });
    };
    ask();
    const timer = window.setInterval(ask, CHECK_MS);
    document.addEventListener('visibilitychange', ask);
    return () => {
      live = false;
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', ask);
    };
  }, [enabled]);
  return off;
}

/** Whose work this is, under the title of the page a session starts on (CPAL 1.0, Exhibit B). */
export function Original(): JSX.Element {
  const t = useStrings(webStrings);
  return <p className="web-original">{t.basedOn} <a href={ORIGINAL.href} {...outside}>{ORIGINAL.name}</a></p>;
}

/** The same on a table's bar, for a session that starts on a review's or a table's own address. */
export function useOriginalLink(): { label: string; value: React.ReactNode }[] {
  const t = useStrings(webStrings);
  return WEB ? [{ label: t.basedOn, value: <a className="header-original header-based-on" href={ORIGINAL.href} {...outside}>{ORIGINAL.name}</a> }] : [];
}

export function WebFooter(props: { navigate: (path: string) => void }): JSX.Element {
  const t = useStrings(webStrings);
  return (
    <footer className="home-footer web-footer">
      <nav className="home-footer-nav">
        <a href="/about" onClick={e => { e.preventDefault(); props.navigate('/about'); }}>{t.about}</a>
        {' · '}
        <a href={SOURCE} {...outside}>{t.source}</a>
      </nav>
      <div className="home-footer-language"><LanguagePicker /></div>
      <ThemeCorner />
    </footer>
  );
}

const LICENSES: Readonly<Record<string, string>> = {
  'CPAL 1.0': 'https://opensource.org/license/CPAL-1.0',
  'CC BY 4.0': 'https://creativecommons.org/licenses/by/4.0/',
};

/** The line with each licence it names linked. */
function linked(line: string): React.ReactNode[] {
  return line.split(/(CPAL 1\.0|CC BY 4\.0)/).map((part, i) => (
    part in LICENSES ? <a key={i} href={LICENSES[part]} {...outside}>{part}</a> : part));
}

export function About(props: { navigate: (path: string) => void }): JSX.Element {
  const t = useStrings(webStrings);
  const ui = useStrings(uiLabels);
  useDocumentTitle(t.title);
  return (
    <div className="page page-home">
      <div className="riichi-home-heading">
        <header className="header">
          <h1><a className="web-home" href="/" aria-label={ui.backToHome} onClick={e => { e.preventDefault(); props.navigate('/'); }}>←</a>{t.aboutTitle}</h1>
        </header>
      </div>
      <section className="card-panel web-about">
        <Original />
        <p>{t.made}</p>
        <p>{t.changes}</p>
        <p>{linked(t.license)}</p>
        <p>{t.noLive}</p>
        <p>{t.limits}</p>
        <h2>{t.privacyTitle}</h2>
        {t.privacy.map(line => <p key={line}>{line}</p>)}
        <p><a href={ISSUES} {...outside}>{t.contact}</a></p>
      </section>
      <WebFooter navigate={props.navigate} />
    </div>
  );
}
