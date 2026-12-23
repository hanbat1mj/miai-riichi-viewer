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
/** The server's review (format 4) and the requests around it. */

import { rulesFor } from '../board/rules.js';
import { finalOrder } from '../board/seats.js';
import type { Players } from '../board/rules.js';
import type { RiichiStrings } from '../i18n/index.js';
import { stepInSearch } from './place.js';

import type { BranchRequest, HumanCheck, Review, ReviewDecision, ReviewMode, ReviewOption } from '../generated/contract.js';

/* What crosses the wire is the server's declaration (miai/riichi/wire.py), read through the generated contract:
 * - MjaiEvent: one MJAI event; every hand face up in a review, other seats' tiles `?` at a live table. Tile names
 *   1m..9m, 1p.., 1s.., E S W N P F C, 5mr 5pr 5sr. A win's `tehai` is the winner's concealed tiles without the winning
 *   tile; `tehai_seat` the observer of a timed private hand fact, whatever the event's actor.
 * - ReviewDecision: `at` the index of the event it follows; `played` the played option's index, null where the log
 *   cannot tell (a claim overridden by a higher one); `matched` whether that is Miai's likeliest, null where not judged;
 *   `options` likeliest first, each the MJAI event it is (`none` passes a claim), its chance and its outcome classes in
 *   units of 1/10000 in the server's 32-class order and `reward` what the game is expected to be worth after it, on the
 *   game end's scale (`gameWorth`) in 1/REWARD_UNIT; `speculative_discards`, where Miai's likeliest option is a riichi, a chi or a pon, the discards it
 *   leads to (the riichi's declaration tile, the call's discard), likeliest first, empty everywhere else; a decision
 *   shows them only where the log did not take that move (`followingDiscards`).
 * - ReviewTiles: the tables after each event that gives the reviewed seat a new observation, in event order; each held
 *   tile's relative opponents (next, opposite, previous), six point tiers each.
 * - Review (format 4): `miai_seats` the absolute seats Miai controls, in log order (display names carry no identity);
 *   `place_points` the bot's finish bonuses in rank order, empty if unavailable, and `points_per_pt` their unit; `results` each hand's result
 *   entry as the tenhou.net/6 log writes it (outcome.ts); `summary.agreement` the sum of each judged decision's
 *   closeness; a simulation's `branch` names the review whose hand Miai played on from the point where `at` of its
 *   events had happened, and where each draw and indicator after it came from; an edited game's `edited` the review it
 *   was edited from, the event its frame showed and the events edited.
 * - ReviewStatus answers GET /api/reviews/{id} (a done one carries its review); ReviewProgress answers the requests that
 *   ask for a review (a done one is read back by its id). A running one has `elapsed` seconds of the `estimate`; a failed
 *   edit's `conflict` is where the tracker could not follow the stream, and why. */
export type {
  EditConflict,
  HeldTile,
  MjaiEvent,
  Review,
  ReviewBranch,
  ReviewDecision,
  ReviewMode,
  ReviewOption,
  ReviewProgress,
  ReviewStatus,
  ReviewTiles,
} from '../generated/contract.js';
/** Where a branched hand's draws after its point come from: each seat's own recorded draws first
 *  (`recorded-draws`), or one wall drawn in its order (`recorded-wall`). */
export type Belief = BranchRequest['belief'];
/** An option's worth crosses the wire as a whole number of these parts. */
export const REWARD_UNIT = 100;

/** A policy alone supplies the choices on the board and their probabilities. */
export const policyOnly = (review: Review): boolean => review.decisions[0]?.options[0]?.classes.length === 0;

/** What an option gives up against the likeliest of its own list (a decision's options, or the discards a riichi or
 *  call leads to: each list is read at its own position), on the game end's scale: never above 0, in the order of the
 *  chances, 0 for a tie in chance. Null for the likeliest itself. */
export function worthAgainst(option: ReviewOption, pick: ReviewOption): number | null {
  return option === pick || option.reward === null || pick.reward === null ? null : (option.reward - pick.reward) / REWARD_UNIT;
}

/** What the game is expected to be worth after an option, on the game end's scale. */
export const worthOf = (option: ReviewOption): number | null => option.reward === null ? null : option.reward / REWARD_UNIT;

/** A worth or a difference in worth as the room writes it: tenths of a point, as fine as two readings of one position agree,
 *  signed; under a twentieth it is 0.0. */
export function worthText(difference: number): string {
  const tenths = Math.round(Math.abs(difference) * 10);
  return `${tenths === 0 ? '' : difference < 0 ? '−' : '+'}${(tenths / 10).toFixed(1)}`;
}

/** The discards Miai's riichi, chi or pon leads to, as a decision shows them: only where the log did not take that move.
 *  Where it did, the step after it is that very decision, judged, with the move played; the decision itself shows the
 *  move alone. */
export const followingDiscards = (d: ReviewDecision): ReviewOption[] => (d.played === 0 ? [] : d.speculative_discards);

/** What a review plays for; the server keeps each mode's values. */
import { REVIEW_MODES } from '../generated/contract.js';
export { REVIEW_MODES };

/** How near a played move is to Miai's own: its chance against the likeliest option's, 1 for the same move. */
export function closeness(d: ReviewDecision): number {
  if (d.played === null || !d.options.length) return 0;
  return d.options[d.played].p / Math.max(...d.options.map(o => o.p));
}

export type { Players } from '../board/rules.js';

/** The modes of a game of `players`, in their order: chase first, balanced, avoid the last place. */
export function modesFor(players: Players): readonly ReviewMode[] {
  return REVIEW_MODES[players];
}

/** H has the same goal as C. Switching table size keeps the goal. */
export function modeAcross(mode: ReviewMode, from: Players, to: Players): ReviewMode {
  if (from === to) return mode;
  return mode === 'human' ? 'avoid_third' : modesFor(to)[modesFor(from).indexOf(mode)];
}

/** A mode's name in the player's language. */
export function modeName(t: RiichiStrings, mode: ReviewMode): string {
  return { first: t.modeFirst, balanced: t.modeBalanced, avoid_fourth: t.modeAvoidFourth, avoid_third: t.modeAvoidThird, human: t.modeAvoidFourth }[mode];
}

/** The letter that names the Miai seats playing a mode at the live tables (Miai C), the same in every language. */
export const STYLE_LETTERS: Readonly<Record<ReviewMode, string>> = { first: 'A', balanced: 'B', avoid_fourth: 'C', avoid_third: 'C', human: 'H' };

/** What the hand-end and game-end frames read of a game: a review's, or a live table's so far. */
export type GameRecord = Pick<Review, 'names' | 'seat' | 'events' | 'results' | 'place_points' | 'points_per_pt'>;

/** A tenhou.net/6 log, as far as the page reads it before asking for a review. The server declares a log as an open
 * object (its `TenhouLog`): this is what the page reads of one. */
export type TenhouLog = {
  name?: string[];
  rule?: { disp?: string };
  log: unknown[];
};

/** Match recorded_fields and tenhou_deal. A flat result begins at the first string after the seat slots.
 *  An incomplete hand can identify a table, but an unreadable deal cannot outvote a readable one. */
function dealtPlayers(round: unknown): Players | null {
  if (!Array.isArray(round) || !Array.isArray(round[1])) return null;
  const fields = typeof round[13] === 'string' ? 14 : typeof round[16] === 'string' ? 17 : round.length;
  if (fields !== 13 && fields !== 14 && fields !== 16 && fields !== 17) return null;
  const players = fields <= 14 || round.slice(13, 16).every(slot => Array.isArray(slot) && !slot.length) ? 3 : 4;
  const scores = round[1];
  if (scores.length !== players && !(players === 3 && scores.length === 4 && scores[3] === 0)) return null;
  for (let seat = 0; seat < players; seat++) {
    const deal = round[4 + 3 * seat];
    if (!Array.isArray(deal) || (deal.length !== 13 && deal.length !== 14)) return null;
  }
  return players;
}

/** As in tenhou_table, a declaration needs a matching deal. Otherwise use the majority of readable deals.
 *  When there is no table to select, leave the player's table setting alone. */
export function logPlayers(log: TenhouLog | null): Players | null {
  if (log === null) return null;
  const deals = { 3: 0, 4: 0 };
  for (const round of log.log) {
    const players = dealtPlayers(round);
    if (players !== null) deals[players]++;
  }
  const disp = log.rule?.disp;
  if (typeof disp === 'string') {
    if (disp.includes('三')) return deals[3] ? 3 : null;
    if (disp.includes('四人')) return deals[4] ? 4 : null;
  }
  if ('ratingc' in log) {
    if (log.ratingc === 'PF3') return deals[3] ? 3 : null;
    if (log.ratingc === 'PF4') return deals[4] ? 4 : null;
  }
  if (deals[3] === deals[4]) return null;
  return deals[3] > deals[4] ? 3 : 4;
}

const VIEWER_LINK = /(?<![\w./])(?:https?:\/\/)?(?:www\.)?tenhou\.net\/[^\s#]*#json=/i;
const VIEWER_LINKS = new RegExp(VIEWER_LINK.source, 'gi');

/** A pasted tenhou.net/6 log, read here; null when the text is not one. A viewer link that carries its log
 *  (`tenhou.net/6/#json=…`, percent-encoded or not, whatever follows the log) is that log. So are a game's rounds a
 *  line each, as Mahjong Soul replay converters copy them for NAGA's custom analysis (`tenhou.net/5/#json=…` or
 *  `tenhou.net/6/#json=…`, a round per line): the lines' rounds in their order, under the fields they all share.
 *  Text that carries more than one viewer link is never one log, so no line is left unread. */
export function pastedLog(text: string): TenhouLog | null {
  const whole = oneLog(text);
  if (whole !== null) return whole;
  const lines = text.split('\n').filter(line => line.trim() !== '');
  if (lines.length < 2) return null;
  const logs = lines.map(oneLog);
  if (!logs.every((log): log is TenhouLog => log !== null)) return null;
  // Exporters may write the same header fields in a different order on each line.
  const fields = ({ log: _log, ...rest }: TenhouLog): string => JSON.stringify(rest, (_key, value) =>
    value && typeof value === 'object' && !Array.isArray(value)
      ? Object.fromEntries(Object.keys(value).sort().map(key => [key, value[key]])) : value);
  if (logs.some(log => fields(log) !== fields(logs[0]))) return null;
  return { ...logs[0], log: logs.flatMap(log => log.log) };
}

function oneLog(text: string): TenhouLog | null {
  const trimmed = text.trim();
  if ((trimmed.match(VIEWER_LINKS) ?? []).length > 1) return null;
  const viewer = VIEWER_LINK.exec(trimmed);
  const carried = viewer ? trimmed.slice(viewer.index + viewer[0].length) : trimmed;
  for (const read of [(s: string) => s, decodeURIComponent]) {
    try {
      const spelled = read(carried);
      const parsed: unknown = JSON.parse(spelled.slice(0, spelled.lastIndexOf('}') + 1));
      if (typeof parsed === 'object' && parsed !== null && 'log' in parsed &&
          Array.isArray(parsed.log) && parsed.log.some(Array.isArray)) return parsed as TenhouLog;
    } catch {
      // not a log in this spelling
    }
  }
  return null;
}

// What the server reads as a game link (`link_in`, `parse_link` in miai/riichi/server): a web address, alone or among
// a client's share words (a game site's address may come without https://), or a bare Tenhou log id.
const WEB_ADDRESS = /(?:https?:\/\/|(?<![\w./]))(?:(?:www\.)?tenhou\.net|(?<majsoul>game\.maj-soul\.(?:com|net)|game\.mahjongsoul\.com|mahjongsoul\.game\.yo-star\.com))\/[^\s"'<>]|https?:\/\/[^\s"'<>]/i;
const TENHOU_LOG_ID = /^\d{10}gm-[0-9a-f]{4}-[0-9a-f]{4,5}-[0-9a-f]{8}$/;
// The start of one, as it is typed: a scheme, a game site's address without one, or a log id.
const ADDRESS_STARTS = ['https://', 'http://', 'tenhou.net/', 'www.tenhou.net/', 'game.maj-soul.com/', 'game.maj-soul.net/',
  'game.mahjongsoul.com/', 'mahjongsoul.game.yo-star.com/', 'riichi.miai.moe/'];
const LOG_ID_START = /^\d{1,10}(?:g(?:m(?:-[0-9a-f-]*)?)?)?$/;
// A Riichi City (麻雀一番街) log id, read through CityLogs (miai/riichi/riichi_city.py); `@n` names the viewing seat.
const RIICHI_CITY_ID = /^[0-9a-v]{20}(?:@[0-3])?$/;
const RIICHI_CITY_START = /^[0-9a-v]{1,20}(?:@[0-3]?)?$/;

// A review of this site's, alone or among other words, with or without https:// and its step (`?at=`).
const OWN_REVIEW = /(?:https?:\/\/|(?<![\w./]))riichi\.miai\.moe\/r\/([0-9a-f]{20})\/?(\?[^\s#"'<>]*)?(?=$|[\s#"'<>])/;

// The web edition's own reviews, at its own address.
const WEB_REVIEW = /(?:https?:\/\/|(?<![\w./]))([\w.-]+(?::\d+)?)\/r\/([0-9a-f]{20})\/?(\?[^\s#"'<>]*)?(?=$|[\s#"'<>])/;

/** The page of a review at `host` that pasted text names; null when it names none. */
export function pastedReviewAt(host: string, text: string): string | null {
  const found = WEB_REVIEW.exec(text.trim());
  if (found === null || found[1] !== host) return null;
  const step = stepInSearch(found[3] ?? '');
  return `/r/${found[2]}${step === undefined ? '' : `?at=${step}`}`;
}

/** The page of this site's review that pasted text names, at the step its address names: null when it names none. */
export function pastedReview(text: string): string | null {
  const found = OWN_REVIEW.exec(text.trim());
  if (found === null) return null;
  const step = stepInSearch(found[2] ?? '');
  return `/r/${found[1]}${step === undefined ? '' : `?at=${step}`}`;
}

/** What pasted text is: a log read here, a link for the server to read, one of this site's reviews, or neither. */
export type PastedKind = 'log' | 'link' | 'majsoul' | 'review' | 'neither';

export function pastedKind(text: string): PastedKind {
  const trimmed = text.trim();
  if (pastedLog(trimmed) !== null) return 'log';
  if (pastedReview(trimmed) !== null) return 'review';
  const address = WEB_ADDRESS.exec(trimmed);
  if (address?.groups?.majsoul) return 'majsoul';
  return address !== null || TENHOU_LOG_ID.test(trimmed) || RIICHI_CITY_ID.test(trimmed) ? 'link' : 'neither';
}

export function canReadLink(kind: PastedKind, services: HumanCheck | null): boolean {
  return kind === 'link' || (kind === 'majsoul' && services?.majsoul_links === true);
}

/** Whether text that is neither a log nor a link may still become one as it is typed: a log not closed with `}` yet,
 *  or the start of a web address or log id. */
export function stillTyped(text: string): boolean {
  const trimmed = text.trim();
  if (trimmed === '') return true;
  if (trimmed.startsWith('{')) return !trimmed.endsWith('}');
  return ADDRESS_STARTS.some(start => start.startsWith(trimmed)) || LOG_ID_START.test(trimmed) || RIICHI_CITY_START.test(trimmed);
}

/** How much a move gives up against Miai's pick, the way Japanese books write a loss: a triangle in place of the minus sign. */
export const lossText = (difference: number): string => `▲${(Math.round(Math.abs(difference) * 10) / 10).toFixed(1)}`;

/** A judged decision's loss on average over the game, in thousandths: players differ in its second decimal. */
export const meanLossText = (difference: number): string => `▲${(Math.round(Math.abs(difference) * 1000) / 1000).toFixed(3)}`;

/** What the seat's own moves gave up against Miai's picks: a judged decision's loss on average over the game, and what
 *  its bad moves gave up in all. */
export function lossesOf(review: Review): { mean: number; bad: number } | null {
  let all = 0;
  let bad = 0;
  let judged = 0;
  for (const d of review.decisions) {
    if (d.options.some(o => o.reward === null)) return null;
    // What the review does not judge is in neither figure, as it is in neither rate.
    if (d.played === null || d.matched === null) continue;
    const loss = d.options[0].reward! - d.options[d.played].reward!;
    judged += 1;
    all += loss;
    if (d.bad) bad += loss;
  }
  return { mean: judged === 0 ? 0 : -all / judged / REWARD_UNIT, bad: -bad / REWARD_UNIT };
}

/** A bad move gives up at least this part of the way from the first place's bonus to the last's. NAGA's line for a bad
 *  move since December 2026: 0.6 pt where the places are 225 pt apart (+90, +45, 0, -135). */
const BAD_LOSS_SHARE = 0.6 / 225;

/** What a move of this review gives up, in pt, to be a bad one; null where the review does not say what its places are
 *  worth or what a move gives up, and a bad move is one under Miai's 1%. */
export function badLossOf(review: Review): number | null {
  const { place_points: places, points_per_pt: perPt } = review;
  if (perPt === null || places.length === 0 || review.decisions.some(d => d.options.some(o => o.reward === null))) return null;
  // In whole hundredths, as the worths are.
  return Math.round((Math.max(...places) - Math.min(...places)) / perPt * BAD_LOSS_SHARE * REWARD_UNIT) / REWARD_UNIT;
}

/** The review with its bad moves told by what they give up instead of by their chance. */
export function gradedByLoss(review: Review): Review {
  const line = badLossOf(review);
  if (line === null) return review;
  const decisions = review.decisions.map(d => d.played === null || d.matched === null ? d
    : { ...d, bad: !d.matched && (d.options[0].reward! - d.options[d.played].reward!) / REWARD_UNIT >= line });
  return { ...review, decisions, summary: { ...review.summary, bad: decisions.filter(d => d.bad).length } };
}

/** A bad move that gives up at least this much against Miai's pick, in pt, is a big one. */
const BIG_BLUNDER_LOSS = 1.0;

/** How a judged decision went wrong: `doubtful` is not Miai's pick but gives up little, `bad` gives up `badLossOf` or
 *  more, `big` BIG_BLUNDER_LOSS or more. Null for Miai's own move and for one not judged. */
export type Fault = 'doubtful' | 'bad' | 'big';

export function faultOf(d: ReviewDecision): Fault | null {
  if (d.played === null || d.matched !== false) return null;
  if (!d.bad) return 'doubtful';
  const pick = d.options[0].reward, made = d.options[d.played].reward;
  return pick !== null && made !== null && (pick - made) / REWARD_UNIT >= BIG_BLUNDER_LOSS ? 'big' : 'bad';
}

/** The game's result for the seat, split into what its own moves gave up against Miai's picks (`skill`) and the rest
 *  (`luck`: deals, draws and the other seats), in pt on the game end's scale. Each judged decision's loss is skill;
 *  the change in Miai's expectation between one of the seat's moves and its next decision is luck, as is the step from
 *  the game's even start to the first decision and from the last move to the result. `hands` splits both by hand, in
 *  the order the game's hands start. Null where the review has no finish bonuses or a decision has no expectation. */
export interface LuckSplit {
  result: number;
  skill: number;
  luck: number;
  hands: { skill: number; luck: number }[];
}

export function luckOf(review: Review): LuckSplit | null {
  const { place_points: placePoints, points_per_pt: perPt } = review;
  const end = review.events.find(e => e.type === 'end_game')?.scores;
  if (perPt === null || placePoints.length === 0 || !end || end.length !== placePoints.length) return null;
  const rules = rulesFor(placePoints.length);
  const order = finalOrder(end, review.events);
  const even = placePoints.reduce((sum, p) => sum + p, 0) / placePoints.length;
  const result = (placePoints[order.indexOf(review.seat)] - even + end[review.seat] - rules.points / rules.players) / perPt;

  const handAt: number[] = [];
  let hand = -1;
  review.events.forEach(e => { if (e.type === 'start_kyoku') hand += 1; handAt.push(Math.max(hand, 0)); });
  const hands = Array.from({ length: hand + 1 }, () => ({ skill: 0, luck: 0 }));
  if (hands.length === 0) return null;
  let skill = 0;
  let before = 0;
  for (const d of review.decisions) {
    const pick = d.options[0].reward;
    if (pick === null) return null;
    const row = hands[handAt[d.at]];
    row.luck += pick / REWARD_UNIT - before;
    let made = pick;
    if (d.played !== null && d.matched !== null) {
      const reward = d.options[d.played].reward;
      if (reward === null) return null;
      made = reward;
    }
    row.skill += (made - pick) / REWARD_UNIT;
    skill += (made - pick) / REWARD_UNIT;
    before = made / REWARD_UNIT;
  }
  hands[hands.length - 1].luck += result - before;
  return { result, skill, luck: result - skill, hands };
}

export type LuckVerdict = 'good' | 'even' | 'bad';

/** How much luck reads as good or bad, in pt: half of the average step between two finishing places. */
export function luckLineOf(review: Review): number {
  const { place_points: placePoints, points_per_pt: perPt } = review;
  return (placePoints[0] - placePoints[placePoints.length - 1]) / (placePoints.length - 1) / 2 / perPt!;
}

export function luckVerdict(split: LuckSplit, line: number): LuckVerdict {
  return split.luck >= line ? 'good' : split.luck <= -line ? 'bad' : 'even';
}

/** A pt figure to one decimal with its sign; a minus is the typographic one. */
export function signedPt(value: number): string {
  const v = Math.round(value * 10) / 10;
  return v > 0 ? `+${v.toFixed(1)}` : v < 0 ? `−${(-v).toFixed(1)}` : '±0.0';
}

/** The reviewed seat's final place, 1 first; null for a game without its end. */
export function finalPlaceOf(review: Review): number | null {
  const end = review.events.find(e => e.type === 'end_game')?.scores;
  return end ? finalOrder(end, review.events).indexOf(review.seat) + 1 : null;
}
