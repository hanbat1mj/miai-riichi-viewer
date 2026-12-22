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
import { useStrings } from '@miai/ui';
import { strings } from '../i18n';
import type { RiichiStrings } from '../i18n';
import { ModelBars, Tile } from './Tile';
import type { Bar } from './Tile';
import type { TileSize } from './Tile';
import { optionKey } from '../review/analysis';
import { clickedGap, discardSlots, handLine, hoveredSlots, slotsForMove } from './handInteraction';
import type { ClickedDiscard, ReviewHover } from './handInteraction';
import { percent } from './percent';
import { calledIndex, lineShift, openingSeat, tablePlace } from './replay';
import { ACROSS, seatsOf, windOf } from './seats';
import type { Meld, TableState, Word } from './replay';
import { followingDiscards, lossText, worthAgainst } from '../review/review';
import type { MjaiEvent, ReviewDecision, ReviewOption } from '../review/review';
import type { ModelOdds } from '../review/models';
import { sortTiles } from './tiles';

const WIND_INDEX: Record<string, number> = { E: 0, S: 1, W: 2, N: 3 };
const ROTATION = [0, -90, 180, 90];
/** Miai's odds on a move and, in its own box above them, what the move gives up against Miai's own on the game end's
 *  scale. The odds stay next to the move whether or not there is a loss to show. */
function OddsTip(props: { option: ReviewOption; pick: ReviewOption }): JSX.Element {
  const worth = worthAgainst(props.option, props.pick);
  return (
    <span className="od-tip">
      {worth !== null && <span className="od-p">{lossText(worth)}</span>}
      <span className="od-p">{percent(props.option.p)}</span>
    </span>
  );
}

/** Where a call, riichi or win is announced: over the caller's river, by seat relative to the viewer. */
const SPOT: [number, number][] = [[316, 417], [453, 280], [316, 143], [179, 280]];
const CALL_SLOTS = 10;

export type CallKey = 'chi' | 'pon' | 'kan' | 'kita' | 'riichi' | 'ron' | 'tsumo' | 'kyuushu' | 'skip';
/** The call block's priority order: each way to chi, each way to pon, kan, kita, riichi, ron or tsumo, skip. */
const ORDER: CallKey[] = ['chi', 'pon', 'kan', 'kita', 'riichi', 'ron', 'tsumo', 'kyuushu', 'skip'];

/** A live table's turn for the viewer: what it may play now, and where a pick goes. */
export interface LivePlay {
  /** Every legal move as the MJAI event it would be; empty while the viewer has nothing to choose. */
  options: MjaiEvent[];
  onPick: (index: number) => void;
  /** The discards a riichi would allow, and the riichi played with one of them. */
  riichiDiscards: MjaiEvent[];
  onRiichi: (discard: number) => void;
  arming: boolean;
  onArm: (on: boolean) => void;
  /** The call block's level to open on: a kind's ways (the debug page's frames); its first level when omitted. */
  level?: CallKey;
}

export interface BoardProps {
  state: TableState;
  viewer: number;
  names: string[];
  decision: ReviewDecision | null;
  /** The marks on the hand's tiles and the call block: Miai's odds as fills, Miai's choice and the played move
   *  framed. Off leaves only the share on hover. Drawn when omitted. */
  odds?: boolean;
  /** Every model's reading of this decision, in list order: their odds on each move as bars in place of the fill,
   *  drawn with the marks; empty where there is one model only. */
  models: ModelOdds[];
  open: boolean;
  hover?: ReviewHover | null;
  onHover?: (hover: ReviewHover | null) => void;
  /** The round's name in the centre opens the hands table, as its button does; a table without one shows the name alone. */
  onRound?: () => void;
  /** The count of tiles left opens the hand's turns; a table that has none shows the count alone. */
  onTurns?: () => void;
  /** At a live table: the hand's tiles and the call block are the viewer's moves. */
  live?: LivePlay;
  /** A simulation's tiles the record never showed (a belief's): the viewer's drawn tile, and each dora indicator. */
  believed?: { drawn: boolean; doras: boolean[] };
  /** The editor's: each tile's marks and what a click on it does. */
  edit?: BoardEdit;
  /** A review's riichi being looked into (its button pressed), where the review read its discards: the hand shows that
   *  riichi's own decision, as a live table's does while a riichi's discard is chosen. */
  declaring?: boolean;
  onDeclaring?: (on: boolean) => void;
  /** A review's river: a tile double-clicked goes to the step it was discarded on; a single click does nothing. */
  onRiverJump?: (at: number) => void;
  /** The viewer's concealed tiles sorted (the default), or in the order they came. */
  sorted?: boolean;
}

/** What the editor reads and does on the table: a discard by its event, a tile of the viewer's hand by its name, whether
 *  it is the drawn one and which copy of that name it is, a dora indicator by its place. The marks are class names. */
export interface BoardEdit {
  river: (at: number) => string;
  onRiver: (at: number) => void;
  /** A river tile double-clicked: the play back to the moment it was discarded. */
  onRiverJump?: (at: number) => void;
  /** A river tile right-clicked: its cut, from the hand or the drawn tile, the other way. */
  onRiverCut?: (at: number) => void;
  hand: (name: string, drawn: boolean, nth: number) => string;
  onHand: (name: string, drawn: boolean, nth: number) => void;
  /** A tile of the hand or the draw right-clicked: it is deleted, as the frame on it and Delete would. */
  onHandDelete: (name: string, drawn: boolean, nth: number) => void;
  dora: (i: number) => string;
  onDora: (i: number) => void;
  /** A seat's meld by its place among the seat's melds. */
  meld?: (seat: number, index: number) => string;
  onMeld?: (seat: number, index: number) => void;
  /** What a river tile's right click and double click do, shown under the pointer. */
  riverHint?: string;
}

/** An editor's place takes no focus from a press: the frame is its one mark, so no focus ring stands beside it. */
const keepFocus = (e: React.MouseEvent) => e.preventDefault();

function callKey(option: { event: MjaiEvent }): CallKey | null {
  const e = option.event;
  switch (e.type) {
    case 'chi': return 'chi';
    case 'pon': return 'pon';
    case 'daiminkan': case 'ankan': case 'kakan': return 'kan';
    case 'kita': return 'kita';
    case 'reach': return 'riichi';
    case 'hora': return e.actor === e.target ? 'tsumo' : 'ron';
    case 'ryukyoku': return 'kyuushu';
    case 'none': return 'skip';
    default: return null;
  }
}

/** One meld as the table lays it: the called tile sideways, an added kan's fourth tile laid on it, a closed kan with
 *  its two end tiles face down. The decision card and a hand's result draw theirs with the same; a result draws every
 *  kan `upright`, its four tiles side by side and only a closed one's ends face down, so four kans fit on one line. */
export function MeldTiles(props: { tiles: string[]; side: number | null; closed: boolean; added?: string; size?: TileSize; upright?: boolean }): JSX.Element {
  const last = props.tiles.length - 1;
  const size = props.size ?? 'tb';
  if (props.upright) {
    const tiles = props.added ? [...props.tiles, props.added] : props.tiles;
    return (
      <span className="meld">
        {tiles.map((name, j) => <Tile key={j} name={props.closed && (j === 0 || j === tiles.length - 1) ? undefined : name} size={size} />)}
      </span>
    );
  }
  return (
    <span className="meld">
      {props.tiles.map((name, j) => (j === props.side && props.added
        ? <span className="meld-stack" key={j}><Tile name={props.added} size={size} side /><Tile name={name} size={size} side /></span>
        : <Tile key={j} name={props.closed && (j === 0 || j === last) ? undefined : name} size={size} side={j === props.side} />
      ))}
    </span>
  );
}

/** A seat's melds, laid from the line's end inwards. */
function Melds(props: { melds: Meld[]; className: string; seat: number; edit?: BoardEdit }): JSX.Element {
  const edit = props.edit;
  return (
    <span className={props.className}>
      {/* A meld with no called tile is a closed kan. */}
      {props.melds.map((meld, i) => {
        const tiles = <MeldTiles tiles={meld.tiles} side={meld.side} closed={meld.side === null} added={meld.added} />;
        return (
          <React.Fragment key={i}>
            {edit?.onMeld
              ? <button type="button" className={`edit-meld ${edit.meld?.(props.seat, i) ?? ''}`} onMouseDown={keepFocus} onClick={() => edit.onMeld?.(props.seat, i)}>{tiles}</button>
              : tiles}
          </React.Fragment>
        );
      })}
    </span>
  );
}

/** The tiles of the meld a call makes, and which of them is the called one, laid sideways. */
export function meldOf(option: { event: MjaiEvent }): { tiles: string[]; side: number | null } {
  const e = option.event;
  if (e.type === 'ankan') return { tiles: sortTiles(e.consumed ?? []), side: null };
  if (e.type === 'kakan') return { tiles: sortTiles([...(e.consumed ?? []), e.pai ?? '']), side: null };
  const tiles = sortTiles(e.consumed ?? []);
  const side = calledIndex(e.actor ?? 0, e.target ?? 0, tiles.length + 1);
  tiles.splice(side, 0, e.pai ?? '');
  return { tiles, side };
}

/** A call drawn as the meld it makes: the called tile sideways on its source's side. */
export function MiniMeld(props: { option: { event: MjaiEvent } }): JSX.Element {
  const { tiles, side } = meldOf(props.option);
  return <span className="mini"><MeldTiles tiles={tiles} side={side} closed={props.option.event.type === 'ankan'} size="cm" /></span>;
}

function word(t: RiichiStrings, w: Word): string {
  return t[w];
}

export function Board(props: BoardProps): JSX.Element {
  const t = useStrings(strings);
  const { state: st, viewer, decision } = props;
  const odds = props.odds ?? true;
  const seats = seatsOf(st.players);
  const windAt = (s: number) => windOf(s, st.oya, st.players);
  const relOf = (s: number) => tablePlace(st, s, viewer);
  // Replace the full score when it changes. Translators can wrap the sign or digits in their own elements.
  const score = (n: number) => (
    <span key={`score-${n}`} className="sc">{n < 0 ? '−' : ''}{Math.floor(Math.abs(n) / 100)}<small>00</small></span>
  );
  // Over the centre box each other seat shows its gap to the viewer's points instead, as at the table.
  const [gaps, setGaps] = React.useState(false);
  const gap = (n: number) => (n === 0
    ? <span key="gap-0" className="sc gap">±0</span>
    : <span key={`gap-${n}`} className={`sc gap ${n > 0 ? 'pos' : 'neg'}`}>{n > 0 ? '+' : '−'}{Math.floor(Math.abs(n) / 100)}<small>00</small></span>);

  // Miai's read of the decision on this step: discards on the hand's tiles, everything else in the call block.
  const live = props.live;
  const clicked = React.useRef<ClickedDiscard | null>(null);
  const sorted = props.sorted ?? true;
  const drawn = st.drawn[viewer];
  const arming = live?.arming ?? false;
  const hand = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => {
    if (arming) hand.current?.querySelector<HTMLButtonElement>('button[data-discard]')?.focus();
  }, [arming]);
  const slots: {
    name: string; drawn: boolean; gap?: boolean; p?: number; pick?: boolean; played?: boolean;
    /** At a live table: the discard this tile is, or off when the viewer may discard but not this tile. */
    option?: number; off?: boolean;
  }[] = [];
  // On the viewer's discard the place the tile left stays open for the step: in the hand, or the drawn slot. A sorted
  // hand opens it at the copy clicked; one in the order the tiles came, where the table took its tile out, so that
  // nothing moves when it closes.
  const open = st.gap?.seat === viewer ? st.gap : null;
  const lastPai = st.lastDiscard === null ? '' : st.rivers[st.lastDiscard.seat][st.lastDiscard.index].pai;
  const gapIndex = open === null ? null : !sorted ? open.placed : live ? clickedGap(clicked.current, open.index, lastPai, st.at) : open.index;
  for (const name of handLine(st.hands[viewer], sorted, open === null ? null : gapIndex)) {
    slots.push(name === null ? { name: '', drawn: false, gap: true } : { name, drawn: false });
  }
  if (drawn !== null) slots.push({ name: drawn, drawn: true });
  else if (open !== null && gapIndex === null) slots.push({ name: '', drawn: true, gap: true });
  // At a live table each tile is the discard it would be, while the viewer may discard; a riichi being chosen
  // leaves only the tiles it allows.
  const discards = arming ? live?.riichiDiscards ?? [] : live?.options ?? [];
  const ownTurn = discards.some(e => e.type === 'dahai');
  if (ownTurn) {
    const choices = discardSlots(slots, discards);
    slots.forEach((slot, i) => {
      if (slot.gap) return;
      slot.option = choices[i];
      slot.off = choices[i] === undefined;
    });
  }
  const calls: { key: CallKey; option: ReviewOption; index: number }[] = [];
  // Miai's riichi, chi or pon looked into, where the review read the discard it leads to and the log did not take the
  // move: by the pointer on it (its button, Miai's card, its row) for a glance or by its button pressed to stay. Only the
  // tiles it may discard next stay lit, each filled to its chance once the move is made, the likeliest framed as Miai's;
  // the tiles a call takes are out of the hand by then. The plain discards' odds and the played move's frame wait.
  const hovered = props.hover ?? null;
  const following = decision === null ? [] : followingDiscards(decision);
  const leading = decision !== null && following.length > 0 ? decision.options[0] : undefined;
  const glanced = hovered !== null && hovered.slot === undefined && leading !== undefined && hovered.key === optionKey(leading.event);
  const declaring = leading !== undefined && (Boolean(props.declaring) || glanced);
  const shown = decision === null ? [] : declaring ? following : decision.options;
  const taken = declaring && leading.event.type !== 'reach' ? slotsForMove(slots, leading.event) : [];
  if (declaring) {
    const allowed = discardSlots(slots, shown.map(option => option.event));
    slots.forEach((slot, i) => { if (!slot.gap && !taken.includes(i)) slot.off = allowed[i] === undefined; });
  }
  if (decision) {
    const used = new Set<number>(taken);
    shown.forEach((option, index) => {
      const e = option.event;
      if (e.type !== 'dahai') return;
      const at = e.tsumogiri
        ? slots.findIndex(s => s.drawn)
        : slots.findIndex((s, j) => !s.drawn && s.name === e.pai && !used.has(j));
      if (at < 0) return;
      used.add(at);
      if (odds) Object.assign(slots[at], { p: option.p, pick: index === 0, played: !declaring && index === decision.played });
    });
    decision.options.forEach((option, index) => {
      const key = option.event.type === 'dahai' ? null : callKey(option);
      if (key !== null) calls.push({ key, option, index });
    });
    calls.sort((a, b) => ORDER.indexOf(a.key) - ORDER.indexOf(b.key) || a.index - b.index);
  }

  // With other models, every model's odds stand on each move as a bar, in list order, in place of the fill. A riichi
  // looked into shows the discards after it, not this decision's odds.
  const compared = odds && !declaring && props.models.length > 1;
  const oddsOn = (match: (option: ReviewOption) => boolean): Bar[] => props.models.map(model => ({
    current: model.current, p: model.options.find(match)?.p ?? 0,
  }));

  const lifted = hoveredSlots(slots, decision, hovered);
  // A call under the pointer lifts the tiles it takes. Their own odds are for discarding them, another move:
  // they stay hidden then, and the call's block shows the call's.
  const hoveredMove = hovered === null || hovered.slot !== undefined ? undefined
    : hovered.event ?? decision?.options.find(o => optionKey(o.event) === hovered.key)?.event;
  const liftedByCall = hoveredMove !== undefined && hoveredMove.type !== 'dahai';
  const callers = st.kind === 'declare' ? st.declared : st.actor === null ? [] : [st.actor];
  const edit = props.edit;
  const doraRow = [0, 1, 2, 3, 4].map(i => {
    const tile = <Tile key={i} name={st.doras[i]} size="cm" cls={[props.believed?.doras[i] ? 'believed' : '', edit ? edit.dora(i) : ''].join(' ').trim()} />;
    return edit && i < st.doras.length
      ? <button type="button" className="edit-tile" key={i} onMouseDown={keepFocus} onClick={() => edit.onDora(i)}>{tile}</button>
      : tile;
  });
  const meta = (
    <>
      <div className="sticks">
        <span className="stk"><i className="s100" />{st.honba}</span>
        <span className="stk"><i className="s1000" />{st.kyotaku}</span>
      </div>
      <span className="left">{t.left(st.left)}</span>
    </>
  );
  return (
    <>
      <div className="board">
        {seats.map(s => {
          const rel = relOf(s);
          const river = st.rivers[s];
          // Only the first two rows wrap. The third keeps all remaining discards.
          const rows = [river.slice(0, 6), river.slice(6, 12), river.slice(12)].filter(row => row.length > 0);
          // A discard is outlined on its own step only. On a claim of it the viewer's decision sits on that step,
          // so the discard and the move played are framed together; the viewer's own turn is a draw, not a discard.
          const latest = st.kind === 'discard' && st.lastDiscard?.seat === s ? st.lastDiscard.index : -1;
          const concealed: (string | null)[] = rel === 0 ? [] : sortTiles(st.hands[s]);
          const drawnHere = rel !== 0 && st.drawn[s] !== null ? st.drawn[s] : null;
          // The place a discard left, kept open for its step (null marks it): in the hand, or the drawn slot.
          const open = rel !== 0 && st.gap?.seat === s ? st.gap : null;
          if (open !== null && open.index !== null) concealed.splice(open.index, 0, null);
          const shown = props.open || st.faceUp[s];
          return (
            <div className="seat-group" style={{ transform: `rotate(${ROTATION[rel]}deg)` }} key={s}>
              <div className="river">
                {rows.map((row, r) => (
                  <div className="river-row" key={r}>
                    {row.map((tile, j) => {
                      const face = <Tile key={j} name={tile.pai} size="tb" side={tile.riichi}
                        cls={[tile.called ? 'dim' : '', tile.tsumogiri ? 'tsumogiri' : '', r * 6 + j === latest ? 'latest' : '',
                          edit ? edit.river(tile.at) : ''].join(' ')} />;
                      if (edit) {
                        return <button type="button" className="edit-tile" key={j} title={edit.riverHint} onMouseDown={keepFocus} onClick={() => edit.onRiver(tile.at)}
                          onDoubleClick={() => edit.onRiverJump?.(tile.at)}
                          onContextMenu={e => { e.preventDefault(); edit.onRiverCut?.(tile.at); }}>{face}</button>;
                      }
                      const jump = props.onRiverJump;
                      return jump
                        ? <button type="button" className="edit-tile river-tile" key={j} title={t.riverJumpHint} onMouseDown={keepFocus}
                          onDoubleClick={() => jump(tile.at)}>{face}</button>
                        : face;
                    })}
                  </div>
                ))}
              </div>
              {rel !== 0 && (
                <div className="opp-line" style={{ top: rel === ACROSS ? 519 : 558 }}>
                  <span className="conc" style={{ left: -lineShift(st.melds[s]) }}>
                    {concealed.map((name, i) => (name === null
                      ? <span key={i} className="t tb gap" aria-hidden="true" />
                      : <Tile key={i} name={shown ? name : undefined} size="tb" />))}
                    {open !== null && open.index === null && <span className="opp-drawn"><span className="t tb gap" aria-hidden="true" /></span>}
                    {drawnHere !== null && (
                      <span className="opp-drawn"><Tile name={shown ? drawnHere : undefined} size="tb" /></span>
                    )}
                  </span>
                  <Melds melds={st.melds[s]} className="melds" seat={s} edit={edit} />
                </div>
              )}
              <div className="plate"><span>{props.names[s]}</span></div>
              {st.players === 3 && (
                <div className="kita-cell">{Array.from({ length: st.kita[s] }, (_, i) => <Tile key={i} name="N" size="tb" />)}</div>
              )}
            </div>
          );
        })}
        <div className="center-box" onMouseEnter={() => setGaps(true)} onMouseLeave={() => setGaps(false)}>
          <div className="center-core">
            {props.onRound === undefined ? <div className="round-name">{t.round(WIND_INDEX[st.bakaze] ?? 0, st.kyoku)}</div>
              : <button type="button" className="round-name" onClick={props.onRound}>{t.round(WIND_INDEX[st.bakaze] ?? 0, st.kyoku)}</button>}
            <div className="dora-row">{doraRow}</div>
            {props.onTurns === undefined ? <div className="center-meta">{meta}</div>
              : <button type="button" className="center-meta" onClick={props.onTurns}>{meta}</button>}
          </div>
          {seats.map(s => (
            <div className="edge" style={{ transform: `rotate(${ROTATION[relOf(s)]}deg)` }} key={s}>
              {st.turn === s && st.kind !== 'end' && <div className="edge-turn" />}
              <div className="edge-label">
                <span className={windAt(s) === 0 ? 'wind dealer' : 'wind'}>{t.winds[windAt(s)]}</span>
                {gaps && s !== viewer ? gap(st.scores[s] - st.scores[viewer]) : score(st.scores[s])}
              </div>
              {st.riichi[s] && <div className="edge-stick"><i /></div>}
            </div>
          ))}
        </div>
      </div>
      {/* A hand's end is told by its settlement panel instead. */}
      {st.word !== null && st.kind !== 'end' && callers.map(caller => (
        <div className="callout" key={caller} style={{ left: SPOT[relOf(caller)][0], top: SPOT[relOf(caller)][1] }}>
          {word(t, st.word as Word)}
        </div>
      ))}
      <div className="board board-overlay">
        <div className={['self', props.live || declaring ? 'live' : ''].join(' ')} ref={hand}>
          {slots.map((slot, i) => {
            const nth = slots.slice(0, i).filter(other => other.name === slot.name && other.drawn === slot.drawn && !other.gap).length;
            const cls = ['choice', slot.drawn ? 'drawn' : '', slot.pick ? 'pick' : '', slot.played ? 'played' : '', slot.off ? 'off' : '', lifted.includes(i) ? 'on' : ''].join(' ');
            const matches = (o: ReviewOption) => o.event.type === 'dahai' && o.event.pai === slot.name && Boolean(o.event.tsumogiri) === slot.drawn;
            const discard = taken.includes(i) ? undefined : shown.find(matches);
            // Each discard has one representative. The drawn tile has its own copy index.
            const bars = compared && !slot.gap && nth === 0 ? oddsOn(matches) : undefined;
            const fills = bars !== undefined && (discard !== undefined || bars.some(bar => bar.p > 0))
              ? bars : slot.p === undefined ? undefined : [{ current: true, p: slot.p }];
            const face = slot.gap
              ? <span className="t hd gap" aria-hidden="true" />
              : <Tile name={slot.name} size="hd" bars={fills}
                cls={[slot.pick ? 'pick' : '', slot.drawn && props.believed?.drawn ? 'believed' : '',
                  edit && !slot.gap ? edit.hand(slot.name, slot.drawn, nth) : ''].join(' ').trim()} />;
            const option = slot.option;
            const content = <>{discard !== undefined && !liftedByCall && <OddsTip option={discard} pick={shown[0]} />}{face}</>;
            const enter = () => props.onHover?.({ key: slot.name, slot: i });
            const leave = () => props.onHover?.(null);
            return option !== undefined && props.live
              ? <button type="button" className={cls} key={i} data-discard={option}
                  onClick={() => {
                    clicked.current = { index: slot.drawn ? null : i, pai: slot.name, at: st.at };
                    if (arming) live?.onRiichi(option); else live?.onPick(option);
                  }}>{content}</button>
              : <button type="button" className={cls} key={i} aria-disabled={live !== undefined || undefined} onMouseEnter={enter} onMouseLeave={leave} onFocus={enter} onBlur={leave}
                  onMouseDown={edit ? keepFocus : undefined}
                  onClick={edit && !slot.gap ? () => edit.onHand(slot.name, slot.drawn, nth) : props.onHover && enter}
                  onContextMenu={edit && !slot.gap ? e => { e.preventDefault(); edit.onHandDelete(slot.name, slot.drawn, nth); } : undefined}>{content}</button>;
          })}
        </div>
        <Melds melds={st.melds[viewer]} className="self-melds melds" seat={viewer} edit={edit} />
      </div>
      {live && <LiveCalls state={st} options={live.options} onPick={live.onPick} ownTurn={ownTurn} level={live.level}
        arming={arming} onArm={live.onArm} />}
      {calls.length > 0 && (
        <div className="board board-overlay">
          <div className="calls">
            {Array.from({ length: Math.max(0, CALL_SLOTS - calls.length) }, (_, i) => <span key={`empty-${i}`} />)}
            {calls.slice(-CALL_SLOTS).map(({ key, option, index }) => {
              // A chi, pon or kan says its name when it is the only way to make it. Ways that would read
              // alike are drawn: a chi or pon as its meld, a kan as its word and its tile.
              const several = calls.filter(call => call.key === key).length > 1;
              const meld = ['chi', 'pon'].includes(key) && several;
              const kan = key === 'kan' && several;
              // Miai's riichi, chi or pon whose next discard the review read is pressed to look into it, and again to leave.
              const looks = option === leading && props.onDeclaring !== undefined;
              const point = () => props.onHover?.({ key: optionKey(option.event) });
              const bars = compared ? oddsOn(o => o.event.type !== 'dahai' && optionKey(o.event) === optionKey(option.event)) : [{ current: true, p: option.p }];
              return (
                <div className={`od-call${props.hover?.key === optionKey(option.event) || (looks && props.declaring) ? ' on' : ''}`} key={index}
                  onMouseEnter={point} onMouseLeave={() => props.onHover?.(null)}>
                  <OddsTip option={option} pick={decision!.options[0]} />
                  <button type="button" className={['odds', odds && index === 0 ? 'pick' : '', odds && index === decision?.played ? 'played' : ''].join(' ')}
                    aria-pressed={looks ? Boolean(props.declaring) : undefined} onClick={() => { point(); if (looks) props.onDeclaring!(!props.declaring); }}
                    onFocus={point} onBlur={() => props.onHover?.(null)}>
                    {odds && <ModelBars bars={bars} />}
                    {meld ? <MiniMeld option={option} /> : kan
                      ? <span className="od-head"><span>{t.kan}</span><Tile name={option.event.pai ?? option.event.consumed?.[0]} size="cm" /></span>
                      : <span>{t[key]}</span>}
                  </button>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </>
  );
}

/** A live table's call block, in two levels as Tenhou and Mahjong Soul play it: first one word per kind of call;
 *  a kind with several ways opens them in the same block, each drawn as the meld it makes, with Cancel in
 *  Skip's place. On the viewer's own turn Skip only puts the block away: a discard plays on. */
function LiveCalls(props: {
  state: TableState;
  options: MjaiEvent[]; onPick: (index: number) => void; ownTurn: boolean; level?: CallKey;
  /** Choosing a riichi's discard: the block holds only Cancel, in Skip's place. */
  arming: boolean; onArm: (on: boolean) => void;
}): JSX.Element | null {
  const t = useStrings(strings);
  const [kind, setKind] = React.useState<CallKey | null>(props.level === 'riichi' ? null : props.level ?? null);
  const [away, setAway] = React.useState(false);
  const riichi = React.useRef<HTMLButtonElement>(null);
  const wasArming = React.useRef(props.arming);
  React.useEffect(() => {
    if (wasArming.current && !props.arming) riichi.current?.focus();
    wasArming.current = props.arming;
  }, [props.arming]);
  // A new decision starts again at the first level.
  React.useEffect(() => {
    setKind(props.level === 'riichi' ? null : props.level ?? null);
    setAway(false);
  }, [props.options, props.level]);
  const ways = props.options.flatMap((event, index) => {
    const key = event.type === 'dahai' ? null : callKey({ event });
    return key === null ? [] : [{ key, event, index }];
  });
  if (ways.length === 0 || away) return null;
  const items: { key: string; label: React.ReactNode; primary: boolean; onClick: () => void }[] = [];
  if (props.arming) {
    items.push({ key: 'cancel', label: t.cancel, primary: false, onClick: () => props.onArm(false) });
  } else if (kind !== null) {
    for (const way of ways.filter(w => w.key === kind)) {
      const event = way.event;
      const call = event.target === undefined ? event : { ...event,
        actor: openingSeat(props.state, event.actor!), target: openingSeat(props.state, event.target) };
      items.push({ key: `way-${way.index}`, label: <MiniMeld option={{ event: call }} />, primary: false, onClick: () => props.onPick(way.index) });
    }
    items.push({ key: 'cancel', label: t.cancel, primary: false, onClick: () => setKind(null) });
  } else {
    for (const key of ORDER) {
      const of = ways.filter(w => w.key === key);
      if (of.length === 0) continue;
      items.push({
        key, label: t[key], primary: key === 'ron' || key === 'tsumo',
        onClick: () => {
          if (key === 'riichi') props.onArm(true);
          else if (of.length > 1) setKind(key);
          else props.onPick(of[0].index);
        },
      });
    }
    if (props.ownTurn) items.push({ key: 'skip', label: t.skip, primary: false, onClick: () => setAway(true) });
  }
  return (
    <div className="board board-overlay">
      <div className="calls live">
        {Array.from({ length: Math.max(0, CALL_SLOTS - items.length) }, (_, i) => <span key={`empty-${i}`} />)}
        {items.slice(-CALL_SLOTS).map(item => (
          <button type="button" key={item.key} ref={item.key === 'riichi' ? riichi : undefined}
            className={`action-btn${item.primary ? ' action-btn-primary' : ''}`} onClick={item.onClick}>
            {item.label}
          </button>
        ))}
      </div>
    </div>
  );
}
