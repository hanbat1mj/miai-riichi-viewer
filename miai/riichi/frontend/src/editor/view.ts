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
import type { Meld as BoardMeld, RiverTile, TableState } from '../board/replay.js';
import { calledIndex, replayRound } from '../board/replay.js';
import { copiesOf } from '../board/rules.js';
import type { TableRules } from '../board/rules.js';
import { HIDDEN, kindOf, sortTiles } from '../board/tiles.js';
import { EMPTY, HONOURS, SUITS, playEvents, playersOf, rulesOf, viewOf } from './record.js';
import type { Call, CallKind, Discard, Position, Step } from './record.js';
import type { Target } from './frame.js';
import { historyThrough } from './sources.js';

export type ConflictReason = 'copies' | 'empty' | 'count' | 'postCallCut' | 'riichi' | 'riichiPending' | 'noten' | 'call' | 'wall' | 'kans' | 'turn' | 'other';
export interface Conflict { reason: ConflictReason; target: Target | null }

/** The dealer of a hand: kyoku 1 is the first dealer's, seat 0, and the deal goes round the table's seats. */
export const oyaOf = (kyoku: number, players: number) => (kyoku - 1) % players;
/** The hand in the table's order, a tile still to be chosen last. */
export const sortHand = (hand: readonly string[]) => [...sortTiles(hand.filter(t => t !== EMPTY)), ...hand.filter(t => t === EMPTY)];
export const numberOf = (pai: string) => Number(pai[0]);
export const suitOf = (pai: string) => (pai.length >= 2 ? pai[1] : '');
export const isSuited = (pai: string) => (SUITS as readonly string[]).includes(suitOf(pai));
// ----- what the play says -----

const isKan = (step: Step) => step.kind === 'discard' ? step.call?.kind === 'daiminkan' : step.kind !== 'kita';
const kansIn = (play: readonly Step[]) => play.filter(isKan).length;

/** The seat that discards next: the dealer first; after a discard the seat after it, or the seat that called it;
 *  after a kan the seat that made it. */
export function nextDiscarder(p: Position): number {
  const position = viewOf(p);
  const last = position.play[position.play.length - 1];
  if (last === undefined) return oyaOf(position.kyoku, playersOf(p.events));
  if (last.kind !== 'discard') return last.seat;
  return last.call?.by ?? (last.seat + 1) % playersOf(p.events);
}

/** The play's last step when it is a discard still lying in its river: the one a call or a claim can take. */
export function lastLying(p: Position): number | null {
  const { play } = viewOf(p);
  const k = play.length - 1;
  const last = play[k];
  return last?.kind === 'discard' && last.call === null ? k : null;
}

/** Whether the seat's draw is on the table: the position waits for the seat's own move, the play has come to it, and
 *  not by the seat's own chi or pon. */
export const drawVisible = (p: Position) => nextDiscarder(p) === p.seat && !afterOwnCall(p);

/** Whether the position waits on a claim on the play's last discard, read from the play: another seat's discard still
 *  lying, and the seat not drawing after it (it is not the seat's turn, or the seat's draw is not set). */
export function waitsOnClaim(p: Position): boolean {
  const round = viewOf(p).round;
  return round.kind === 'discard' && round.actor !== p.seat
    && !p.events.slice(round.at + 1).some(event => event.type === 'reach_accepted');
}

/** Whether the seat itself has declared riichi for the discard the position asks of it, after its own draw. */
export const declaresNext = (p: Position) => viewOf(p).riichiNext && drawVisible(p) && !waitsOnClaim(p);

/** Right after the seat's own chi or pon: it discards next, without a draw, its hand one tile longer. */
export function afterOwnCall(p: Position): boolean {
  const { play } = viewOf(p);
  const last = play[play.length - 1];
  return last?.kind === 'discard' && last.call !== null && last.call.by === p.seat && last.call.kind !== 'daiminkan';
}

/** A meld as the import takes it: its kind, its tiles, and for a call the seat whose discard it took and that tile. */
export interface Meld { kind: CallKind | 'ankan' | 'kakan'; tiles: string[]; target: number | null; called: string | null }
/** A river tile as the play leaves it: the step that made it, a called one left as its ghost. */
export interface Lying { k: number; pai: string; tsumogiri: boolean; called: boolean; sideways: boolean }
/** A seat's part of the play: its river in order, its melds in the order made, the step of its declaration, the steps
 *  of the Norths it set aside. */
export interface SeatView { river: Lying[]; melds: { k: number; meld: Meld }[]; declared: number | null; kita: number[] }

/** Each seat's river, melds, declaration and Norths as the play makes them, at a table of `players` seats. */
export function seatsOf(play: readonly Step[], players: number): SeatView[] {
  const views: SeatView[] = Array.from({ length: players }, () => ({ river: [], melds: [], declared: null, kita: [] }));
  // The declaration's discard lies sideways; when it was called, the seat's next discard does.
  const sidewaysDue = views.map(() => false);
  play.forEach((step, k) => {
    const view = views[step.seat];
    if (step.kind === 'discard') {
      if (step.riichi && view.declared === null) { view.declared = k; sidewaysDue[step.seat] = true; }
      const sideways = sidewaysDue[step.seat] && step.call === null;
      if (sideways) sidewaysDue[step.seat] = false;
      view.river.push({ k, pai: step.pai, tsumogiri: step.tsumogiri, called: step.call !== null, sideways });
      if (step.call !== null) {
        views[step.call.by].melds.push({ k, meld: { kind: step.call.kind, tiles: [...step.call.tiles], target: step.seat, called: step.pai } });
      }
    } else if (step.kind === 'kita') {
      view.kita.push(k);
    } else if (step.kind === 'ankan') {
      view.melds.push({ k, meld: { kind: 'ankan', tiles: step.pai === EMPTY ? [EMPTY, EMPTY, EMPTY, EMPTY] : fourOf(step.pai), target: null, called: null } });
    } else {
      const pon = view.melds.find(m => m.k === step.pon);
      if (pon !== undefined && pon.meld.kind === 'pon') pon.meld = { ...pon.meld, kind: 'kakan', tiles: [...pon.meld.tiles, fourthOf(pon.meld.tiles)] };
    }
  });
  return views;
}

/** Four of a kind as a kan holds them: four fives are three plain ones and the red one. */
export function fourOf(kind: string): string[] {
  return numberOf(kind) === 5 && isSuited(kind) ? [kind, kind, kind, `${kind}r`] : [kind, kind, kind, kind];
}

/** The tile an added kan adds to its pon: the one of the four the pon lacks. */
export function fourthOf(pon: readonly string[]): string {
  const four = fourOf(kindOf(pon[0]));
  for (const tile of pon) four.splice(four.indexOf(tile) >= 0 ? four.indexOf(tile) : four.indexOf(kindOf(tile)), 1);
  return four[0] ?? kindOf(pon[0]);
}

/** The step of the play that made a seat's `index`-th meld. */
export const meldStep = (p: Position, seat: number, index: number): number | null => seatsOf(viewOf(p).play, playersOf(p.events))[seat].melds[index]?.k ?? null;

/** The meld a step made, as its seat holds it now: a call's (an added kan included), or a closed kan's. */
export function meldAt(p: Position, k: number): { seat: number; meld: Meld } | null {
  const views = seatsOf(viewOf(p).play, playersOf(p.events));
  for (let seat = 0; seat < views.length; seat += 1) {
    const found = views[seat].melds.find(m => m.k === k);
    if (found !== undefined) return { seat, meld: found.meld };
  }
  return null;
}

/** The added kan made on the pon a step's call made, if one was. */
export const addedOn = (p: Position, k: number): number | null => {
  const at = viewOf(p).play.findIndex(step => step.kind === 'kakan' && step.pon === k);
  return at >= 0 ? at : null;
};

// A closed kan whose kind is still to choose takes nothing from the hand yet: chosen, it takes what the hand holds of it.
const meldCount = (p: Position, seat: number) => viewOf(p).play.filter(step => (step.kind === 'discard' ? step.call?.by === seat
  : step.kind === 'ankan' && step.seat === seat && step.pai !== EMPTY)).length;
/** How many concealed tiles the seat holds, its draw apart: one more right after its own chi or pon. */
export const handSize = (p: Position) => 13 - 3 * meldCount(p, p.seat) + (afterOwnCall(p) ? 1 : 0);
const hasCalled = (p: Position, seat: number) => viewOf(p).play.some(step => step.kind === 'discard' && step.call?.by === seat);
const declarationOf = (p: Position, seat: number) => {
  const k = viewOf(p).play.findIndex(step => step.kind === 'discard' && step.seat === seat && step.riichi);
  return k >= 0 ? k : null;
};

/** The public round at this event, including exactly the draws and stick payments already recorded. */
export const scoresOf = (p: Position) => viewOf(p).round.scores;
export const sticksOf = (p: Position) => viewOf(p).round.kyotaku;
export const wallLeft = (p: Position) => viewOf(p).round.left;

// ----- the table's picture of it -----

/** A river tile stands on the table as its step of the play; the "?" where the play goes on stands apart. */
export const NEXT_AT = 100000;

/** The position as the table draws it; `editing` adds the "?" where the play goes on, sideways when a riichi is
 *  declared for it. */
export function stateOf(p: Position, editing: boolean): TableState {
  const position = viewOf(p);
  const players = playersOf(p.events);
  const views = seatsOf(position.play, players);
  const next = nextDiscarder(p);
  const rivers: RiverTile[][] = views.map((view, seat) => {
    const tiles: RiverTile[] = view.river.map(tile => ({ pai: tile.pai, at: tile.k, tsumogiri: tile.tsumogiri, riichi: tile.sideways, called: tile.called }));
    if (editing && seat === next) tiles.push({ pai: EMPTY, at: NEXT_AT, tsumogiri: false, riichi: position.riichiNext, called: false });
    return tiles;
  });
  const hands = views.map((view, seat) => (seat === p.seat ? [...position.hand] : Array.from({ length: 13 - 3 * view.melds.length }, () => HIDDEN)));
  const drawn: (string | null)[] = views.map(() => null);
  if (drawVisible(p)) drawn[p.seat] = position.drawn;
  const round = position.round;
  if ((round.kind === 'draw' || round.kind === 'riichi') && round.actor !== null && round.actor !== p.seat) drawn[round.actor] = HIDDEN;
  return {
    ...round, hand: 0, players, kita: views.map(view => view.kita.length), bakaze: position.bakaze, kyoku: position.kyoku, honba: position.honba, oya: oyaOf(position.kyoku, players),
    doras: [...position.doras], hands, drawn, gap: null, rivers,
    melds: views.map((view, seat) => view.melds.map(m => boardMeld(m.meld, seat))),
    riichi: views.map(view => view.declared !== null),
    lastDiscard: null, // the editor's frame is the only mark on the table
    word: null, declared: [], win: null, beforePayment: null, deltas: null, faceUp: views.map(() => false),
  };
}

function boardMeld(m: Meld, actor: number): BoardMeld {
  if (m.kind === 'ankan') return { tiles: sortTiles(m.tiles), side: null };
  const rest = [...m.tiles];
  rest.splice(rest.indexOf(m.called ?? ''), 1);
  const added = m.kind === 'kakan' ? rest.pop() : undefined;
  const tiles = sortTiles(rest);
  const side = calledIndex(actor, m.target ?? actor, tiles.length + 1);
  tiles.splice(side, 0, m.called ?? '');
  return added ? { tiles, side, added } : { tiles, side };
}

/** The tiles a place shows. */
export function tilesAt(p: Position, target: Target): string[] {
  const position = viewOf(p);
  switch (target.kind) {
    case 'hand': return [position.hand[target.index] ?? EMPTY];
    case 'drawn': return drawVisible(p) ? [position.drawn] : [];
    case 'dora': return [position.doras[target.index] ?? EMPTY];
    case 'step': {
      const step = position.play[target.k];
      if (step?.kind === 'discard' && step.call === null) return [step.pai];
      if (step?.kind === 'kita') return ['N'];
      return meldAt(p, target.k)?.meld.tiles ?? [];
    }
    case 'next': return [];
  }
}

// ----- counting and checking -----

/** How many of each tile the seat sees: its hand and draw (a draw set aside too: it is still the seat's), every river,
 *  every meld, the indicators. */
export function seen(p: Position, play = viewOf(p).play): Map<string, number> {
  const position = viewOf(p);
  const count = new Map<string, number>();
  const add = (pai: string) => { if (pai !== EMPTY && pai !== HIDDEN) count.set(pai, (count.get(pai) ?? 0) + 1); };
  position.hand.forEach(add);
  position.doras.forEach(add);
  if (drawVisible(p)) add(position.drawn);
  if (p.drawSlot !== null) add(p.drawSlot);
  for (const view of seatsOf(play, playersOf(p.events))) {
    view.river.filter(tile => !tile.called).forEach(tile => add(tile.pai));
    view.melds.forEach(m => m.meld.tiles.forEach(add));
    view.kita.forEach(() => add('N'));
  }
  return count;
}

/** How many more of `pai` there can be at the table: its copies in the set (`copiesOf`) less those seen. */
export function left(rules: TableRules, counts: Map<string, number>, pai: string): number {
  return copiesOf(rules, pai) - (counts.get(pai) ?? 0);
}

/** Whether a place still waits for its tile. The "?" always does. */
export function isEmptyAt(p: Position, target: Target): boolean {
  const position = viewOf(p);
  switch (target.kind) {
    case 'hand': return position.hand[target.index] === EMPTY;
    case 'drawn': return position.drawn === EMPTY;
    case 'dora': return position.doras[target.index] === EMPTY;
    case 'step': { const step = position.play[target.k]; return step !== undefined && (step.kind === 'discard' || step.kind === 'ankan') && step.pai === EMPTY; }
    case 'next': return true;
  }
}

/** The first place a tile still waits for: the hand, its draw, the indicators, a closed kan. */
export function nextEmpty(p: Position): Target | null {
  const position = viewOf(p);
  const river = position.play.findIndex(step => step.kind === 'discard' && step.pai === EMPTY);
  if (river >= 0) return { kind: 'step', k: river };
  if (position.hand.includes(EMPTY)) return { kind: 'hand', index: position.hand.indexOf(EMPTY) };
  if (drawVisible(p) && position.drawn === EMPTY && !waitsOnClaim(p)) return { kind: 'drawn' };
  if (position.doras.includes(EMPTY)) return { kind: 'dora', index: position.doras.indexOf(EMPTY) };
  const kan = position.play.findIndex(step => step.kind === 'ankan' && step.pai === EMPTY);
  return kan >= 0 ? { kind: 'step', k: kan } : null;
}

/** The first thing the position cannot be, as far as the page can tell, and where it shows. */
export function conflictOf(p: Position): Conflict | null {
  const position = viewOf(p);
  const counts = seen(p);
  const rules = rulesOf(p);
  for (const [pai] of counts) {
    if (left(rules, counts, pai) < 0) return { reason: 'copies', target: firstPlace(p, pai) };
  }
  const postCall = position.play.findIndex((step, k) => step.kind === 'discard' && step.tsumogiri && forcedCut(p, k) === false);
  if (postCall >= 0) return { reason: 'postCallCut', target: { kind: 'step', k: postCall } };
  const empty = nextEmpty(p);
  if (empty !== null) return { reason: 'empty', target: empty };
  // The seat in riichi holds a ready hand: the position analysed is a legal one.
  if (declarationOf(p, p.seat) !== null && waitsOf(position.hand, meldCount(p, p.seat)).length === 0 && position.hand.length === handSize(p)) {
    return { reason: 'noten', target: null };
  }
  // The seat's own declaration asks its discard of the analysis, once some discard leaves the hand ready; another
  // seat's waits for its discard.
  if (declaresNext(p)) {
    const whole = [...position.hand, position.drawn];
    const melds = meldCount(p, p.seat);
    const ready = whole.some((_, i) => waitsOf(whole.filter((_, j) => j !== i), melds).length > 0);
    if (position.hand.length === handSize(p) && !ready) return { reason: 'noten', target: null };
  } else if (position.riichiNext) return { reason: 'riichiPending', target: { kind: 'next' } };
  // The draw is the seat's own: the play runs up to the seat's turn.
  if (position.hand.length !== handSize(p)) return { reason: 'count', target: null };
  if (!waitsOnClaim(p) && nextDiscarder(p) !== p.seat) return { reason: 'turn', target: { kind: 'next' } };
  const views = seatsOf(position.play, rules.players);
  for (let seat = 0; seat < views.length; seat += 1) {
    const declared = views[seat].declared;
    if (declared !== null && hasCalled(p, seat)) return { reason: 'riichi', target: { kind: 'step', k: declared } };
    for (const m of views[seat].melds) {
      if (!meldFits(m.meld, seat, rules.players)) return { reason: 'call', target: { kind: 'step', k: m.k } };
    }
  }
  if (kansIn(position.play) > 4) return { reason: 'kans', target: null };
  if (wallLeft(p) < 0) return { reason: 'wall', target: null };
  return null;
}

function meldFits(m: Meld, actor: number, players: number): boolean {
  if (m.kind === 'ankan') return m.tiles.length === 4 && m.tiles.every(t => kindOf(t) === kindOf(m.tiles[0]));
  if (m.target === null || m.target === actor || m.called === null || !m.tiles.includes(m.called)) return false;
  if (m.kind === 'chi') {
    if (m.target !== (actor + players - 1) % players || m.tiles.length !== 3) return false;
    const kinds = sortTiles(m.tiles.map(kindOf));
    return isSuited(kinds[0]) && kinds.every(k => suitOf(k) === suitOf(kinds[0]))
      && numberOf(kinds[1]) === numberOf(kinds[0]) + 1 && numberOf(kinds[2]) === numberOf(kinds[0]) + 2;
  }
  return m.tiles.length === (m.kind === 'pon' ? 3 : 4) && m.tiles.every(t => kindOf(t) === kindOf(m.tiles[0]));
}

function firstPlace(p: Position, pai: string): Target | null {
  const position = viewOf(p);
  const hand = position.hand.indexOf(pai);
  if (hand >= 0) return { kind: 'hand', index: hand };
  const k = position.play.findIndex(step => step.kind === 'discard' && step.call === null && step.pai === pai);
  return k >= 0 ? { kind: 'step', k } : null;
}

/** A discard immediately after chi or pon is from the hand. After riichi it is the draw. */
export function forcedCut(p: Position, k: number): boolean | null {
  const { play } = viewOf(p);
  const previous = play[k - 1];
  if (previous?.kind === 'discard' && previous.call !== null && previous.call.kind !== 'daiminkan') return false;
  const seat = play[k]?.seat ?? nextDiscarder(p);
  return play.slice(0, k).some(step => step.kind === 'discard' && step.seat === seat && step.riichi) ? true : null;
}

/** Whether a palette pick can go in this place. Replacing a tile or spending one that is held releases that copy;
 * a hand cut after an unnamed draw keeps the person's hand as typed. */
export function pickConflict(p: Position, target: Target, pai: string, cut: boolean | undefined): 'copies' | 'meld' | 'postCallCut' | null {
  const position = viewOf(p);
  const step = target.kind === 'step' ? position.play[target.k] : null;
  if (target.kind === 'step' && step?.kind === 'ankan') {
    return !pai.endsWith('r') && closedKanKinds(p, step.seat, target.k).includes(kindOf(pai)) ? null : 'meld';
  }
  if (step?.kind === 'discard' && step.call?.kind === 'chi') {
    const shift = numberOf(pai) - numberOf(step.pai);
    if (suitOf(pai) !== suitOf(step.pai) || !step.call.tiles.every(t => numberOf(t) + shift >= 1 && numberOf(t) + shift <= 9)) return 'meld';
  }
  if (target.kind === 'next' || (target.kind === 'step' && step?.kind === 'discard' && step.call === null)) {
    const forced = forcedCut(p, target.kind === 'next' ? position.play.length : target.k);
    if (forced === false && cut === true) return 'postCallCut';
    // A discard typed into the seat's river takes nothing the hand or the draw slot shows, so it needs a copy of its
    // own; only right after its own call, with no draw to stand in, does a hand cut take the held tile.
    if (target.kind === 'next' && nextDiscarder(p) === p.seat && !(forced ?? cut) && afterOwnCall(p) && position.hand.includes(pai)) return null;
  }
  return left(rulesOf(p), seen(p), pai) > 0 || tilesAt(p, target).includes(pai) ? null : 'copies';
}

/** Whether Delete has anything to take at a place: the play's last step at the "?", else a filled place or a closed kan. */
export function canDelete(p: Position, target: Target): boolean {
  const position = viewOf(p);
  if (target.kind === 'next') return position.play.length > 0 || position.riichiNext;
  return !isEmptyAt(p, target) || target.kind === 'step';
}

/** The round as displayed, including every accepted declaration. */
export interface RoundFields { bakaze: string; kyoku: number; honba: number; kyotaku: number; scores: number[] }
export const roundOf = (p: Position): RoundFields => ({ bakaze: viewOf(p).bakaze, kyoku: viewOf(p).kyoku, honba: viewOf(p).honba, kyotaku: sticksOf(p), scores: scoresOf(p) });
/** The seat's own wind this hand: East for the dealer, then South, West, North round the table. */
export const seatWindOf = (p: Position) => {
  const players = playersOf(p.events);
  return (p.seat - oyaOf(viewOf(p).kyoku, players) + players) % players;
};
// ----- what the rules allow -----

export type DeclKind = 'chi' | 'pon' | 'kan';
/** A seat's ways to make a declaration: its calls on the discard, and at the "?" its own closed kan (its kind chosen on
 *  the palette) and the pons it may make added kans. */
export interface Ways { open: Call[]; closed: boolean; added: number[] }
export const wayCount = (w: Ways) => w.open.length + (w.closed ? 1 : 0) + w.added.length;
/** Whether two calls are the same call: one seat, one kind, the same tiles. */
export const sameCall = (a: Call, b: Call | null) => b !== null && a.by === b.by && a.kind === b.kind
  && JSON.stringify([...a.tiles].sort()) === JSON.stringify([...b.tiles].sort());

/** What the seat lines act on and offer at a framed place. They act on one discard: the framed one (at its meld once
 *  called), or at the "?" the play's last while it lies in its river. Each seat may chi, pon or kan it as `callsOn`
 *  allows; the seat to discard next may, at the "?", make its own kans, unless it has just called a chi or a pon. Riichi
 *  is the next discard's at the "?", the framed discard's on one. */
export function seatLines(p: Position, focus: Target) {
  const position = viewOf(p);
  const subjectK = focus.kind === 'step' ? (position.play[focus.k]?.kind === 'discard' ? focus.k : null) : focus.kind === 'next' ? lastLying(p) : null;
  const subject = subjectK === null ? null : position.play[subjectK] as Discard;
  const current = subject?.call ?? null;
  const calls = subjectK === null ? [] : callsOn(p, subjectK);
  const atNext = focus.kind === 'next';
  const actor = nextDiscarder(p);
  const last = position.play[position.play.length - 1];
  const justCalled = last?.kind === 'discard' && last.call !== null && last.call.by === actor && last.call.kind !== 'daiminkan';
  const ownKans = atNext && !justCalled;
  const closed = ownKans && closedKanKinds(p, actor).length > 0;
  const added = ownKans ? position.play.map((_, k) => k).filter(k => (position.play[k] as Discard).call?.by === actor && addedKanAllowed(p, k)) : [];
  const framed = focus.kind === 'step' && position.play[focus.k]?.kind === 'discard' ? position.play[focus.k] as Discard : null;
  const ways = (by: number, kind: DeclKind): Ways => ({
    open: calls.filter(call => call.by === by && call.kind === (kind === 'kan' ? 'daiminkan' : kind)),
    closed: kind === 'kan' && by === actor && closed,
    added: kind === 'kan' && by === actor ? added : [],
  });
  const kita = focus.kind !== 'step' && kitaAllowed(p, actor);
  const lines = Array.from({ length: playersOf(p.events) }, (_, by) => ({
    ways: { chi: ways(by, 'chi'), pon: ways(by, 'pon'), kan: ways(by, 'kan') },
    pressed: { chi: current?.by === by && current.kind === 'chi', pon: current?.by === by && current.kind === 'pon',
      kan: current?.by === by && current.kind === 'daiminkan' },
    riichi: {
      on: atNext ? position.riichiNext && by === actor : framed?.seat === by && framed.riichi,
      allowed: atNext ? by === actor && riichiAllowed(p, by) : framed?.seat === by && focus.kind === 'step' && declarationAllowed(p, focus.k),
    },
    kita: kita && by === actor,
  }));
  return { subjectK, subject, current, actor, lines };
}

/** The calls possible on a discard at the moment it was made: a pon or an open kan by any other seat, a chi by the next
 *  in each shape, each with or without a red five where one can take part; none on the wall's last tile, none by a seat
 *  in riichi, no fifth kan. A call takes tiles the seat has not seen; the seat's own may also take tiles it holds. */
export function callsOn(p: Position, k: number): Call[] {
  const step = viewOf(p).play[k];
  if (step?.kind !== 'discard' || step.pai === EMPTY) return [];
  // The moment: the play up to the discard, not yet called, waiting on it.
  const at = historyThrough(p, playEvents(p.events)[k]);
  if (wallLeft(at) <= 0) return [];
  const pai = step.pai;
  const kind = kindOf(pai);
  const counts = seen(at);
  const rules = rulesOf(p);
  const may = (by: number, tiles: string[]) => tiles.every(t => left(rules, counts, t) + (by === p.seat ? viewOf(at).hand.filter(h => h === t).length : 0)
    >= tiles.filter(u => u === t).length);
  // The shapes of `kinds` with a five: plain, and with the red five where the discard is not it already.
  const shapes = (kinds: string[]) => {
    const five = kinds.findIndex(x => numberOf(x) === 5 && isSuited(x));
    if (five < 0 || pai.endsWith('r')) return [kinds];
    const red = [...kinds];
    red[five] = `${kinds[five]}r`;
    return [kinds, red];
  };
  const open = (by: number) => declarationOf(at, by) === null;
  const calls: Call[] = [];
  for (let by = 0; by < rules.players; by += 1) {
    if (by === step.seat || !open(by)) continue;
    for (const tiles of shapes([kind, kind])) if (may(by, tiles)) calls.push({ kind: 'pon', by, tiles: [...tiles, pai] });
    // Four fives are three plain ones and the red one: an open kan of fives holds the red one, unless it was discarded.
    const four = shapes([kind, kind, kind]);
    const kan = four[four.length - 1];
    if (kansIn(viewOf(at).play) < 4 && may(by, kan)) calls.push({ kind: 'daiminkan', by, tiles: [...kan, pai] });
  }
  const by = (step.seat + 1) % rules.players;
  const n = numberOf(kind);
  if (rules.chi && isSuited(kind) && open(by)) {
    for (const [a, b] of [[n - 2, n - 1], [n - 1, n + 1], [n + 1, n + 2]]) {
      if (a < 1 || b > 9) continue;
      for (const tiles of shapes([`${a}${suitOf(kind)}`, `${b}${suitOf(kind)}`])) {
        if (may(by, tiles)) calls.push({ kind: 'chi', by, tiles: [...tiles, pai] });
      }
    }
  }
  return calls;
}

/** Whether a seat may declare riichi for its next discard: a closed hand, not in riichi already, a stick to pay,
 *  at least one draw per player left in the wall. The analysis checks tenpai for the seat's own hand. */
export function riichiAllowed(p: Position, seat: number): boolean {
  const round = viewOf(p).round;
  const hasDraw = round.actor === seat && (round.kind === 'draw' || round.kind === 'riichi');
  return !hasCalled(p, seat) && declarationOf(p, seat) === null && round.scores[seat] >= 1000 && round.left - (hasDraw ? 0 : 1) >= rulesOf(p).riichiLeft;
}

/** The editor records an unseen draw when the seat acts. Leave one more tile for the replacement.
 *  An unnamed draw can be a still unseen North, including the first draw of the hand. */
export function kitaAllowed(p: Position, seat: number): boolean {
  if (!rulesOf(p).kita || nextDiscarder(p) !== seat) return false;
  const { round, play, hand, drawn, riichiNext } = viewOf(p);
  const last = play[play.length - 1];
  if (riichiNext || (last?.kind === 'discard' && last.call && last.call.kind !== 'daiminkan')) return false;
  const hasDraw = round.actor === seat && round.kind === 'draw';
  if (round.left < (hasDraw ? 1 : 2)) return false;
  if (seat === p.seat) {
    if (drawn === 'N' || (declarationOf(p, seat) === null && hand.includes('N'))) return true;
    if (drawn !== EMPTY) return false;
  }
  return left(rulesOf(p), seen(p), 'N') > 0;
}

/** Whether an older discard may be its seat's declaration: as `riichiAllowed` at the moment it was made, the seat's
 *  declaration elsewhere aside. */
export function declarationAllowed(p: Position, k: number): boolean {
  const position = viewOf(p);
  const step = position.play[k];
  if (step?.kind !== 'discard') return false;
  const round = replayRound(p.events, playEvents(p.events)[k]);
  return !hasCalled(p, step.seat) && position.scores[step.seat] >= 1000 && round.left >= rulesOf(p).riichiLeft;
}

/** The kinds a seat may make a closed kan of: four it holds (the seat's own, its draw included) or four unseen. The
 *  table's kans are the play's, apart from the hand: no readiness is asked of them. `k` is a closed kan being chosen
 *  again, left out of the count. */
export function closedKanKinds(p: Position, seat: number, k: number | null = null): string[] {
  const position = viewOf(p);
  const play = k === null ? position.play : position.play.filter((_, j) => j !== k);
  if (kansIn(play) >= 4 || wallLeft(p) < 1) return [];
  const counts = seen(p, play);
  const rules = rulesOf(p);
  const unseen = (kind: string) => left(rules, counts, kind) + left(rules, counts, `${kind}r`);
  if (seat !== p.seat) return rules.kinds.filter(kind => unseen(kind) >= 4);
  const held = countsOf([...position.hand, ...(drawVisible(p) && position.drawn !== EMPTY ? [position.drawn] : [])]);
  return rules.kinds.filter(kind => held[KINDS.indexOf(kind)] + unseen(kind) >= 4);
}

/** Whether the pon a step's call made can become an added kan: the fourth tile held (the seat's own) or unseen. */
export function addedKanAllowed(p: Position, k: number): boolean {
  const position = viewOf(p);
  const step = position.play[k];
  if (step?.kind !== 'discard' || step.call?.kind !== 'pon' || addedOn(p, k) !== null) return false;
  if (kansIn(position.play) >= 4 || wallLeft(p) < 1) return false;
  const fourth = fourthOf(step.call.tiles);
  const held = step.call.by === p.seat && [...position.hand, ...(drawVisible(p) ? [position.drawn] : [])].includes(fourth);
  return held || left(rulesOf(p), seen(p), fourth) > 0;
}

// ----- ready hands -----

const KINDS = [...SUITS.flatMap(suit => [1, 2, 3, 4, 5, 6, 7, 8, 9].map(n => `${n}${suit}`)), ...HONOURS];

function countsOf(tiles: readonly string[]): number[] {
  const counts = new Array<number>(34).fill(0);
  for (const tile of tiles) { const k = KINDS.indexOf(kindOf(tile)); if (k >= 0) counts[k] += 1; }
  return counts;
}

/** Whether `counts` splits into `sets` runs or triplets, every tile used. */
function splits(counts: number[], sets: number): boolean {
  const i = counts.findIndex(c => c > 0);
  if (i < 0) return sets === 0;
  if (counts[i] >= 3) {
    counts[i] -= 3;
    const ok = splits(counts, sets - 1);
    counts[i] += 3;
    if (ok) return true;
  }
  if (i < 27 && i % 9 <= 6 && counts[i + 1] > 0 && counts[i + 2] > 0) {
    counts[i] -= 1; counts[i + 1] -= 1; counts[i + 2] -= 1;
    const ok = splits(counts, sets - 1);
    counts[i] += 1; counts[i + 1] += 1; counts[i + 2] += 1;
    if (ok) return true;
  }
  return false;
}

const TERMINALS = [0, 8, 9, 17, 18, 26, 27, 28, 29, 30, 31, 32, 33];

/** Whether concealed `counts` beside `melds` calls make a winning shape: four sets and a pair, seven pairs, or the
 *  thirteen orphans. */
function wins(counts: number[], melds: number): boolean {
  for (let i = 0; i < 34; i += 1) {
    if (counts[i] < 2) continue;
    counts[i] -= 2;
    const ok = splits(counts, 4 - melds);
    counts[i] += 2;
    if (ok) return true;
  }
  if (melds > 0) return false;
  if (counts.filter(c => c === 2).length === 7) return true;
  return TERMINALS.every(i => counts[i] >= 1) && TERMINALS.some(i => counts[i] === 2) && counts.reduce((a, c) => a + c, 0) === 14;
}

/** The tile kinds a concealed hand of 13 − 3 × melds tiles waits on. */
export function waitsOf(hand: readonly string[], melds: number): string[] {
  if (hand.includes(EMPTY) || hand.length !== 13 - 3 * melds) return [];
  const counts = countsOf(hand);
  return KINDS.filter((_, k) => {
    if (counts[k] >= 4) return false;
    counts[k] += 1;
    const ok = wins(counts, melds);
    counts[k] -= 1;
    return ok;
  });
}
