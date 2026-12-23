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
import {
  ActionWithError,
  HomeHeader,
  LanguagePicker,
  ThemeCorner,
  useStrings,
} from '@miai/ui';
import { tableRequest } from '../api';
import { useRequestCheck } from '../requestCheck';
import { desktop } from '../desktop';
import type { Comparison } from '../desktop';
import { askLocalReviews, askLocalRoom } from '../comparisons';
import { modelRows, reviewName } from '../modelList';
import { ModelChoices } from './ModelChoices';
import type { LibraryEntry } from '../library';
import { strings } from '../i18n';
import { reviewerLabels } from '../reviewerLabels';
import { readReviewLog, RIICHI_SITE } from '../recordLink';
import { Fit } from '../Fit';
import { standardModels, useHome } from '../useHome';
import type { HomeModels, HomeProps } from '../useHome';
import { pastedReviewAt } from '../review/review';
import type { Players } from '../review/review';
import { WEB } from '../web/edition';
import { webStrings } from '../web/strings';
import { Original, WebFooter, useServerOff } from '../web/Web';
import { HeldReviews } from '../web/HeldReviews';
import PlayerSwitch from './PlayerSwitch';
import { PhoneHome } from '../phone/PhoneHome';
import { usePhone } from '../phone/usePhone';

interface ModelList {
  revision: string;
  comparisons: Record<Players, Comparison[]>;
}

function desktopModels(list: ModelList | null): HomeModels {
  return {
    rows: players => list === null ? [] : modelRows(list.comparisons[players], players),
    select: (keys, key) => keys.includes(key) ? keys.filter(each => each !== key) : [...keys, key],
    play(players, length, opponent, name, headers) {
      const { revision, comparisons } = list!;
      const mode = comparisons[players][opponent.index].mode;
      return askLocalRoom(revision, opponent.index, tableRequest(players, length, mode, name), headers);
    },
    review(players, log, seat, rows, selected, headers) {
      const { revision, comparisons } = list!;
      const items = comparisons[players];
      const chosen = selected.map(row => ({
        index: row.index, mode: items[row.index].mode, name: reviewName(rows, row), external: row.slot.protocol === 'miai',
      }));
      return askLocalReviews(revision, chosen, { log, seat }, headers);
    },
  };
}

const NAME_LENGTH = 16;

export default function Home(props: HomeProps): JSX.Element {
  const t = useStrings(strings);
  const web = useStrings(webStrings);
  const serverOff = useServerOff(WEB);
  const { library } = useStrings(reviewerLabels);
  // The desktop's model lists, read again whenever the window comes back to the front: another window may change them.
  const [list, setList] = React.useState<ModelList | null>(null);
  const [listFailed, setListFailed] = React.useState(false);
  React.useEffect(() => {
    if (!desktop) return undefined;
    const bridge = desktop;
    let live = true;
    const read = () => bridge.models().then(
      models => { if (live) { setList({ revision: models.comparisonRevision, comparisons: models.comparisons }); setListFailed(false); } },
      () => { if (live) setListFailed(true); });
    void read();
    window.addEventListener('focus', read);
    return () => { live = false; window.removeEventListener('focus', read); };
  }, []);
  const home = useHome(WEB ? { ...props, tab: 'review' } : props, useRequestCheck, readReviewLog, desktop ? desktopModels(list) : standardModels);
  const phone = usePhone();
  const {
    check, playCheck, record, editor, majsoulDisabled, unread,
    name, setName, players, onPlayers, length, setLength, starting, playError, onPlay,
    playRows, opponentRow, pickOpponent, seatLabel, logSeats, names, reviewers, reviewerChosen, pickReviewer, canReview, onReview,
    services,
  } = home;
  const { tab, onTab, text, kind, seat, setSeat, busy, error, setLeft, onPaste, onChange, canRead, read, openGame } = record;
  // The web edition has no tables. A Mahjong Soul link its window cannot read now is the official site's to read.
  const reviewTab = WEB || tab === 'review';
  const majsoulElsewhere = WEB && kind === 'majsoul' && (services?.majsoul_links !== true || error?.at === 'link');
  const linkError = unread ?? (majsoulElsewhere ? web.majsoul : kind === 'majsoul' && majsoulDisabled ? t.majsoulLogOnly : null);
  const preparing = desktop !== undefined && list === null && !listFailed;
  const listError = desktop !== undefined && listFailed ? t.botReadError : serverOff ? web.serverOff : null;

  // A game opened from the desktop library: its history entry names it (Library.tsx), and it loads as pasted JSON
  // does, its size setting the seats. Back and Forward to this entry mount the page again and load it again.
  React.useEffect(() => {
    if (!desktop) return;
    const libraryGame = (window.history.state as { libraryGame?: Pick<LibraryEntry, 'id'> } | null)?.libraryGame;
    if (libraryGame === undefined) return;
    void openGame(desktop.gameLog(libraryGame.id));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per mount, that is per history entry; a language change must not reload it
  }, []);

  if (phone) {
    return <PhoneHome home={home} navigate={props.navigate} elsewhere={majsoulElsewhere} startError={listError}
      linkError={error?.at === 'link' && majsoulElsewhere ? `${error.text} ${web.majsoul}` : linkError} />;
  }

  return (
    <div className="page page-home">
      <div className="riichi-home-heading">
        <HomeHeader title={<>{t.homeTitle}<span className="beta-badge">{WEB ? web.unofficial : t.localEdition}</span></>} />
        <PlayerSwitch players={players} onPlayers={onPlayers} />
      </div>

      {WEB && <Original />}

      {!WEB && <div className="choices home-tabs" role="group" aria-label={t.homeTabs}>
        <button type="button" aria-pressed={tab === 'review'} onClick={() => onTab('review')}>{t.tabReview}</button>
        <button type="button" aria-pressed={tab === 'play'} onClick={() => onTab('play')}>{t.tabPlay}</button>
      </div>}

      {!WEB && <section className="card-panel" hidden={tab !== 'play'}>
        <label className="field">
          <span>{t.displayName}</span>
          <input type="text" value={name} maxLength={NAME_LENGTH} placeholder={t.player} spellCheck={false} onChange={e => setName(e.target.value)} />
        </label>
        <div className="field">
          <div className="choices" role="group" aria-label={t.gameLength}>
            <button type="button" aria-pressed={length === 'single'} onClick={() => setLength('single')}>{t.singleHand}</button>
            <button type="button" aria-pressed={length === 'east'} onClick={() => setLength('east')}>{t.eastOnly}</button>
            <button type="button" aria-pressed={length === 'hanchan'} onClick={() => setLength('hanchan')}>{t.hanchan}</button>
          </div>
        </div>
        <div className="field">
          <ModelChoices preparing={preparing} label={t.opponents} rows={playRows} chosen={row => row === opponentRow} onPick={pickOpponent} disabled={starting} />
          <p className="home-block-hint">{players === 4 ? t.rulesLine : t.rulesLineThree}</p>
        </div>
        <div className="link-anchor">
          <ActionWithError error={playError ?? listError}>
            <button type="button" className="primary-button" disabled={starting || opponentRow === undefined} onClick={onPlay}>
              {starting ? t.starting : t.playStart}
            </button>
          </ActionWithError>
          {playCheck.slot}
        </div>
      </section>}

      <section className="card-panel" hidden={!reviewTab}>
        <label className="field">
          <span>{t.gameLog}</span>
          <textarea rows={2} value={text} spellCheck={false} placeholder={majsoulDisabled ? t.tenhouReviewHint : t.reviewHint}
            onPaste={e => {
              // One of this site's own reviews opens where it is.
              const own = WEB ? pastedReviewAt(window.location.host, e.clipboardData.getData('text')) : null;
              if (own === null) onPaste();
              else {
                e.preventDefault();
                props.navigate(own);
              }
            }} onChange={e => onChange(e.target.value)} onBlur={() => setLeft(true)} />
        </label>
        {/* Always in its place: usable only for a link not read yet. The check opens under it when needed. */}
        <div className="log-actions">
          {desktop && <a className="secondary-button" href="/library" onClick={e => { e.preventDefault(); props.navigate('/library'); }}>{library}</a>}
          <ActionWithError error={error?.at !== 'link' ? linkError : majsoulElsewhere ? `${error.text} ${web.majsoul}` : error.text}>
            <button type="button" className="secondary-button" disabled={!canRead} onClick={read}>
              {busy === 'link' ? t.readingLink : t.readLink}
            </button>
          </ActionWithError>
          {majsoulElsewhere && (
            <a className="secondary-button" href={RIICHI_SITE + '/'} target="_blank" rel="noopener noreferrer"
              onClick={() => { void navigator.clipboard?.writeText(text.trim()).catch(() => undefined); }}><Fit>{web.majsoulButton}</Fit></a>
          )}
          <a className="secondary-button" href={editor} onClick={e => { e.preventDefault(); props.navigate(editor); }}>{t.editorLink}</a>
          {check.slot}
        </div>
        <div className="field">
          <span id={seatLabel}>{t.player}</span>
          <div className="choices" role="group" aria-labelledby={seatLabel}>
            {Array.from({ length: logSeats }, (_, i) => (
              <button type="button" key={i} title={names?.[i]} aria-pressed={seat === i} disabled={names === null} onClick={() => setSeat(i)}>
                <span className="choices-tag">{t.winds[i]}</span>
                <span>{names ? names[i] : '—'}</span>
              </button>
            ))}
          </div>
        </div>
        <div className="field">
          <ModelChoices preparing={preparing} label={t.models} rows={reviewers} chosen={reviewerChosen} onPick={pickReviewer} disabled={busy !== null} />
        </div>
        {WEB && <p className="home-block-hint">{web.rules}</p>}
        <ActionWithError error={error?.at === 'review' ? error.text : listError}>
          <button type="button" className="primary-button" disabled={!canReview} onClick={onReview}>
            {busy === 'review' ? t.sending : t.reviewStart}
          </button>
        </ActionWithError>
      </section>

      {WEB && <HeldReviews navigate={props.navigate} />}

      {WEB ? <WebFooter navigate={props.navigate} /> : !desktop && (
        <footer className="home-footer">
          <LanguagePicker />
          <ThemeCorner />
        </footer>
      )}
    </div>
  );
}
