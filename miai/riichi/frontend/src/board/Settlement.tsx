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
import { useLanguage, useStrings } from '@miai/ui';
import { MeldTiles } from './Board';
import { strings } from '../i18n';
import type { RiichiStrings } from '../i18n';
import { limitName, readOutcome, yakuName } from './outcome';
import type { WinOutcome } from './outcome';
import { gameWorth, tablePlace } from './replay';
import { finalOrder, seatsOf } from './seats';
import type { Meld, TableState } from './replay';
import type { GameRecord } from '../review/review';
import { Tile } from './Tile';
import { sortTiles } from './tiles';

/* A hand's end shows what ended it in one frame for a win, a draw and a nagashi mangan alike, as Tenhou
 * does, centred on the table: the title row (what, who, which hand), then for a win the hand, its yaku and
 * beside them the value and indicators, and last every seat's points with the change this end made, each
 * seat where it sits. A draw has only the title row and the seats: its tenpai hands lie face up on the
 * table. Each kind of frame keeps one size whatever it shows. */

const WIND_INDEX: Record<string, number> = { E: 0, S: 1, W: 2, N: 3 };
const SLOTS = [0, 1, 2, 3, 4];

/** A row of indicators; one that does not count (the ura dora of a win without riichi) keeps its place, unseen. */
function Indicators(props: { label: string; tiles: string[]; unseen?: boolean }): JSX.Element {
  return (
    <div className={`settle-indicators${props.unseen ? ' unseen' : ''}`} aria-hidden={props.unseen}>
      <span className="lab">{props.label}</span>
      {SLOTS.map(i => <Tile key={i} name={props.tiles[i]} size="cm" />)}
    </div>
  );
}

function HandTiles(props: { concealed: string[]; winning?: string; melds: Meld[] }): JSX.Element {
  return (
    <div className="settle-hand">
      <span className="conc">{sortTiles(props.concealed).map((name, i) => <Tile key={i} name={name} size="tb" />)}</span>
      {props.winning && <span className="won"><Tile name={props.winning} size="tb" /></span>}
      <span className="melds">
        {/* As the table draws them, but a kan as its four tiles side by side (a closed one's ends face down): four fit. */}
        {props.melds.map((meld, i) => (
          <MeldTiles key={i} tiles={meld.tiles} side={meld.side} closed={meld.side === null} added={meld.added}
            upright={meld.tiles.length === 4 || meld.added !== undefined} />
        ))}
      </span>
    </div>
  );
}

/** One line of the yaku list: the name and what it counts. */
function YakuRow(props: { name: string; count: string }): JSX.Element {
  return <div className="yaku"><span>{props.name}</span><span className="han">{props.count}</span></div>;
}

function signed(n: number): string {
  return n > 0 ? `+${n}` : n < 0 ? `−${-n}` : '';
}

function signedWorth(worth: number): string {
  const shown = Math.abs(worth).toFixed(2);
  return worth > 0 ? `+${shown}` : worth < 0 ? `−${shown}` : shown;
}

/** Every seat's name over a rule, and below it the points before this end and the change on one line, laid
 * out as the seats sit (Tenhou's cross): the viewer below, the seat across above, the others beside them. */
function SeatDeltas(props: { state: TableState; viewer: number; names: string[] }): JSX.Element {
  const st = props.state;
  const seats = seatsOf(st.players);
  const t = useStrings(strings);
  const deltas = st.deltas;
  const PLACES = ['bottom', 'right', 'top', 'left'];
  return (
    <div className="settle-seat-deltas">
      {seats.map(s => (
        <div className={`seat-delta ${PLACES[tablePlace(st, s, props.viewer)]}`} key={s}>
          <span className="who">{props.names[s]}</span>
          {/* The change's sign stands on the cell's centre line: the points end just left of it, the change
              starts on it, so every seat's numbers line up whatever their length. */}
          <span className="score">
            {!st.beforePayment
              ? <span className="num" role="img" aria-label={t.unknownScore}>–</span>
              : <span className="num">{st.beforePayment[s]}</span>}
            {deltas
              ? <span className={`change ${deltas[s] > 0 ? 'pos' : deltas[s] < 0 ? 'neg' : ''}`}>{signed(deltas[s]) || '±0'}</span>
              : <span className="change" role="img" aria-label={t.unknownChange}>–</span>}
          </span>
        </div>
      ))}
    </div>
  );
}

interface Value {
  /** Fu and han, or the limit's name. */
  count: string;
  points: string;
}

interface FrameProps {
  /** Which frame: each kind keeps its own size and its own title cells. */
  kind: 'win' | 'nagashi' | 'draw';
  title: string;
  state: TableState;
  viewer: number;
  names: string[];
  /** What the result is about, after the title; and, for a ron, who paid. */
  who?: string;
  from?: string;
  /** A win's frame: the hand row, the yaku and the value; a draw has none. Ura dora only for a winner in riichi. */
  win?: { hand: React.ReactNode; yaku: React.ReactNode; value: Value; ura: string[] | null };
}

function Frame(props: FrameProps): JSX.Element {
  const t = useStrings(strings);
  const st = props.state;
  return (
    <div className={`settle ${props.kind}`} role="group" aria-label={props.title}>
      <div className="settle-head">
        <span className="settle-word">{props.title}</span>
        <b>{props.who ?? ''}</b>
        {props.kind === 'win' && <span className="settle-from">{props.from !== undefined ? t.dealtIn(props.from) : ''}</span>}
        <span className="settle-round">{t.round(WIND_INDEX[st.bakaze] ?? 0, st.kyoku)}{st.honba ? t.honba(st.honba) : ''}</span>
      </div>
      {props.win && (
        <>
          {props.win.hand}
          <div className="settle-main">
            <div className="settle-yaku">{props.win.yaku}</div>
            <div className="settle-side">
              <div className="settle-value">
                <span className="count">{props.win.value.count}</span>
                <span className="points">{props.win.value.points}</span>
              </div>
              <Indicators label={t.doraLabel} tiles={st.doras} />
              <Indicators label={t.uraLabel} tiles={props.win.ura ?? []} unseen={props.win.ura === null} />
            </div>
          </div>
        </>
      )}
      <SeatDeltas state={st} viewer={props.viewer} names={props.names} />
    </div>
  );
}

function value(t: RiichiStrings, win: WinOutcome, language: Parameters<typeof limitName>[1]): Value {
  const paid = win.points;
  return {
    count: win.limit !== null ? limitName(win.limit, language)
      : win.fu !== null && win.han !== null ? t.fuHan(win.fu, win.han) : win.han !== null ? t.hanCount(win.han) : '',
    points: win.all ? t.pointsAll(paid) : paid,
  };
}

interface PanelProps {
  review: GameRecord;
  state: TableState;
  viewer: number;
}

/** A win: the winner's hand, the yaku, and the hand's value. */
export function WinPanel(props: PanelProps): JSX.Element {
  const t = useStrings(strings);
  const { language } = useLanguage();
  const { review, state: st } = props;
  const event = review.events[st.at];
  // The review's events passed the table's contract (`checkEvent`): a win names its seats, tile and hand.
  const winner = event.actor!;
  const from = event.target!;
  const outcome = readOutcome(review.results[st.hand], st.players);
  const win = outcome?.kind === 'win' ? outcome.wins.find(w => w.winner === winner) ?? null : null;
  return (
    <Frame kind="win" title={winner === from ? t.tsumo : t.ron} state={st} viewer={props.viewer} names={review.names} who={review.names[winner]}
      from={winner !== from ? review.names[from] : undefined}
      win={{
        hand: <HandTiles concealed={event.tehai!} winning={event.pai} melds={st.melds[winner]} />,
        yaku: (win?.yaku ?? []).map((yaku, i) => (
          <YakuRow key={i} name={yakuName(yaku.key, language)}
            count={yaku.han === undefined ? '' : yaku.han === null ? t.yakuman : t.hanCount(yaku.han)} />
        )),
        value: win ? value(t, win, language) : { count: '', points: '' },
        ura: st.riichi[winner] ? event.ura_markers ?? [] : null,
      }} />
  );
}

/** A nagashi mangan, laid out as a win: the river that made it where a hand would be, and its limit. */
export function NagashiPanel(props: PanelProps): JSX.Element {
  const t = useStrings(strings);
  const { language } = useLanguage();
  const { review, state: st } = props;
  const deltas = review.events[st.at].deltas!;
  const maker = Math.max(0, deltas.findIndex(d => d > 0));
  const paid = deltas.filter(d => d < 0).map(d => -d);
  const each = paid.every(p => p === paid[0])
    ? t.pointsAll(String(paid[0] ?? 0))
    : `${Math.min(...paid)}-${Math.max(...paid)}`;
  const mangan = limitName('満貫', language);
  return (
    <Frame kind="nagashi" title={t.nagashi} state={st} viewer={props.viewer} names={review.names} who={review.names[maker]}
      win={{
        hand: (
          <div className="settle-hand settle-river">
            {st.rivers[maker].map((tile, i) => <Tile key={i} name={tile.pai} size="cm" side={tile.riichi} />)}
          </div>
        ),
        yaku: <YakuRow name={yakuName('流し満貫', language)} count={mangan} />,
        value: { count: mangan, points: each },
        ura: null,
      }} />
  );
}

/** A draw: why the hand ended and how many were tenpai; the tenpai hands lie face up on the table. A
 * nagashi mangan's own draw names no tenpai: the nagashi is its next step. */
export function DrawPanel(props: PanelProps): JSX.Element {
  const t = useStrings(strings);
  const { review, state: st } = props;
  const event = review.events[st.at];
  const reason = event.reason ?? 'exhaustive';
  const tenpai = reason === 'exhaustive' && event.tehais ? event.tehais.filter(hand => hand !== null).length : null;
  return (
    <Frame kind="draw" title={t.drawReason(reason)} state={st} viewer={props.viewer} names={review.names} who={tenpai === null ? undefined : t.tenpaiCount(tenpai, st.players)} />
  );
}

/** The game's last step: every seat's place, final points and what the game was worth to it (`gameWorth`). */
export function FinalPanel(props: PanelProps): JSX.Element {
  const t = useStrings(strings);
  const { review, state: st } = props;
  const order = finalOrder(st.scores, review.events);
  return (
    <div className="settle final" role="group" aria-label={t.gameEnd}>
      <div className="settle-head"><span className="settle-word">{t.gameEnd}</span></div>
      <div className="standings">
        {order.map((s, rank) => {
          const worth = review.points_per_pt === null ? null : Math.round(gameWorth(review.place_points, review.points_per_pt, rank, st.scores[s]) * 100) / 100;
          return (
            <div className={`standing ${s === review.seat ? 'me' : ''}`} key={s}>
              <span className="rank">{t.place(rank + 1)}</span>
              <span className="who">{review.names[s]}</span>
              <span className="num">{st.scores[s]}</span>
              {worth !== null && <span className={`change ${worth > 0 ? 'pos' : worth < 0 ? 'neg' : ''}`}>{signedWorth(worth)}pt</span>}
            </div>
          );
        })}
      </div>
    </div>
  );
}
