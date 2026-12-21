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
import type { Replay } from '../board/replay';
import { badLossOf, faultOf, lossText, REWARD_UNIT } from './review';
import type { Fault, Review, ReviewDecision } from './review';

const WIND_INDEX: Record<string, number> = { E: 0, S: 1, W: 2, N: 3 };
/** A press this near a mark, in window px, takes the mark; a drag takes whatever turn it is over. */
const CATCH = 8;
const FAULTS: readonly Fault[] = ['doubtful', 'bad', 'big'];

const SCOPE_KEY = 'riichi-review-timeline';
type Scope = 'hand' | 'game';

/** Whether the bar holds the hand on the table or the whole game; kept for the next review. */
function useScope(): [Scope, (scope: Scope) => void] {
  const [scope, setScope] = React.useState<Scope>(() => {
    try { return localStorage.getItem(SCOPE_KEY) === 'game' ? 'game' : 'hand'; } catch { return 'hand'; }
  });
  const change = (to: Scope) => {
    setScope(to);
    try { localStorage.setItem(SCOPE_KEY, to); } catch { /* page preference only */ }
  };
  return [scope, change];
}

/** The hand on the table, or the whole game, on one bar: a place for each of the seat's turns and each hand's start and
 *  end, evenly spaced, a mark on every move that is not Miai's, and the step on the table. A press or a drag goes to
 *  the turn under the pointer. The game's end belongs to no hand, so there the bar holds the whole game. */
export function Timeline(props: {
  review: Review; view: Replay; byStep: Map<number, ReviewDecision>;
  /** The steps by turn, as the turn buttons stop. */
  stops: readonly number[];
  step: number; onGo: (step: number) => void;
}): JSX.Element {
  const t = useStrings(strings);
  const helpId = React.useId();
  const { review, view, byStep, step } = props;
  const names: Record<Fault, string> = { doubtful: t.doubtfulMove, bad: t.badMove, big: t.bigBadMove };
  const badLoss = React.useMemo(() => badLossOf(review), [review]);
  const [scope, setScope] = useScope();
  const state = view.steps[step];
  const ended = state.kind === 'summary' || state.kind === 'final';
  const wanted = scope === 'game' || ended ? null : state.hand;
  // A drag keeps the range it began on, though it leaves the game's end for a hand.
  const [held, setHeld] = React.useState<{ hand: number | null } | null>(null);
  const hand = held === null ? wanted : held.hand;
  const stops = React.useMemo(() => {
    const all = [...new Set([...view.hands.map(h => h.start), ...props.stops])].sort((a, b) => a - b);
    return hand === null ? all : all.filter(at => view.steps[at].hand === hand && view.steps[at].kind !== 'summary' && view.steps[at].kind !== 'final');
  }, [view, props.stops, hand]);
  const marks = React.useMemo(() => stops.flatMap((at, i) => {
    const decision = byStep.get(at);
    const fault = decision ? faultOf(decision) : null;
    return fault === null ? [] : [{ i, fault }];
  }), [stops, byStep]);
  /** The seat's turn in its hand at each stop: its draws so far. */
  const turns = React.useMemo(() => {
    const drawn: number[] = [];
    let n = 0;
    review.events.forEach(e => {
      if (e.type === 'start_kyoku') n = 0;
      if (e.type === 'tsumo' && e.actor === review.seat) n += 1;
      drawn.push(n);
    });
    return drawn;
  }, [review]);
  const last = Math.max(1, stops.length - 1);
  const track = React.useRef<HTMLDivElement>(null);
  const [over, setOver] = React.useState<number | null>(null);
  const pressedAt = React.useRef<number | null>(null);
  const dragging = React.useRef(false);

  // A step between two stops (another seat's play) stands between their places.
  const next = stops.findIndex(at => at >= step);
  const place = next < 0 ? last : next === 0 || stops[next] === step ? next
    : next - 1 + (step - stops[next - 1]) / (stops[next] - stops[next - 1]);
  const percent = (i: number) => `${i / last * 100}%`;

  const stopAt = (clientX: number, catching: boolean): number => {
    const box = track.current!.getBoundingClientRect();
    const x = clientX - box.left;
    if (catching) {
      const near = marks.map(mark => ({ i: mark.i, off: Math.abs(mark.i / last * box.width - x) }))
        .filter(mark => mark.off <= CATCH).sort((a, b) => a.off - b.off)[0];
      if (near !== undefined) return near.i;
    }
    return Math.min(last, Math.max(0, Math.round(x / box.width * last)));
  };
  const go = (i: number) => { if (stops[i] !== undefined && stops[i] !== step) props.onGo(stops[i]); };
  const release = () => { pressedAt.current = null; dragging.current = false; setHeld(null); };

  const turnAt = (at: number) => Math.max(1, turns[view.steps[at].at]);
  const describe = (i: number): string => {
    const at = stops[i], state = view.steps[at], hand = view.hands[state.hand];
    if (state.kind === 'summary' || state.kind === 'final') return t.gameEnd;
    const round = t.roundShort(WIND_INDEX[hand.bakaze] ?? 0, hand.kyoku) + (hand.honba ? t.honba(hand.honba) : '');
    const decision = byStep.get(at);
    if (decision === undefined) return round;
    const fault = faultOf(decision);
    const pick = decision.options[0].reward, made = decision.played === null ? null : decision.options[decision.played].reward;
    return [round, t.timelineTurn(turnAt(at)),
      ...(fault === null ? [] : [names[fault] + (pick === null || made === null ? '' : ` ${lossText((pick - made) / REWARD_UNIT)}pt`)])].join(' · ');
  };

  return (
    <div className={hand === null ? 'timeline' : 'timeline one-hand'}>
      <div className="timeline-scope" role="group" aria-label={t.timeline}>
        <button type="button" aria-pressed={hand !== null} disabled={ended} onClick={() => setScope('hand')}>{t.timelineHand}</button>
        <button type="button" aria-pressed={hand === null} onClick={() => setScope('game')}>{t.timelineGame}</button>
      </div>
      <div className="timeline-track" ref={track} role="slider" tabIndex={0} aria-label={t.timeline}
        aria-valuemin={0} aria-valuemax={last} aria-valuenow={Math.round(place)} aria-valuetext={describe(Math.min(last, Math.floor(place)))}
        onPointerDown={e => {
          if (e.button !== 0) return;
          e.currentTarget.setPointerCapture(e.pointerId);
          pressedAt.current = e.clientX;
          setHeld({ hand });
          const i = stopAt(e.clientX, true);
          setOver(i);
          go(i);
        }}
        onPointerMove={e => {
          if (pressedAt.current !== null && Math.abs(e.clientX - pressedAt.current) > 3) dragging.current = true;
          // Until it moves, a press holds what it caught.
          if (pressedAt.current !== null && !dragging.current) return;
          const i = stopAt(e.clientX, !dragging.current);
          setOver(i);
          if (dragging.current) go(i);
        }}
        onPointerUp={() => { release(); setOver(null); }}
        onPointerCancel={() => { release(); setOver(null); }}
        onPointerLeave={() => { if (pressedAt.current === null) setOver(null); }}>
        <span className="timeline-line" />
        {hand !== null && stops.map((at, i) => {
          // A turn is numbered at its first place: a call offered in it has a place of its own.
          if (!byStep.has(at)) return null;
          const turn = turnAt(at);
          const first = stops.findIndex(other => byStep.has(other) && turnAt(other) === turn) === i;
          return first ? <span className="timeline-turn" key={at} style={{ left: percent(i) }}>{turn}</span> : null;
        })}
        {hand === null && view.hands.map((hand, h) => {
          const from = stops.indexOf(hand.start);
          const to = view.hands[h + 1] === undefined ? last : stops.indexOf(view.hands[h + 1].start);
          return (
            <span className="timeline-hand" key={hand.start} style={{ left: percent(from), width: percent(to - from) }}>
              {/* The honba drops to a second line, out of sight, where the hand is too short for it. */}
              <span><b>{t.roundShort(WIND_INDEX[hand.bakaze] ?? 0, hand.kyoku)}</b>{hand.honba ? <b>{t.honba(hand.honba)}</b> : null}</span>
            </span>
          );
        })}
        <span className="timeline-done" style={{ width: percent(place) }} />
        {/* The big ones last, so they lie over their neighbours. */}
        {FAULTS.map(fault => marks.filter(mark => mark.fault === fault).map(mark => (
          <span className={`mark ${fault}`} key={mark.i} style={{ left: percent(mark.i) }} />)))}
        <span className="timeline-at" style={{ left: percent(place) }} />
        {over !== null && <span className="timeline-tip" style={{ left: percent(over), transform: `translateX(-${over / last * 100}%)` }}>{describe(over)}</span>}
      </div>
      <div className="timeline-key">
        {FAULTS.map(fault => <span key={fault}><i className={`mark ${fault}`} />{names[fault]}</span>)}
        <span className="nav-help stat-help" tabIndex={0} role="img" aria-label={t.marksHelp} aria-describedby={helpId}>
          ?
          <span className="nav-help-tip" role="tooltip" id={helpId}>
            {FAULTS.map((fault, i) => (
              <span className="nav-help-row" key={fault}><b>{names[fault]}</b><span>{[t.marksDoubtful(badLoss), t.marksBad(badLoss), t.marksBigBad][i]}</span></span>))}
          </span>
        </span>
      </div>
    </div>
  );
}
