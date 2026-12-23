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
/** The web edition's first page on a phone: the log's link and a paste button, the seat, the goal, and the reviews this
 *  browser keeps. The wide form is in `pages/Home.tsx`, which holds what both read (`useHome`). */

import React from 'react';
import { useStrings } from '@miai/ui';
import { strings } from '../i18n';
import { Fit } from '../Fit';
import { modelDetails, rowKey } from '../modelList';
import PlayerSwitch from '../pages/PlayerSwitch';
import { RIICHI_SITE } from '../recordLink';
import { pastedReviewAt } from '../review/review';
import type { useHome } from '../useHome';
import { HeldReviews } from '../web/HeldReviews';
import { webStrings } from '../web/strings';
import { Original, WebFooter } from '../web/Web';
import { phoneStrings } from './strings';
import './phone.css';

/** The goals in the order they are chosen most. */
const GOALS = ['avoid_fourth', 'avoid_third', 'balanced', 'first', 'human'];

export function PhoneHome(props: {
  home: ReturnType<typeof useHome>; navigate: (path: string) => void;
  /** What is wrong with the pasted text or its link, whether the official site is to read it, and why no review can be asked for. */
  linkError: string | null; elsewhere: boolean; startError: string | null;
}): JSX.Element {
  const t = useStrings(strings);
  const p = useStrings(phoneStrings);
  const web = useStrings(webStrings);
  const { home, navigate } = props;
  const { check, record, editor, players, onPlayers, logSeats, names, reviewers, reviewerChosen, pickReviewer, canReview, onReview } = home;
  const { text, seat, setSeat, busy, error, setLeft, onPaste, onChange, paste, canRead, read } = record;
  const [blocked, setBlocked] = React.useState(false);
  const box = React.useRef<HTMLTextAreaElement>(null);
  const id = React.useId();

  // One of this site's own reviews opens where it is; anything else goes into the box.
  const own = (value: string): boolean => {
    const path = pastedReviewAt(window.location.host, value);
    if (path !== null) navigate(path);
    return path !== null;
  };
  const pasteFromClipboard = async () => {
    try {
      const value = await navigator.clipboard.readText();
      setBlocked(false);
      if (value.trim() !== '' && !own(value)) paste(value);
    } catch {
      setBlocked(true);
      box.current?.focus();
    }
  };
  const goals = [...reviewers].sort((a, b) => GOALS.indexOf(a.mode ?? '') - GOALS.indexOf(b.mode ?? ''));
  const message = error?.at === 'link' && !props.elsewhere ? error.text : props.linkError ?? (blocked && text === '' ? p.pasteBlocked : null);

  return (
    <div className="page ph-home">
      <header>
        <div><h1>{p.title}</h1><div className="ph-original"><Original /><span>· {web.unofficial}</span></div></div>
        <PlayerSwitch players={players} onPlayers={onPlayers} />
      </header>

      <section className="ph-panel ph-form">
        <label htmlFor={`${id}log`}>{p.link}</label>
        <div className="ph-link">
          {/* A box of one line that keeps a pasted log's own lines. */}
          <textarea id={`${id}log`} ref={box} rows={1} value={text} spellCheck={false} autoCapitalize="off" autoCorrect="off"
            onPaste={e => { if (own(e.clipboardData.getData('text'))) e.preventDefault(); else onPaste(); }}
            onChange={e => { setBlocked(false); onChange(e.target.value); }} onBlur={() => setLeft(true)} />
          {canRead || busy === 'link'
            ? <button type="button" disabled={!canRead} onClick={read}><Fit>{busy === 'link' ? t.readingLink : t.readLink}</Fit></button>
            : <button type="button" onClick={() => void pasteFromClipboard()}><Fit>{p.paste}</Fit></button>}
        </div>
        {message === null ? <p className="sub">{p.sites}</p> : <p className="ph-error" role="alert">{message}</p>}
        {props.elsewhere && <a className="ph-soft" href={`${RIICHI_SITE}/`} target="_blank" rel="noopener noreferrer"
          onClick={() => { void navigator.clipboard?.writeText(text.trim()).catch(() => undefined); }}>{web.majsoulButton}</a>}
        {check.slot}

        <span id={`${id}seat`} className="ph-label">{p.seat}</span>
        <div className="ph-seats" role="group" aria-labelledby={`${id}seat`}>
          {Array.from({ length: logSeats }, (_, i) => (
            <button type="button" key={i} aria-pressed={seat === i} disabled={names === null} onClick={() => setSeat(i)}>
              <span>{t.winds[i]}</span><b>{names ? names[i] : '—'}</b>
            </button>
          ))}
        </div>

        <span id={`${id}goal`} className="ph-label">{p.goal}</span>
        <div className="ph-goals" role="group" aria-labelledby={`${id}goal`}>
          {goals.map(row => {
            const [name, goal] = modelDetails(row, t);
            return <button type="button" key={rowKey(row)} aria-pressed={reviewerChosen(row)} disabled={busy !== null} onClick={() => pickReviewer(row)}><Fit className="goal">{goal}</Fit><span>{name}</span></button>;
          })}
        </div>

        <button type="button" className="ph-main" disabled={!canReview} onClick={onReview}>{busy === 'review' ? t.sending : t.reviewStart}</button>
        {(error?.at === 'review' || props.startError !== null) && <p className="ph-error" role="alert">{error?.at === 'review' ? error.text : props.startError}</p>}
      </section>

      <HeldReviews navigate={navigate} />
      <a className="ph-outline" href={editor} onClick={e => { e.preventDefault(); navigate(editor); }}>{t.editorLink}</a>
      <p className="ph-rules">{web.rules}</p>
      <WebFooter navigate={navigate} />
    </div>
  );
}
