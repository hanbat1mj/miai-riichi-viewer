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
import { copyEvents } from '../board/replay.js';
import type { MjaiEvent } from '../review/review.js';
import { HIDDEN, kindOf } from '../board/tiles.js';
import { EMPTY, HONOURS, playEvents, playersOf, rulesOf, viewOf } from './record.js';
import type { Call, Position } from './record.js';
import type { Target } from './frame.js';
import { addedOn, drawVisible, forcedCut, handSize, fourthOf, fourOf, isSuited, nextDiscarder, numberOf, oyaOf, riichiAllowed, suitOf } from './view.js';
import type { RoundFields } from './view.js';
import { payments, beginTurn, acceptDiscard, revealOutstanding } from './order.js';
import { concealed, dealSlotOf, EditSources, fieldRecord, historyThrough } from './sources.js';

/** A call's tiles once its called tile becomes `pai`: a chi's run moves with it, a pon or kan becomes of its kind. */
function calledAs(call: Call, was: string, pai: string): string[] {
  if (call.kind !== 'chi') {
    const tiles = fourOf(kindOf(pai));
    tiles.splice(tiles.indexOf(pai), 1);
    const consumed = call.tiles.slice(0, -1).map(tile => {
      const preferred = tile.endsWith('r') ? `${kindOf(pai)}r` : kindOf(pai);
      const at = tiles.indexOf(preferred);
      return tiles.splice(at < 0 ? 0 : at, 1)[0];
    });
    return [...consumed, pai];
  }
  if (!isSuited(pai) || suitOf(pai) !== suitOf(was)) return call.tiles;
  const shift = numberOf(pai) - numberOf(was);
  return call.tiles.map((tile, index) => {
    if (index === call.tiles.length - 1) return pai;
    const number = numberOf(tile) + shift;
    return `${number}${suitOf(tile)}${number === 5 && tile.endsWith('r') ? 'r' : ''}`;
  });
}
/** Delete on a place: a hand, draw or indicator tile is to be chosen again; any step of the play goes with the play
 *  after it, back to the event before it (an added kan leaves its pon, a call leaves its discard lying). */
export function removeAt(p: Position, target: Target): Position {
  switch (target.kind) {
    case 'hand': case 'drawn': case 'dora': return setTile(p, target, EMPTY);
    case 'next': return p;
    case 'step': {
      const step = viewOf(p).play[target.k];
      if (step === undefined) return p;
      if (step.kind === 'discard' && step.call !== null) {
        const added = addedOn(p, target.k);
        return added === null ? jumpTo(p, target.k) : historyThrough(p, playEvents(p.events)[added] - 1);
      }
      return historyThrough(p, playEvents(p.events)[target.k] - 1);
    }
  }
}

/** Delete, one rule for the framed place: what is there goes (`removeAt`); at the "?" where the play goes on, the play's
 *  last step (`back`). */
export const deleteAt = (p: Position, target: Target): Position => (target.kind === 'next' ? back(p) : removeAt(p, target));

/** Back one play, including a pending declaration or the call on a discard. */
export function back(p: Position): Position {
  const position = viewOf(p);
  if (position.riichiNext) return setRiichiNext(p, false);
  const k = position.play.length - 1;
  if (k < 0) return p;
  return removeAt(p, { kind: 'step', k });
}

/** Back to the moment a discard was made: the play after it goes, and the call on it; it is the play's last again. */
export function jumpTo(p: Position, k: number): Position {
  return viewOf(p).play[k]?.kind === 'discard' ? historyThrough(p, playEvents(p.events)[k]) : p;
}

/** Clear to the opening deal and the dealer's first draw, if it has happened. */
export const clearPlay = (p: Position) => historyThrough(p, p.events[2]?.type === 'tsumo' ? 2 : 1);

/** The game's settings: its length and Miai's mode. */
export const setGame = (p: Position, game: { east?: boolean; mode?: Position['mode'] }): Position => ({ ...p, ...game });
/** Tiles typed or pasted as mpsz: digits then their suit; 0 is the red five; 1z..7z are East, South, West, North,
 *  White, Green, Red. Anything else is skipped. */
export function parseTiles(text: string): string[] {
  const tiles: string[] = [];
  let digits: string[] = [];
  for (const c of text) {
    if (c >= '0' && c <= '9') { digits.push(c); continue; }
    const suit = c.toLowerCase();
    if (suit === 'm' || suit === 'p' || suit === 's') tiles.push(...digits.map(d => (d === '0' ? `5${suit}r` : `${d}${suit}`)));
    else if (suit === 'z') tiles.push(...digits.filter(d => d >= '1' && d <= '7').map(d => HONOURS[Number(d) - 1]));
    digits = [];
  }
  return tiles;
}

/** Write the tile at the framed place, updating its concealed source or called meld as needed.
 * At the river "?", append the next discard. */
export function setTile(p: Position, target: Target, pai: string, tsumogiri?: boolean): Position {
  const view = viewOf(p);
  const k = target.kind === 'step' ? target.k : view.play.length;
  const forced = forcedCut(p, k);
  if (tsumogiri && forced === false && (target.kind === 'next' || target.kind === 'step')) return p;
  if (target.kind === 'dora') {
    const events = fieldRecord(p);
    [events[1], ...events.filter(e => e.type === 'dora')][target.index].dora_marker = pai;
    payments(events);
    return { ...p, events };
  }
  const edit = new EditSources(p);
  const events = edit.events;
  switch (target.kind) {
    case 'hand':
      edit.handTile(target.index, pai, handSize(p));
      break;
    case 'drawn': {
      if (pai === EMPTY && edit.drawn === null) return p;
      const last = view.play[view.play.length - 1];
      if (pai === EMPTY && last?.kind === 'discard' && last.call === null && edit.drawn) {
        edit.dropDraw();
      } else {
        beginTurn(edit, p.seat);
        edit.nameDraw(pai);
      }
      break;
    }
    case 'next': {
      const actor = nextDiscarder(p);
      beginTurn(edit, actor);
      if (actor === p.seat) edit.setDrawAside();
      revealOutstanding(events, ['daiminkan', 'kakan']);
      edit.spend(events.length, { type: 'dahai', actor, pai, tsumogiri: forced ?? tsumogiri ?? false });
      break;
    }
    case 'step': {
      const at = playEvents(events)[k];
      const step = view.play[k];
      if (step?.kind === 'ankan') {
        edit.spend(at, { ...events[at], consumed: fourOf(kindOf(pai)) });
        if (step.pai === EMPTY && step.seat === p.seat && k === view.play.length - 1) beginTurn(edit, p.seat);
      } else if (step?.kind === 'discard') {
        edit.spend(at, { ...events[at], pai, tsumogiri: step.call ? step.tsumogiri : forced ?? tsumogiri ?? step.tsumogiri });
        if (step.call) {
          const tiles = calledAs(step.call, step.pai, pai);
          const callAt = events.findIndex((e, i) => i > at && e.type === step.call!.kind);
          edit.spend(callAt, { ...events[callAt], pai, consumed: tiles.slice(0, -1) });
          const added = addedOn(p, k);
          if (added !== null) {
            const kan = playEvents(events)[added];
            edit.spend(kan, { ...events[kan], pai: fourthOf(tiles), consumed: tiles });
          }
        }
      }
      break;
    }
  }
  return edit.finish();
}

/** The draw slot holds the viewer's draw at the decision. A tile set aside there becomes the viewer's draw once play
 *  reaches their turn, the draw place they would fill; a draw already named there is the slot's own. */
export function settleDraw(p: Position): Position {
  if (p.drawSlot === null || !drawVisible(p)) return p;
  return { ...(viewOf(p).drawn === EMPTY ? setTile(p, { kind: 'drawn' }, p.drawSlot) : p), drawSlot: null };
}

/** Change a discard between hand cut and drawn cut, updating the source that paid for the viewer's discard. */
export function setCut(p: Position, k: number, tsumogiri: boolean): Position {
  const forced = forcedCut(p, k);
  if (forced !== null && forced !== tsumogiri) return p;
  const edit = new EditSources(p);
  const at = playEvents(edit.events)[k];
  edit.spend(at, { ...edit.events[at], tsumogiri });
  return edit.finish();
}

/** Place or remove a seat's riichi declaration at its discard. Declaring makes its later discards drawn cuts. */
export function setDeclaration(p: Position, k: number, on: boolean): Position {
  const edit = new EditSources(p);
  const events = edit.events;
  const at = playEvents(events)[k];
  const discard = events[at];
  if (discard?.type !== 'dahai') return p;
  if (on) for (let i = at + 1; i < events.length; i++) {
    const event = events[i];
    if (event.type === 'dahai' && event.actor === discard.actor && !event.tsumogiri) edit.spend(i, { ...event, tsumogiri: true });
  }
  for (let i = events.length - 1; i >= 2; i--) {
    if (events[i].actor === discard.actor && ['reach', 'reach_accepted'].includes(events[i].type)) events.splice(i, 1);
  }
  if (on) {
    const index = events.indexOf(discard);
    events.splice(index, 0, { type: 'reach', actor: discard.actor });
    if (index + 2 < events.length) events.splice(index + 2, 0, { type: 'reach_accepted', actor: discard.actor });
  }
  return edit.finish();
}

/** Add or remove the acting seat's pending declaration before its next discard. */
export function setRiichiNext(p: Position, on: boolean): Position {
  const actor = nextDiscarder(p);
  if (on === viewOf(p).riichiNext || (on && !riichiAllowed(p, actor))) return p;
  const edit = new EditSources(p);
  if (on) {
    beginTurn(edit, actor);
    edit.events.push({ type: 'reach', actor });
  } else edit.events.splice(edit.events.map(e => e.type).lastIndexOf('reach'), 1);
  return edit.finish();
}

/** Rewind to the discard and append its chosen call, or leave the discard lying when the call is taken back. */
export function setCall(p: Position, k: number, call: Call | null): Position {
  const before = jumpTo(p, k);
  if (call === null) return before;
  const edit = new EditSources(before);
  const discard = edit.events[edit.events.length - 1];
  acceptDiscard(edit.events);
  edit.spend(edit.events.length, { type: call.kind, actor: call.by, target: discard.actor, pai: discard.pai, consumed: call.tiles.slice(0, -1) });
  if (call.kind === 'daiminkan' && call.by === p.seat) beginTurn(edit, call.by);
  return edit.finish();
}

/** Append a closed kan and reveal its indicator before the replacement draw. The tile kind may be chosen later. */
export function addClosedKan(p: Position, pai = EMPTY): Position {
  const actor = nextDiscarder(p);
  const edit = new EditSources(p);
  beginTurn(edit, actor);
  edit.spend(edit.events.length, { type: 'ankan', actor, consumed: fourOf(kindOf(pai)) });
  revealOutstanding(edit.events, ['ankan']);
  if (actor === p.seat && pai !== EMPTY) beginTurn(edit, actor);
  return edit.finish();
}

/** Set a North aside: the seat to move spends one, an open or added kan's indicator turns, and the seat draws again. */
export function addKita(p: Position): Position {
  const actor = nextDiscarder(p);
  const edit = new EditSources(p);
  beginTurn(edit, actor);
  if (actor === p.seat && edit.drawn === EMPTY && (!edit.hand.includes('N') || forcedCut(p, viewOf(p).play.length))) {
    edit.nameDraw('N');
  }
  edit.spend(edit.events.length, { type: 'kita', actor, pai: 'N' });
  revealOutstanding(edit.events, ['daiminkan', 'kakan']);
  if (actor === p.seat) beginTurn(edit, actor);
  return edit.finish();
}

/** Append the fourth tile to a recorded pon as an added kan. Its indicator turns just before the kanner's next discard. */
export function addAddedKan(p: Position, pon: number): Position {
  const step = viewOf(p).play[pon];
  if (step.kind !== 'discard' || step.call?.kind !== 'pon') return p;
  const actor = nextDiscarder(p);
  const edit = new EditSources(p);
  beginTurn(edit, actor);
  edit.spend(edit.events.length, { type: 'kakan', actor, pai: fourthOf(step.call.tiles), consumed: [...step.call.tiles] });
  if (actor === p.seat) beginTurn(edit, actor);
  return edit.finish();
}

/** Clear the viewer's held tiles and draw, pending or set aside, so they can be chosen again. */
export function clearHand(p: Position): Position {
  const edit = new EditSources({ ...p, drawSlot: null });
  const size = handSize(p);
  for (let i = edit.hand.length - 1; i >= 0; i--) edit.handTile(i, EMPTY, size);
  const cleared = edit.finish();
  return edit.drawn === null ? cleared : setTile(cleared, { kind: 'drawn' }, EMPTY);
}

function rotate<T>(values: T[], by: number) {
  return values.map((_, seat) => values[(seat - by + values.length) % values.length]);
}

/** Rotate player identities and all seat-indexed facts together. The caller selects the new dealer. */
function relabel(p: Position, events: MjaiEvent[], by: number, dealer: number): Position {
  const players = playersOf(events);
  if (events[0].id !== undefined) events[0].id = (events[0].id + by) % players;
  for (const event of events) {
    if (event.actor !== undefined) event.actor = (event.actor + by) % players;
    if (event.target !== undefined) event.target = (event.target + by) % players;
    if (event.tehai_seat !== undefined) event.tehai_seat = (event.tehai_seat + by) % players;
    if (event.names) event.names = rotate(event.names, by);
    if (event.tehais) event.tehais = rotate(event.tehais, by);
    if (event.scores) event.scores = rotate(event.scores, by);
    if (event.deltas) event.deltas = rotate(event.deltas, by);
    if (event.pao != null) event.pao = (event.pao + by) % players;
  }
  events[1].oya = dealer;
  return { ...p, seat: (p.seat + by) % players, events };
}

export function setRound(p: Position, fields: RoundFields): Position {
  const events = fieldRecord(p);
  const opening = events[1];
  const players = playersOf(events);
  const paid = Array<number>(players).fill(0);
  for (const event of events) if (event.type === 'reach_accepted') paid[event.actor!] += 1;
  const dealer = oyaOf(fields.kyoku, players);
  const by = (dealer - opening.oya! + players) % players;
  Object.assign(opening, { bakaze: fields.bakaze, kyoku: fields.kyoku, honba: fields.honba,
    kyotaku: Math.max(0, fields.kyotaku - paid.reduce((a, b) => a + b)),
    scores: fields.scores.map((score, seat) => score + 1000 * paid[seat]) });
  payments(events);
  return by ? relabel(p, events, by, dealer) : { ...p, events };
}

/** The score that brings the displayed scores and the sticks on the table to the table's total. */
export function balancedScore(p: Position, fields: RoundFields, seat: number): number {
  return rulesOf(p).points - fields.kyotaku * 1000 - fields.scores.reduce((sum, score, i) => sum + (i === seat ? 0 : score), 0);
}

/** A wind step removes or inserts just the dealer's opening draw, declaration, discard and payment. When the viewer
 *  dealt and cut a held tile, `paid` names the deal slot that paid it, the tile it held and the draw's tile: removing the
 *  turn moves the draw into that slot, so the same thirteen stay in hand. */
export function openingTurn(p: Position) {
  const deal = p.events[1];
  let end = 2;
  while (end < p.events.length && p.events[end].actor === deal.oya &&
    ['tsumo', 'reach', 'dahai', 'reach_accepted'].includes(p.events[end].type)) end++;
  const events = p.events.slice(2, end);
  const cut = events.findIndex(e => e.type === 'dahai');
  const slot = deal.oya === p.seat && cut >= 0 ? dealSlotOf(p.events, p.seat, cut + 2) : null;
  return { events, dealObservation: deal.tehai_seat === undefined ? null :
    { tehai: deal.tehai, tehai_drawn: deal.tehai_drawn },
    paid: slot === null ? null : { slot, pai: deal.tehais![p.seat]![slot], draw: events[0].pai === EMPTY ? HIDDEN : events[0].pai! } };
}
type OpeningTurn = ReturnType<typeof openingTurn>;

/** Give the reason the dealer's first turn must stay in the record. */
export function windBlock(p: Position, by: -1 | 1): 'kan' | 'called' | null {
  if (by > 0) return null;
  const first = viewOf(p).play[0];
  if (first === undefined) return null;
  if (first.kind !== 'discard') return 'kan';
  return first.call ? 'called' : null;
}

/** The turn a step puts first: the new dealer's remembered turn or a hidden draw. A discard to fill follows it when
 *  play goes on after it, or when an opponent's fresh turn has nothing else. */
function frontTurn(p: Position, events: MjaiEvent[], actor: number, remembered: OpeningTurn | null): MjaiEvent[] {
  const turn: MjaiEvent[] = remembered === null ? [{ type: 'tsumo', pai: HIDDEN }] : copyEvents(remembered.events);
  const continues = events.length > 2;
  if (continues && turn.length === 0) turn.push({ type: 'tsumo', pai: HIDDEN });
  if (!turn.some(e => e.type === 'dahai') && (continues || (remembered === null && actor !== p.seat))) {
    turn.push({ type: 'dahai', pai: EMPTY, tsumogiri: actor === p.seat });
  }
  for (const e of turn) {
    e.actor = actor;
    if (e.tehai_seat !== undefined) e.tehai_seat = p.seat;
  }
  if (continues && turn.some(e => e.type === 'reach') && !turn.some(e => e.type === 'reach_accepted')) {
    turn.push({ type: 'reach_accepted', actor });
  }
  return turn;
}

/** A step moves the deal one seat; `remembered` is the new dealer's opening turn from when the deal last left them.
 * Before the first discard it moves only the deal: the old dealer's opening draw goes, and the viewer opens on their
 * own draw when the deal reaches them. Once play has begun, or when the preceding player's remembered turn brings a
 * discard back, the step is cyclic: it removes the dealer's first turn or prepends the preceding player's turn. A new
 * dealer opening on their own pending draw keeps the draw separate from the hand. */
export function stepSeatWind(p: Position, by: -1 | 1, remembered: OpeningTurn | null): Position {
  if (windBlock(p, by)) return p;
  const events = copyEvents(p.events);
  const deal = events[1];
  const end = events[events.length - 1];
  const own = deal.tehais![p.seat]!;
  const players = playersOf(events);
  const dealer = (deal.oya! + (by === 1 ? players - 1 : 1)) % players;
  // A restored hand cut takes its tile back from the slot its draw went into, or from another holding the draw after
  // an edit. Once the hand no longer holds the draw, that turn cannot come back and the viewer's turn starts afresh.
  const back = by === 1 ? remembered?.paid ?? null : null;
  const slot = back === null ? -1 : own[back.slot] === back.draw ? back.slot : own.indexOf(back.draw);
  const turn = back !== null && slot < 0 ? null : remembered;
  const restores = by === 1 && turn !== null && turn.events.some(e => e.type === 'dahai');
  const atDeal = !restores && p.events.slice(2).every(e => e.type === 'tsumo' || e.type === 'reach');
  if (atDeal || by === -1) {
    const opening = openingTurn(p);
    events.splice(2, opening.events.length);
    if (opening.paid !== null) own[opening.paid.slot] = opening.paid.draw;
  }
  const front = (atDeal ? dealer === p.seat : by === 1) ? frontTurn(p, events, dealer, turn) : [];
  events.splice(2, 0, ...front);
  if (front.length > 0 && slot >= 0) own[slot] = back!.pai;
  const last = events[events.length - 1];
  if (last !== end) {
    const held = viewOf(p).hand;
    const observed = end.tehai;
    const drawn = end.tehai_drawn;
    if (front.length > 0) {
      delete deal.tehai; delete deal.tehai_seat; delete deal.tehai_drawn;
      if (turn?.dealObservation) Object.assign(deal, turn.dealObservation, { tehai_seat: p.seat });
    }
    // A restored turn carries its own timed facts. Only rewrite them if a hand edit
    // since its removal would otherwise be lost. A fresh boundary carries the former observation.
    const restored = concealed(events, p.seat);
    if ((observed && (front.length === 0 || turn === null)) ||
        held.length !== restored.hand.length || held.some((tile, i) => tile !== restored.hand[i])) {
      const hand = [...(observed ?? held)];
      if (drawn != null) {
        const i = hand.lastIndexOf(drawn);
        if (i >= 0) hand.splice(i, 1);
      }
      const draw = events[2];
      const pending = draw?.actor === p.seat && !events.some(e => e.type === 'dahai')
        ? last.tehai_drawn ?? (draw.pai === HIDDEN ? EMPTY : draw.pai!) : null;
      Object.assign(last, { tehai_seat: p.seat, tehai: pending === null ? hand : [...hand, pending], tehai_drawn: pending });
    }
  }
  payments(events);
  return relabel(p, events, by === 1 ? 1 : players - 1, deal.oya!);
}
