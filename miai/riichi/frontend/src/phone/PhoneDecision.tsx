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
/** What stands under the table on a phone: the move made and Miai's, then Miai's ranking, or each tile's chance of
 *  dealing in or each move's of winning; at a hand's or the game's end, its result. */

import React from 'react';
import { PanelBoundary, useStrings } from '@miai/ui';
import { strings } from '../i18n';
import type { RiichiStrings } from '../i18n';
import { MeldTiles } from '../board/Board';
import { DrawPanel, FinalPanel, NagashiPanel, WinPanel } from '../board/Settlement';
import { Tile } from '../board/Tile';
import type { TileSize } from '../board/Tile';
import { placeNames } from '../board/live';
import { percent } from '../board/percent';
import { openingSeat, tablePlace } from '../board/replay';
import { seatsOf } from '../board/seats';
import { sortTiles } from '../board/tiles';
import { Fit } from '../Fit';
import { actionOf } from '../review/DecisionCard';
import { attackRows, defenceColumns, defenceRows, sum } from '../review/analysis';
import type { AnalysisRow } from '../review/analysis';
import { faultOf, followingDiscards, REWARD_UNIT, worthAgainst } from '../review/review';
import type { ReviewDecision, ReviewOption } from '../review/review';
import type { DecisionAt } from '../review/reviewStep';
import { phoneStrings } from './strings';
import type { PhoneStrings } from './strings';

/** The moves ranked, the played one always among them. */
const RANKED = 6;

/** What a move gives up, in hundredths of a pt. */
export function givenUp(loss: number): string {
  return `−${Math.max(0.01, Math.abs(loss)).toFixed(2)}pt`;
}

export function lossOf(d: ReviewDecision): number | null {
  const pick = d.options[0].reward, made = d.played === null ? null : d.options[d.played].reward;
  return pick === null || made === null ? null : (pick - made) / REWARD_UNIT;
}

/** A move in words: a discard by its tile, everything else by its name. */
export function moveName(t: RiichiStrings, option: ReviewOption): string {
  return option.event.type === 'dahai' ? t.tileName(option.event.pai!) : actionOf(t, option).verb;
}

/** A move's tiles: a call's whole meld, otherwise its one tile; a pass, a riichi or nine terminals has none. */
export function MoveTiles(props: { option: ReviewOption; size: TileSize; riichiWith?: string }): JSX.Element | null {
  const t = useStrings(strings);
  const action = actionOf(t, props.option);
  if (props.riichiWith) return <span className="ph-move"><Tile name={props.riichiWith} size={props.size} side /></span>;
  if (action.tiles.length === 0) return null;
  return (
    <span className="ph-move">
      {action.tiles.length === 3 ? <MeldTiles tiles={action.tiles} side={action.side} closed={action.closed} size="cm" /> : <Tile name={action.called} size={props.size} />}
    </span>
  );
}

function MoveCard(props: { kind: string; label: string; option: ReviewOption; next?: ReviewOption }): JSX.Element {
  const t = useStrings(strings);
  const { option, next } = props;
  const declares = option.event.type === 'reach';
  return (
    <div className={`ph-card ${props.kind}`}>
      <MoveTiles option={option} size="tb" riichiWith={declares ? next?.event.pai : undefined} />
      <span className="ph-card-words">
        <Fit className="lab">{props.label}</Fit>
        <Fit className="verb">{moveName(t, option)}{!declares && next && <small> → {t.tileName(next.event.pai!)}</small>}</Fit>
      </span>
    </div>
  );
}

function Cards(props: { d: ReviewDecision; open: boolean }): JSX.Element {
  const t = useStrings(strings);
  const p = useStrings(phoneStrings);
  const { d } = props;
  const pick = d.options[0], next = followingDiscards(d)[0];
  const miai = <MoveCard kind="miai" label={p.pick} option={pick} next={next} />;
  if (d.played === null) {
    return <div className="ph-cards">{!props.open && <div className="ph-card"><span className="ph-card-words"><span className="lab">{t.unknownMove}</span><Fit>{t.overridden}</Fit></span></div>}{miai}</div>;
  }
  if (d.played === 0) return <div className="ph-cards"><MoveCard kind="miai" label={d.matched === null ? p.pick : p.same} option={pick} /></div>;
  const fault = faultOf(d), loss = lossOf(d);
  const label = fault === 'big' ? t.bigBadMove : fault === 'bad' ? t.badMove : fault === 'doubtful' ? t.doubtfulMove : t.differs;
  return (
    <div className="ph-cards">
      <MoveCard kind={fault === 'bad' || fault === 'big' ? 'bad' : ''} label={loss === null ? label : `${label} ${givenUp(loss)}`} option={d.options[d.played]} />
      {miai}
    </div>
  );
}

function RowMove(props: { row: AnalysisRow }): JSX.Element {
  const t = useStrings(strings);
  const { row } = props;
  return (
    <span className="ph-row-move">
      {row.option ? <MoveTiles option={row.option} size="cm" /> : <Tile name={row.pai} size="cm" />}
      <Fit>{row.option ? moveName(t, row.option) : t.tileName(row.pai!)}</Fit>
    </span>
  );
}

function Ranking(props: { d: ReviewDecision }): JSX.Element {
  const p = useStrings(phoneStrings);
  const { d } = props;
  const fault = faultOf(d);
  return (
    <div className="ph-ranking">
      {attackRows(d, RANKED).slice(0, RANKED).map(row => {
        const worth = worthAgainst(row.option!, d.options[0]);
        const kind = row.pick ? 'pick' : row.played ? (fault === 'bad' || fault === 'big' ? 'bad' : 'played') : '';
        return (
          <div className={`ph-rank ${kind}`} key={row.key}>
            <RowMove row={row} />
            <span className="ph-bar"><i style={{ width: `${Math.max(1, 100 * row.p)}%` }} /></span>
            <span className="num">{percent(row.p)}</span>
            <span className="num loss">{row.pick ? p.best : worth === null ? '–' : givenUp(worth)}</span>
          </div>
        );
      })}
    </div>
  );
}

/** Chances in three columns, each cell tinted by its own. */
function Chances(props: { heads: string[]; rows: AnalysisRow[]; kind: 'deal' | 'win' }): JSX.Element {
  const used = props.heads.map((_, i) => props.rows.some(row => row.groups[i] != null));
  const heads = props.heads.filter((_, i) => used[i]);
  return (
    <div className={`ph-chances ${props.kind}`} style={{ '--columns': heads.length } as React.CSSProperties}>
      <div className="ph-chance"><span />{heads.map(head => <span className="head" key={head}>{head}</span>)}</div>
      {props.rows.filter(row => row.groups.length > 0).map(row => (
        <div className={`ph-chance${row.played ? ' played' : row.pick ? ' pick' : ''}`} key={row.key}>
          <RowMove row={row} />
          {row.groups.map((group, i) => {
            if (!used[i] || group === null) return null;
            const chance = sum(group);
            return <span className={`cell${chance >= .1 ? ' high' : ''}`} key={i}><i style={{ opacity: Math.min(.55, chance / .45) }} /><span>{percent(chance)}</span></span>;
          })}
        </div>
      ))}
    </div>
  );
}

/** The other seats' concealed tiles, a line each: shown when asked for, and where a draw lays them face up. */
function TheirHands(props: { at: DecisionAt; all: boolean; t: RiichiStrings; p: PhoneStrings }): JSX.Element | null {
  const { state: st, review } = props.at;
  const names = placeNames(st, st.players, review.seat, props.t);
  const seats = seatsOf(st.players).filter(s => s !== review.seat && (props.all || st.faceUp[s])).sort((a, b) => tablePlace(st, a, review.seat) - tablePlace(st, b, review.seat));
  if (seats.length === 0) return null;
  return (
    <div className="ph-their" role="group" aria-label={props.p.theirHands}>
      {seats.map(s => (
        <div key={s}>
          <span>{names[s]}</span>
          <span className="ph-their-tiles">
            {sortTiles(st.hands[s]).map((name, i) => <Tile key={i} name={name} size="tb" />)}
            {st.drawn[s] !== null && <span className="drawn"><Tile name={st.drawn[s]!} size="tb" /></span>}
          </span>
        </div>
      ))}
    </div>
  );
}

const TABS = ['ranking', 'dealIn', 'win'] as const;
export type AnalysisTab = typeof TABS[number];

export function PhoneDecision(props: { at: DecisionAt; step: number; openHands: boolean; tab: AnalysisTab; onTab: (tab: AnalysisTab) => void }): JSX.Element {
  const t = useStrings(strings);
  const p = useStrings(phoneStrings);
  const { at, tab } = props;
  const { state: st, attack: d } = at;
  const viewer = at.review.seat;
  // A hand's result names the seats by where they sit, as the table over it does; the game's, by their names.
  const review = st.kind === 'final' ? at.review : { ...at.review, names: placeNames(st, st.players, viewer, t) };
  const columns = React.useMemo(() => defenceColumns(openingSeat(at.state, viewer), at.state.players), [at, viewer]);
  const deals = React.useMemo(() => defenceRows(at.tiles, at.attack, at.tiles.length, columns).slice().sort((a, b) => b.total - a.total), [at, columns]);
  const their = <TheirHands at={at} all={props.openHands} t={t} p={p} />;
  const panel = { review, state: st, viewer };
  const settled = st.kind === 'end' ? (st.word === 'draw' ? <DrawPanel {...panel} /> : <WinPanel {...panel} />)
    : st.kind === 'nagashi' ? <NagashiPanel {...panel} /> : st.kind === 'final' ? <FinalPanel {...panel} /> : null;
  if (settled !== null) return <PanelBoundary name="settlement" shows={props.step}><div className="ph-settle">{settled}</div>{st.kind !== 'final' && their}</PanelBoundary>;
  if (d === null && at.tiles.length === 0) return <>{their}<p className="ph-none">{p.noChoice}</p></>;
  return (
    <PanelBoundary name="decision" shows={props.step}>
      {d === null ? <p className="ph-none">{p.noChoice}</p> : <Cards d={d} open={at.open} />}
      {their}
      <div className="ph-tabs" role="tablist">
        {TABS.map(name => <button type="button" role="tab" key={name} aria-selected={tab === name} onClick={() => props.onTab(name)}>{p[name]}</button>)}
      </div>
      {tab === 'dealIn' ? <Chances kind="deal" heads={[t.previousSeat, t.oppositeSeat, t.nextSeat]} rows={deals} />
        : d === null ? null
          : tab === 'win' ? <Chances kind="win" heads={[t.riichi, t.dama, t.called]} rows={attackRows(d, RANKED).slice(0, RANKED)} />
            : <Ranking d={d} />}
    </PanelBoundary>
  );
}
