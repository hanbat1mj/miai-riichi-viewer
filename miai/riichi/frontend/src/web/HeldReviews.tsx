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
/** The reviews this browser keeps, under the form that makes them. */

import React from 'react';
import { useLanguage, useStrings } from '@miai/ui';
import { forgetComparisons } from '../comparisons';
import { Fit } from '../Fit';
import { strings } from '../i18n';
import { Stars, starsFor } from '../review/Report';
import { STYLE_LETTERS } from '../review/review';
import { dropAll, dropReview, heldGames, onShelf } from './shelf';
import type { HeldReview } from './shelf';
import { webStrings } from './strings';

const SHOWN = 10;

export function HeldReviews(props: { navigate: (path: string) => void }): JSX.Element | null {
  const t = useStrings(strings);
  const web = useStrings(webStrings);
  const { language } = useLanguage();
  const [games, setGames] = React.useState<HeldReview[] | 'blocked' | null>(null);
  const [all, setAll] = React.useState(false);
  React.useEffect(() => {
    let live = true;
    const read = () => { heldGames().then(held => { if (live) setGames(held); }, () => { if (live) setGames('blocked'); }); };
    read();
    const stop = onShelf(read);
    return () => { live = false; stop(); };
  }, []);
  if (games === 'blocked') return <p className="home-block-hint web-held-blocked">{web.heldBlocked}</p>;
  if (games === null || games.length === 0) return null;
  const day = new Intl.DateTimeFormat(language, { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
  const drop = (question: string, gone: () => Promise<Iterable<string>>) => {
    if (window.confirm(question)) void gone().then(forgetComparisons);
  };
  return (
    <section className="card-panel web-held" aria-labelledby="held-title">
      <header>
        <h2 id="held-title">{web.held}</h2>
        <p><Fit>{web.heldNote}</Fit></p>
        <button type="button" onClick={() => drop(web.heldAskAll, dropAll)}>{web.heldClear}</button>
      </header>
      <ul>
        {(all ? games : games.slice(0, SHOWN)).map(held => {
          const stars = held.loss === null ? null : starsFor(held.loss);
          return (
            <li key={held.id}>
              <a href={`/r/${held.id}`} title={held.names.join(' · ')}
                onClick={e => { if (e.metaKey || e.ctrlKey || e.shiftKey) return; e.preventDefault(); props.navigate(`/r/${held.id}`); }}>
                <time dateTime={new Date(held.savedAt).toISOString()}>{day.format(held.savedAt)}</time>
                <b>{held.player}</b>
                <span className="web-held-model">{STYLE_LETTERS[held.mode]}</span>
                <span>{held.place !== null && <span className={`report-place place-${held.place}`}>{t.place(held.place)}</span>}</span>
                <span className="web-held-rating">{stars !== null && <><Stars stars={stars} label={t.ratingStars(stars)} /><span aria-hidden="true">{stars.toFixed(1)}</span></>}</span>
              </a>
              <button type="button" aria-label={web.heldRemove} title={web.heldRemove} onClick={() => drop(web.heldAskOne, () => dropReview(held.id))}>
                <svg viewBox="0 0 12 12" aria-hidden="true"><path d="M2.5 2.5l7 7M9.5 2.5l-7 7" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" /></svg>
              </button>
            </li>
          );
        })}
      </ul>
      {!all && games.length > SHOWN && <button type="button" className="secondary-button" onClick={() => setAll(true)}>{web.heldMore}</button>}
    </section>
  );
}
