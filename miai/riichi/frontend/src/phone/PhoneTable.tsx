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
/** The table on a phone: every seat's river round the centre box, the melds in the corners, the viewer's hand under it
 *  and the hand's marks on a line. The other seats' concealed tiles stand below it when asked for (PhoneDecision). */

import React from 'react';
import { useStrings } from '@miai/ui';
import { strings } from '../i18n';
import { MeldTiles } from '../board/Board';
import { Tile } from '../board/Tile';
import { handLine } from '../board/handInteraction';
import { placeNames } from '../board/live';
import { tablePlace } from '../board/replay';
import type { Replay, RiverTile, TableState } from '../board/replay';
import { seatsOf, windOf } from '../board/seats';
import { faultOf, lossText, REWARD_UNIT } from '../review/review';
import type { Fault, ReviewDecision } from '../review/review';
import type { DecisionAt } from '../review/reviewStep';

const WIND_INDEX: Record<string, number> = { E: 0, S: 1, W: 2, N: 3 };
const PLACES = ['me', 'right', 'across', 'left'];
/** The table is drawn at this size and scaled to the window. */
export const TABLE = { width: 390, height: 320 };
const TILE = { width: 22, height: 30 };
/** A river's row may reach this far before its tiles close up. */
const RIVER_ROOM = 156;

function RiverRow(props: { row: RiverTile[]; latest: number }): JSX.Element {
  const width = props.row.reduce((sum, tile) => sum + (tile.riichi ? TILE.height : TILE.width), 0);
  const lap = Math.max(0, width - RIVER_ROOM) / Math.max(1, props.row.length - 1);
  return (
    <div className="ph-river-row" style={lap > 0 ? { '--lap': `${-lap}px` } as React.CSSProperties : undefined}>
      {props.row.map((tile, i) => <Tile key={tile.at} name={tile.pai} size="tb" side={tile.riichi}
        cls={[tile.called ? 'dim' : '', tile.tsumogiri ? 'tsumogiri' : '', i === props.latest ? 'latest' : ''].filter(Boolean).join(' ')} />)}
    </div>
  );
}

export function PhoneTable(props: { state: TableState; viewer: number; scale: number; onStep: (by: 1 | -1) => void }): JSX.Element {
  const t = useStrings(strings);
  const { state: st, viewer, scale } = props;
  const names = placeNames(st, st.players, viewer, t);
  const doras = st.doras.length > 4 ? ' many' : '';
  return (
    <div className="ph-table" style={{ height: TABLE.height * scale }}
      onClick={e => {
        const box = e.currentTarget.getBoundingClientRect();
        props.onStep(e.clientX - box.left < box.width / 3 ? -1 : 1);
      }}>
      <div className="ph-board" style={{ transform: `translateX(-50%) scale(${scale})` }}>
        {seatsOf(st.players).map(s => {
          const place = PLACES[tablePlace(st, s, viewer)];
          const river = st.rivers[s];
          const latest = st.kind === 'discard' && st.lastDiscard?.seat === s ? st.lastDiscard.index : -1;
          const wind = windOf(s, st.oya, st.players);
          return (
            <React.Fragment key={s}>
              <div className={`ph-river ${place}`}>
                {[river.slice(0, 6), river.slice(6, 12), river.slice(12)].map((row, r) => row.length > 0 && <RiverRow key={r} row={row} latest={latest - r * 6} />)}
              </div>
              <div className={`ph-corner ${place}`}>
                <span>{names[s]}</span>
                <div className="ph-melds">
                  {st.melds[s].map((meld, i) => <MeldTiles key={i} tiles={meld.tiles} side={meld.side} closed={meld.side === null} added={meld.added} />)}
                  {st.kita[s] > 0 && <span className="meld">{Array.from({ length: st.kita[s] }, (_, i) => <Tile key={i} name="N" size="tb" />)}</span>}
                </div>
              </div>
              <div className={`ph-score ${place}${st.turn === s && st.kind !== 'end' ? ' turn' : ''}`}>
                <span className={wind === 0 ? 'dealer' : ''}><i>{t.winds[wind]}</i> {st.scores[s].toLocaleString('en-US')}</span>
                {st.riichi[s] && <em>{t.riichi}</em>}
              </div>
            </React.Fragment>
          );
        })}
        <div className="ph-center">
          <b>{t.round(WIND_INDEX[st.bakaze] ?? 0, st.kyoku)}</b>
          {(st.honba > 0 || st.kyotaku > 0) && <span className="ph-sticks"><i className="s100" />{st.honba}<i className="s1000" />{st.kyotaku}</span>}
          <span>{t.left(st.left)}</span>
          <span className={`ph-doras${doras}`}>{st.doras.map((name, i) => <Tile key={i} name={name} size="cm" />)}</span>
        </div>
      </div>
    </div>
  );
}

/** The viewer's tiles, the drawn one apart: a green bar over Miai's discard, a red or grey one over the discard made. */
export function PhoneHand(props: { at: DecisionAt }): JSX.Element {
  const { state: st, decision: d, review } = props.at;
  const seat = review.seat;
  const drawn = st.drawn[seat];
  const slots = handLine(st.hands[seat], true, null).map(name => ({ name: name!, drawn: false }));
  if (drawn !== null) slots.push({ name: drawn, drawn: true });
  const find = (index: number | null | undefined): number => {
    const e = d === null || index === null || index === undefined ? undefined : d.options[index].event;
    if (e?.type !== 'dahai') return -1;
    const own = slots.findIndex(slot => slot.name === e.pai && slot.drawn === Boolean(e.tsumogiri));
    return own >= 0 ? own : slots.findIndex(slot => slot.name === e.pai);
  };
  const pick = find(0), made = find(d?.played);
  const fault = d === null ? null : faultOf(d);
  return (
    <div className="ph-hand">
      {slots.map((slot, i) => (
        <span key={i} className={[slot.drawn ? 'drawn' : '', i === pick ? 'pick' : i === made ? (fault === 'doubtful' || fault === null ? 'differs' : 'bad') : ''].filter(Boolean).join(' ')}>
          <Tile name={slot.name} size="hd" />
        </span>
      ))}
    </div>
  );
}

const CATCH = 14;
const FAULTS: readonly Fault[] = ['doubtful', 'bad', 'big'];

/** The hand on the table on one line: a place for each stop, a mark on every move that is not Miai's. A press or a drag
 *  goes to the stop under the finger. */
export function PhoneTimeline(props: { view: Replay; viewer: number; byStep: ReadonlyMap<number, ReviewDecision>; stops: readonly number[]; step: number; onGo: (step: number) => void }): JSX.Element {
  const t = useStrings(strings);
  const { view, byStep, step } = props;
  const hand = view.steps[step].hand;
  const stops = React.useMemo(() => props.stops.filter(at => view.steps[at].hand === hand && view.steps[at].kind !== 'final'), [view, props.stops, hand]);
  const last = Math.max(1, stops.length - 1);
  const names: Record<Fault, string> = { doubtful: t.doubtfulMove, bad: t.badMove, big: t.bigBadMove };
  const marks = stops.flatMap((at, i) => {
    const d = byStep.get(at), fault = d ? faultOf(d) : null;
    return fault === null ? [] : [{ i, fault }];
  });
  // The seat's draws so far, the turn a player counts.
  const turnOf = (at: number) => Math.max(1, view.steps.slice(view.hands[hand].start, at + 1).filter(s => s.kind === 'draw' && s.actor === props.viewer).length);
  const next = stops.findIndex(at => at >= step);
  const place = next <= 0 ? (next < 0 ? last : 0) : stops[next] === step ? next : next - 1 + (step - stops[next - 1]) / (stops[next] - stops[next - 1]);
  const track = React.useRef<HTMLDivElement>(null);
  const pressed = React.useRef<number | null>(null);
  const dragging = React.useRef(false);
  const go = (clientX: number, catching: boolean) => {
    const box = track.current!.getBoundingClientRect();
    const x = clientX - box.left;
    const near = catching ? marks.map(mark => ({ i: mark.i, off: Math.abs(mark.i / last * box.width - x) })).filter(mark => mark.off <= CATCH).sort((a, b) => a.off - b.off)[0] : undefined;
    const to = stops[near?.i ?? Math.min(last, Math.max(0, Math.round(x / box.width * last)))];
    if (to !== undefined && to !== step) props.onGo(to);
  };
  const describe = (): string => {
    const d = byStep.get(step), fault = d ? faultOf(d) : null;
    if (!d || fault === null || d.played === null) return t.timelineTurn(turnOf(step));
    const pick = d.options[0].reward, made = d.options[d.played].reward;
    return `${t.timelineTurn(turnOf(step))} · ${names[fault]}${pick === null || made === null ? '' : ` ${lossText((pick - made) / REWARD_UNIT)}pt`}`;
  };
  return (
    <div className="ph-timeline">
      <span>{t.timelineTurn(turnOf(step))}</span>
      <div className="ph-track" ref={track} role="slider" tabIndex={0} aria-label={t.timeline} aria-valuemin={0} aria-valuemax={last} aria-valuenow={Math.round(place)} aria-valuetext={describe()}
        onPointerDown={e => {
          if (e.button !== 0) return;
          e.currentTarget.setPointerCapture(e.pointerId);
          pressed.current = e.clientX;
          go(e.clientX, true);
        }}
        onPointerMove={e => {
          if (pressed.current === null) return;
          if (Math.abs(e.clientX - pressed.current) > 4) dragging.current = true;
          if (dragging.current) go(e.clientX, false);
        }}
        onPointerUp={() => { pressed.current = null; dragging.current = false; }}
        onPointerCancel={() => { pressed.current = null; dragging.current = false; }}>
        <i className="line" />
        {FAULTS.map(fault => marks.filter(mark => mark.fault === fault).map(mark => <i key={mark.i} className={`dot ${fault}`} style={{ left: `${mark.i / last * 100}%` }} />))}
        <i className="now" style={{ left: `${place / last * 100}%` }} />
      </div>
    </div>
  );
}
