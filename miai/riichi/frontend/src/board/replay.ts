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
/** The review's events replayed into table steps: a draw, a riichi declaration, a discard, a call and the
 * end of a hand are each a step of their own. A hand's wins are declared on the table together, then each is settled
 * in a step of its own (a double ron is one declaration and two settlements), and a nagashi mangan follows its draw as one more; as in Tenhou, each of these carries the
 * score changes it made, and a draw lays the tenpai hands face up. The game closes on two steps: its
 * final standings, then the review's summary. Indicators and riichi sticks change the table without a
 * step of their own; the next step shows them. */

import type { HeldTile, MjaiEvent, ReviewDecision, ReviewTiles } from '../review/review.js';
import { HIDDEN, kindOf, removePlayed, sortTiles } from './tiles.js';
import { ACROSS, LEFT, placeOf, seatsOf, windOf } from './seats.js';
import { liveWall, rulesFor } from './rules.js';

/** Events and table steps contain only record data. Each edit and replay step owns its nested arrays. */
function snapshot<T>(value: Readonly<T>): T {
  return JSON.parse(JSON.stringify(value));
}

export function copyEvents(events: readonly MjaiEvent[]): MjaiEvent[] {
  return snapshot<MjaiEvent[]>(events);
}

/** One viewing seat's record, shared by the editor, its analysis and the live debug frames.
 * Public plays and hand-end reveals stay known; other concealed sources and private observations do not. */
export function viewerHistory(events: readonly MjaiEvent[], seat: number): MjaiEvent[] {
  const record = copyEvents(events);
  return record.map(event => {
    if (event.type === 'start_kyoku') event.tehais = event.tehais!.map((hand, owner) => owner === seat ? hand : hand!.map(() => HIDDEN));
    if (event.type === 'tsumo' && event.actor !== seat) event.pai = HIDDEN;
    if (event.tehai_seat !== undefined && event.tehai_seat !== seat) {
      delete event.tehai; delete event.tehai_seat; delete event.tehai_drawn; delete event.completion;
    }
    return event;
  });
}

export type StepKind =
  | 'draw' | 'riichi' | 'discard' | 'call' | 'kita' | 'declare' | 'end' | 'nagashi' | 'final' | 'summary';
export type Word = 'chi' | 'pon' | 'kan' | 'kita' | 'riichi' | 'ron' | 'tsumo' | 'draw';

export interface RiverTile {
  pai: string;
  /** The discard's event. */
  at: number;
  /** Discarded as drawn; null where the stream does not say (a position imported without its history). */
  tsumogiri: boolean | null;
  /** Laid sideways: the riichi declaration's discard. */
  riichi: boolean;
  /** Taken by a call: shown dim. */
  called: boolean;
}

export interface Meld {
  tiles: string[];
  /** Index of the called tile, laid sideways; null for a closed kan. */
  side: number | null;
  /** An added kan's fourth tile, laid sideways on the called one, so the meld stays a pon's width. */
  added?: string;
}

/** A hand line's width in px with its melds, its drawn tile's slot counted always
 *  so the line never changes with a draw: table tiles overlap by 1px, a sideways one is 9px wider. */
export function handWidth(melds: Meld[], { apart, gap }: { apart: number; gap: number }): number {
  const concealed = 13 - 3 * melds.length;
  const groups = melds.map(m => 26 * m.tiles.length + 1 + (m.side === null ? 0 : 9));
  const laid = groups.reduce((width, group) => width + group, 0);
  return 26 * concealed + 1 + apart + 27 + (groups.length > 0 ? apart + laid + gap * (groups.length - 1) : 0);
}

/** Another seat's line on the table is 498 long, room for three open kans and the hand they leave. A line that needs
 *  more (four melds with open kans among them) is 540, room for four open kans: its concealed tiles
 *  start this much earlier, and its melds stay where they lie. Two lengths only, so the hand moves at most once and
 *  never by less. */
export function lineShift(melds: Meld[]): number {
  return handWidth(melds, { apart: 6, gap: 6 }) > 498 ? 42 : 0;
}

export interface TableState {
  kind: StepKind;
  /** Which hand of the game, from 0. */
  hand: number;
  /** The table's seats: 4, or 3 at a three-player table. Every per-seat array has this length. */
  players: number;
  /** The event this step shows. */
  at: number;
  actor: number | null;
  /** The seat the table shows on turn: the actor, except that a claim (a call or a ron on a discard) leaves
   * the turn with the discarder until the claimer plays. */
  turn: number | null;
  bakaze: string;
  kyoku: number;
  honba: number;
  kyotaku: number;
  oya: number;
  scores: number[];
  /** The dora indicators turned so far. */
  doras: string[];
  /** Tiles left to draw. */
  left: number;
  /** Concealed tiles, without the one just drawn, in the order they came: the deal as dealt, each draw taken in at
   * the end, each tile played taken out where it lay (the first copy of its name). */
  hands: string[][];
  drawn: (string | null)[];
  /** On a discard's step, the place the tile left, not yet filled: its index in the sorted concealed tiles for a
   * discard from the hand (the drawn tile still apart), or null for the drawn tile itself. The next event
   * closes it, taking the drawn tile into the hand, so the table shows a tedashi and a tsumogiri apart. `placed` is
   * the same place in the concealed tiles as they came (`hands`), for a hand shown unsorted. */
  gap: { seat: number; index: number | null; placed: number | null } | null;
  rivers: RiverTile[][];
  melds: Meld[][];
  /** Extracted Norths per seat. */
  kita: number[];
  riichi: boolean[];
  lastDiscard: { seat: number; index: number } | null;
  word: Word | null;
  /** The seats this step declares a win for, all of a double or triple ron at once; empty on any other step. */
  declared: number[];
  /** On a win's step: which win of the hand it is, from 0. */
  win: number | null;
  /** Scores just before this settlement, unknown after any missing share of a multiple ron. */
  beforePayment: number[] | null;
  /** On a win's or a draw's step: each seat's score change it made, riichi sticks included. */
  deltas: number[] | null;
  /** The hands laid face up on the table: the winner's, and the tenpai hands at a draw. */
  faceUp: boolean[];
}

export type HandResult =
  | { kind: 'win'; wins: { actor: number; target: number }[] }
  | { kind: 'draw'; reason: string };

export interface HandSummary {
  bakaze: string;
  kyoku: number;
  honba: number;
  /** The hand's first step. */
  start: number;
  result: HandResult | null;
  /** Score change per seat over the hand, riichi sticks included. */
  deltas: number[] | null;
}

export interface Replay {
  steps: TableState[];
  hands: HandSummary[];
  /** For each event, the latest step at or before it. */
  stepAt: number[];
}


/** An event's index scrambled into a well-spread non-negative number: the same index gives the same number. */
function scatter(at: number): number {
  let h = Math.imul(at + 1, 0x9e3779b1);
  h ^= h >>> 15;
  h = Math.imul(h, 0x85ebca6b);
  return (h ^ (h >>> 13)) >>> 0;
}

/** Live seat IDs start anywhere. Logs count from the first dealer. Undo only the dealer rotation,
 *  so repeats and later rounds leave the gap to the opening East's left. */
export type Deal = Pick<TableState, 'players' | 'oya' | 'kyoku'>;

export function openingSeat(deal: Deal, seat: number): number {
  return (windOf(seat, deal.oya, deal.players) + deal.kyoku - 1) % deal.players;
}

export function tablePlace(deal: Deal, seat: number, viewer: number): number {
  return placeOf(openingSeat(deal, seat), openingSeat(deal, viewer));
}

/** Where the called tile lies in a meld: from the left seat first, from across second, from the right last. */
export function calledIndex(actor: number, target: number, size: number): number {
  const from = placeOf(target, actor);
  return from === LEFT ? 0 : from === ACROSS ? 1 : size - 1;
}

/** The fields each event kind must name for the table to be drawn from it. A kind outside this table, or an event
 *  missing one of its fields, is refused: the table never stands in a default (East 1, zero points, a hand cut, no
 *  payment) for what the stream did not say. */
const EVENT_FIELDS: Readonly<Record<string, readonly (keyof MjaiEvent)[]>> = {
  start_game: [], end_kyoku: [], end_game: [],
  start_kyoku: ['bakaze', 'kyoku', 'honba', 'kyotaku', 'oya', 'scores', 'tehais', 'dora_marker'],
  tsumo: ['actor', 'pai'], dahai: ['actor', 'pai', 'tsumogiri'], reach: ['actor'], reach_accepted: ['actor', 'scores'],
  chi: ['actor', 'target', 'pai', 'consumed'], pon: ['actor', 'target', 'pai', 'consumed'],
  daiminkan: ['actor', 'target', 'pai', 'consumed'], ankan: ['actor', 'consumed'], kakan: ['actor', 'pai'], kita: ['actor', 'pai'],
  dora: ['dora_marker'], hora: ['actor', 'target', 'pai', 'tehai'],
  ryukyoku: ['reason'],
};

/** `e`, once it names every field its kind requires. */
export function checkEvent(e: MjaiEvent, at: number): MjaiEvent {
  const fields = Object.prototype.hasOwnProperty.call(EVENT_FIELDS, e.type) ? EVENT_FIELDS[e.type] : undefined;
  if (fields === undefined) throw new Error(`Event ${at} is of no known kind: ${e.type}.`);
  const missing = fields.filter(field => e[field] === undefined || e[field] === null);
  if (missing.length > 0) throw new Error(`Event ${at} (${e.type}) lacks ${missing.join(', ')}.`);
  return e;
}

/** Turn and counters are public even when an editor hand is incomplete. */
type Round = Pick<TableState, 'kind' | 'at' | 'actor' | 'turn' | 'scores' | 'kyotaku' | 'left'>;
function openingRound(e: MjaiEvent, at: number): Round {
  return { kind: 'draw', at, actor: null, turn: null, scores: [...e.scores!], kyotaku: e.kyotaku!, left: liveWall(rulesFor(e.scores!.length)) };
}

/** Advance the public part of an unfinished hand, independently of the concealed tile inventory. */
function advanceRound(s: Round, e: MjaiEvent, at: number): void {
  let kind: StepKind;
  switch (e.type) {
    case 'tsumo': s.left -= 1; kind = 'draw'; break;
    case 'reach': kind = 'riichi'; break;
    case 'dahai': kind = 'discard'; break;
    case 'chi': case 'pon': case 'daiminkan': case 'ankan': case 'kakan': kind = 'call'; break;
    case 'kita': kind = 'kita'; break;
    case 'reach_accepted': s.scores = [...e.scores!]; s.kyotaku += 1; return;
    default: return;
  }
  s.kind = kind;
  s.actor = e.actor!;
  s.turn = e.target ?? e.actor!;
  s.at = at;
}

/** The public table at an exact event boundary, including a payment between two replay steps. */
export function replayRound(events: MjaiEvent[], through = events.length - 1): Round {
  const round = openingRound(events[1], 1);
  for (let at = 2; at <= through; at++) advanceRound(round, events[at], at);
  return round;
}

export function replay(events: readonly MjaiEvent[]): Replay {
  const steps: TableState[] = [];
  const hands: HandSummary[] = [];
  const stepAt: number[] = [];
  let state: TableState | null = null;
  let sideways: boolean[] = [];
  let opening: number[] = [];
  const need = (): TableState => {
    if (state === null) throw new Error('A hand event before start_kyoku.');
    return state;
  };
  const seat = (value: number | undefined, players = need().players): number => {
    if (value === undefined || value < 0 || value >= players) throw new Error(`Not a seat: ${value}`);
    return value;
  };
  const push = (kind: StepKind, at: number, actor: number | null, word: Word | null = null, turn: number | null = actor): void => {
    const s = need();
    const fact = events[at];
    if (fact.tehai_seat !== undefined) {
      const observer = seat(fact.tehai_seat);
      const hand = [...fact.tehai!];
      const drawn = fact.tehai_drawn ?? null;
      if (drawn !== null) hand.splice(hand.lastIndexOf(drawn), 1);
      s.hands[observer] = sortTiles(hand);
      s.drawn[observer] = drawn;
    }
    s.kind = kind;
    s.at = at;
    s.actor = actor;
    s.turn = turn;
    s.word = word;
    steps.push(snapshot(s));
  };
  const pushPlay = (word: Word | null = null): void => {
    const s = need();
    push(s.kind, s.at, s.actor, word, s.turn);
  };
  const takeDrawnIntoHand = (s: TableState, actor: number): void => {
    const drawn = s.drawn[actor];
    if (drawn !== null) s.hands[actor].push(drawn);
    s.drawn[actor] = null;
  };

  events.forEach((e, at) => {
    checkEvent(e, at);
    // A discard's gap lasts its own step: whatever comes next, the hand closes up first.
    if (state !== null && state.gap !== null) {
      takeDrawnIntoHand(state, state.gap.seat);
      state.gap = null;
    }
    if (state !== null) advanceRound(state, e, at);
    switch (e.type) {
      case 'start_kyoku': {
        const tehais = e.tehais!.map(hand => [...hand!]);
        const players = e.scores!.length;
        const each = <T>(value: () => T): T[] => seatsOf(players).map(value);
        state = {
          ...openingRound(e, at), hand: hands.length, players,
          bakaze: e.bakaze!, kyoku: e.kyoku!, honba: e.honba!, oya: seat(e.oya, players),
          doras: [e.dora_marker!],
          hands: tehais, drawn: each(() => null), rivers: each(() => []), melds: each(() => []), kita: each(() => 0),
          riichi: each(() => false), lastDiscard: null, word: null, declared: [], win: null, beforePayment: null, deltas: null,
          faceUp: each(() => false), gap: null,
        };
        sideways = each(() => false);
        opening = [...state.scores];
        // A hand opens on the dealer's first draw in both logs and live games. The deal has no step of its own.
        hands.push({ bakaze: state.bakaze, kyoku: state.kyoku, honba: state.honba, start: steps.length, result: null, deltas: null });
        break;
      }
      case 'tsumo': {
        const s = need();
        const actor = seat(e.actor);
        s.drawn[actor] = e.pai!;
        pushPlay();
        break;
      }
      case 'reach': {
        const s = need();
        const actor = seat(e.actor);
        s.riichi[actor] = true;
        sideways[actor] = true;
        pushPlay('riichi');
        break;
      }
      case 'dahai': {
        const s = need();
        const actor = seat(e.actor);
        const pai = e.pai!;
        if (e.tsumogiri) {
          if (s.drawn[actor] !== pai && s.drawn[actor] !== HIDDEN) throw new Error(`Seat ${actor} discards ${pai} as drawn, but drew ${s.drawn[actor]}.`);
          s.drawn[actor] = null;
          s.gap = { seat: actor, index: null, placed: null };
        } else {
          // A hidden hand shows no tile's place: the gap opens at one of its hidden tiles, picked from the event's
          // place in the game, so it looks drawn from anywhere in the hand and stays put each time the step is shown.
          const sorted = sortTiles(s.hands[actor]);
          const hidden = sorted.filter(tile => tile === HIDDEN).length;
          const placed = s.hands[actor].includes(pai) ? s.hands[actor].indexOf(pai) : s.hands[actor].indexOf(HIDDEN);
          s.gap = { seat: actor, index: sorted.includes(pai) ? sorted.indexOf(pai) : sorted.indexOf(HIDDEN) + scatter(at) % hidden, placed };
          removePlayed(s.hands[actor], pai);
        }
        const declared = sideways[actor];
        s.rivers[actor].push({ pai, at, tsumogiri: e.tsumogiri!, riichi: declared, called: false });
        sideways[actor] = false;
        s.lastDiscard = { seat: actor, index: s.rivers[actor].length - 1 };
        pushPlay(declared ? 'riichi' : null);
        break;
      }
      case 'reach_accepted': need(); break;
      case 'chi':
      case 'pon':
      case 'daiminkan': {
        const s = need();
        const actor = seat(e.actor);
        const target = seat(e.target);
        const consumed = e.consumed!;
        consumed.forEach(pai => removePlayed(s.hands[actor], pai));
        const river = s.rivers[target];
        if (river.length > 0) river[river.length - 1].called = true;
        const tiles = sortTiles(consumed);
        const side = calledIndex(openingSeat(s, actor), openingSeat(s, target), tiles.length + 1);
        tiles.splice(side, 0, e.pai!);
        s.melds[actor].push({ tiles, side });
        s.lastDiscard = null;
        pushPlay(e.type === 'chi' ? 'chi' : e.type === 'pon' ? 'pon' : 'kan');
        break;
      }
      case 'ankan': {
        const s = need();
        const actor = seat(e.actor);
        takeDrawnIntoHand(s, actor);
        const consumed = e.consumed!;
        consumed.forEach(pai => removePlayed(s.hands[actor], pai));
        s.melds[actor].push({ tiles: sortTiles(consumed), side: null });
        pushPlay('kan');
        break;
      }
      case 'kakan': {
        const s = need();
        const actor = seat(e.actor);
        const pai = e.pai!;
        takeDrawnIntoHand(s, actor);
        removePlayed(s.hands[actor], pai);
        const pon = s.melds[actor].find(m => m.tiles.length === 3 && m.side !== null && kindOf(m.tiles[0]) === kindOf(pai));
        if (pon === undefined) throw new Error(`Seat ${actor} adds ${pai} to no pon.`);
        pon.added = pai;
        pushPlay('kan');
        break;
      }
      case 'kita': {
        // A North set aside at the river, from the hand or as drawn; its replacement comes as the next draw.
        const s = need();
        const actor = seat(e.actor);
        takeDrawnIntoHand(s, actor);
        removePlayed(s.hands[actor], e.pai!);
        s.kita[actor]++;
        s.lastDiscard = null;
        pushPlay('kita');
        break;
      }
      case 'dora': {
        const s = need();
        s.doras.push(e.dora_marker!);
        break;
      }
      case 'hora': {
        const s = need();
        const actor = seat(e.actor);
        const target = seat(e.target);
        const word = actor === target ? 'tsumo' : 'ron';
        // Every win on one discard declared on the table first, their hands face up and the points not yet paid, as
        // Tenhou shows it. A live table's private stream names the winners' hidden tiles here.
        if (events[at - 1]?.type !== 'hora') {
          const next = events.findIndex((other, i) => i > at && other.type !== 'hora');
          const wins = events.slice(at, next < 0 ? events.length : next);
          s.declared = wins.map(win => seat(win.actor));
          wins.forEach((win, i) => {
            const winner = s.declared[i];
            if (s.hands[winner].includes(HIDDEN)) {
              s.hands[winner] = [...checkEvent(win, at + i).tehai!];
              if (winner === target && s.drawn[winner] === HIDDEN) s.drawn[winner] = win.pai!;
            }
          });
          s.faceUp = s.faceUp.map((up, i) => up || s.declared.includes(i));
          push('declare', at, actor, word, target);
          s.declared = [];
        }
        // Every win of a double ron carries the hand's final scores and its own deltas: the table moves by each
        // win's deltas in turn, so one win's step shows the points as that win left them.
        s.kyotaku = 0;
        const summary = hands[hands.length - 1];
        const wins = summary.result?.kind === 'win' ? summary.result.wins : [];
        summary.result = { kind: 'win', wins: [...wins, { actor, target }] };
        // The payment belongs to this winner. Only the running balance needs every earlier share.
        s.beforePayment = wins.length === 0 || summary.deltas ? s.scores : null;
        s.deltas = e.deltas ?? null;
        summary.deltas = null;
        if (s.beforePayment && e.deltas) {
          const deltas = e.deltas;
          s.scores = s.beforePayment.map((score, i) => score + deltas[i]);
          summary.deltas = s.scores.map((score, i) => score - opening[i]);
        }
        s.win = wins.length;
        push('end', at, actor, word);
        s.win = null;
        s.beforePayment = null;
        s.deltas = null;
        break;
      }
      case 'ryukyoku': {
        const s = need();
        s.beforePayment = s.scores;
        const deltas = e.deltas;
        if (e.scores) s.scores = [...e.scores];
        else if (deltas) s.scores = s.scores.map((score, i) => score + deltas[i]);
        const summary = hands[hands.length - 1];
        summary.result = { kind: 'draw', reason: e.reason! };
        summary.deltas = e.scores || deltas ? s.scores.map((score, i) => score - opening[i]) : null;
        s.deltas = e.deltas ?? null;
        s.faceUp = (e.tehais ?? []).map(hand => hand !== null && hand !== undefined);
        // The hands a draw lays face up, which a live table's private stream has not shown before. Nine terminals are
        // declared on a draw, before the discard: the declarer's hand laid down holds the drawn tile too, so a hidden
        // draw is in that hand, not beside it.
        (e.tehais ?? []).forEach((hand, i) => {
          if (hand && s.hands[i].includes(HIDDEN)) {
            s.hands[i] = [...hand];
            if (s.drawn[i] === HIDDEN) s.drawn[i] = null;
          }
        });
        while (s.faceUp.length < s.players) s.faceUp.push(false);
        push('end', at, null, 'draw');
        if (e.reason === 'nagashi' && e.deltas?.some(n => n > 0)) push('nagashi', at, null);
        s.beforePayment = null;
        s.deltas = null;
        break;
      }
      case 'end_game': {
        if (state !== null) {
          // The scores the game ends on: the riichi sticks left on the table go to the top seat.
          if (e.scores) {
            state.scores = [...e.scores];
            state.kyotaku = 0;
            push('final', at, null);
          }
          push('summary', at, null);
        }
        break;
      }
      case 'start_game':
      case 'end_kyoku':
        break;
    }
    stepAt.push(steps.length - 1);
  });
  return { steps, hands, stepAt };
}

/** Each decision under the step it is made at. */
export function decisionsByStep(decisions: readonly ReviewDecision[], stepAt: readonly number[]): Map<number, ReviewDecision> {
  const byStep = new Map<number, ReviewDecision>();
  for (const decision of decisions) byStep.set(stepAt[decision.at], decision);
  return byStep;
}

/** The latest observation in this hand, never the preceding hand's final table. */
export function tilesAtStep(tiles: readonly ReviewTiles[], view: Replay, index: number): HeldTile[] {
  const step = view.steps[index];
  const start = view.steps[view.hands[step.hand].start].at;
  let low = 0;
  let high = tiles.length;
  while (low < high) {
    const mid = (low + high) >>> 1;
    if (tiles[mid].at <= step.at) low = mid + 1;
    else high = mid;
  }
  const entry = tiles[low - 1];
  return entry !== undefined && entry.at >= start ? entry.tiles : [];
}

/** The options stay for exactly one more frame; cards and hand odds still use the real decision. */
export function attackDecisionAtStep(byStep: ReadonlyMap<number, ReviewDecision>, steps: readonly TableState[], index: number): ReviewDecision | null {
  return byStep.get(index) ?? (index > 0 && steps[index - 1].hand === steps[index].hand ? byStep.get(index - 1) : null) ?? null;
}

/** Placement points plus the change from the rules' starting score, in the game's recorded pt unit. */
export function gameWorth(placePoints: readonly number[], pointsPerPt: number, place: number, score: number): number {
  const rules = rulesFor(placePoints.length);
  return (placePoints[place] + score - rules.points / rules.players) / pointsPerPt;
}

/** What a seat made over the game: its final score less its opening one, the sticks left to the top counted. */
export function gameChange(events: readonly { type: string; scores?: number[] }[], hands: readonly HandSummary[], seat: number): number | null {
  const opening = events.find(e => e.type === 'start_kyoku')?.scores;
  const end = events.find(e => e.type === 'end_game')?.scores;
  if (opening && end) return end[seat] - opening[seat];
  return hands.reduce<number | null>((sum, hand) => sum === null || !hand.deltas ? null : sum + hand.deltas[seat], 0);
}
