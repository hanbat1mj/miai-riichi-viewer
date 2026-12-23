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
/** A review on a phone, in the window's own px instead of the scaled canvas: its summary, the table with the decision
 *  under it, and the hands. The computer's room is `review/RoomView.tsx`; both read the same review and its steps. */

import React from 'react';
import { useStrings } from '@miai/ui';
import { strings } from '../i18n';
import type { RiichiStrings } from '../i18n';
import { gameChange } from '../board/replay';
import type { HandSummary } from '../board/replay';
import { placeNames, tableNames } from '../board/live';
import { addComparison, reviewOffers } from '../comparisons';
import type { Offer } from '../comparisons';
import { Fit } from '../Fit';
import type { RoomViewProps } from '../review/RoomView';
import { bigBlundersOf, PLAYED_BADLY, PLAYED_WELL, skillVerdict, Stars, starsFor } from '../review/Report';
import { decisionAt, readReview } from '../review/reviewStep';
import type { ReadReview } from '../review/reviewStep';
import { faultOf, finalPlaceOf, gradedByLoss, lossesOf, luckLineOf, luckOf, luckVerdict, modeName, REWARD_UNIT, signedPt } from '../review/review';
import type { Review } from '../review/review';
import type { ModelReviews } from '../review/models';
import { Original } from '../web/Web';
import { givenUp, lossOf, moveName, MoveTiles, PhoneDecision } from './PhoneDecision';
import type { AnalysisTab } from './PhoneDecision';
import { PhoneHand, PhoneTable, PhoneTimeline, TABLE } from './PhoneTable';
import { phoneStrings } from './strings';
import './phone.css';

const WIND_INDEX: Record<string, number> = { E: 0, S: 1, W: 2, N: 3 };
type Screen = 'summary' | 'scene' | 'hands';

/** The wait for a review, or why there is none, in the room's frame. */
export function PhoneShell(props: { message: React.ReactNode; onHome: () => void; detail?: React.ReactNode; connected: boolean }): JSX.Element {
  const t = useStrings(strings);
  return (
    <div className="phone">
      <header className="ph-head"><BackButton label={t.backHome} onClick={props.onHome} /></header>
      <div className="ph-message"><p role="status">{props.message}</p>{props.detail}<Original /></div>
    </div>
  );
}

function Chevron(props: { kind: 'prev' | 'next' }): JSX.Element {
  return (
    <svg className="ph-chevron" viewBox="0 0 24 24" aria-hidden="true">
      <path d={props.kind === 'prev' ? 'M15 5l-7 7 7 7' : 'M9 5l7 7-7 7'} fill="none" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function BackButton(props: { label: string; onClick: () => void }): JSX.Element {
  return <button type="button" className="ph-icon" aria-label={props.label} onClick={props.onClick}><Chevron kind="prev" /></button>;
}

function round(t: RiichiStrings, hand: HandSummary): string {
  const wind = WIND_INDEX[hand.bakaze] ?? 0;
  return hand.honba ? t.roundShort(wind, hand.kyoku) + t.honba(hand.honba) : t.round(wind, hand.kyoku);
}

const points = (n: number): string => Math.abs(n).toLocaleString('en-US');
const signedPoints = (n: number | null): string => (n === null ? '–' : n > 0 ? `+${points(n)}` : n < 0 ? `−${points(n)}` : '±0');
const tone = (n: number | null): string => (n === null || n === 0 ? '' : n > 0 ? 'pos' : 'neg');

/** The window's inner size, followed. */
function useWindow(): { width: number; height: number } {
  const read = () => ({ width: window.innerWidth, height: window.innerHeight });
  const [size, setSize] = React.useState(read);
  React.useEffect(() => {
    const update = () => setSize(read());
    window.addEventListener('resize', update);
    return () => window.removeEventListener('resize', update);
  }, []);
  return size;
}

/** The seat's turn in its hand at a step: its draws so far. */
function turnAt(read: ReadReview, step: number): number {
  const { steps, hands } = read.view;
  return Math.max(1, steps.slice(hands[steps[step].hand].start, step + 1).filter(s => s.kind === 'draw' && s.actor === read.review.seat).length);
}

export function PhoneRoom(props: Pick<RoomViewProps, 'models' | 'initialStep' | 'onStep' | 'onHome' | 'branching'>): JSX.Element {
  const t = useStrings(strings);
  const p = useStrings(phoneStrings);
  const { models, branching } = props;
  const { seating, current } = models;
  const graded = React.useMemo(() => gradedByLoss(current.review), [current.review]);
  const read = React.useMemo(() => readReview(graded), [graded]);
  const { view, byStep } = read;
  const { steps, hands, stepAt } = view;
  const original = seating.branch?.review ?? seating.edited?.review;
  const names = original == null || seating.branch !== undefined ? tableNames(steps[0], seating.names, seating.seat, seating.miai_seats, t)
    : placeNames(steps[0], seating.names.length, seating.seat, t);
  const review: Review = { ...graded, names };
  // The table stops at the seat's own decisions and at each hand's and the game's result.
  const { stops, badStops } = React.useMemo(() => {
    const stops: number[] = [], badStops: number[] = [];
    steps.forEach((s, i) => {
      const d = byStep.get(i), fault = d ? faultOf(d) : null;
      if (d || s.kind === 'end' || s.kind === 'nagashi' || s.kind === 'final') stops.push(i);
      if (fault === 'bad' || fault === 'big') badStops.push(i);
    });
    return { stops, badStops };
  }, [steps, byStep]);
  const end = steps[steps.length - 1]?.kind === 'summary' ? steps.length - 1 : undefined;
  const opening = badStops[0] ?? stops[0] ?? 0;
  const [asked] = React.useState(() => (props.initialStep !== undefined ? Math.min(Math.max(props.initialStep, 0), steps.length - 1)
    : (graded.branch ? stepAt[graded.branch.at - 1] : undefined) ?? (graded.edited ? stepAt[graded.edited.focus] : undefined) ?? end ?? opening));
  const [screen, setScreen] = React.useState<Screen>(asked === end ? 'summary' : 'scene');
  const [idx, setIdx] = React.useState(asked === end ? opening : asked);
  const [tab, setTab] = React.useState<AnalysisTab>('ranking');
  const [openHands, setOpenHands] = React.useState(false);
  const [menu, setMenu] = React.useState(false);
  const sheet = React.useRef<HTMLDivElement>(null);
  const at = React.useMemo(() => decisionAt(read, idx), [read, idx]);

  const show = (next: Screen) => {
    setScreen(next);
    if (next === 'scene') props.onStep?.(idx);
    else if (next === 'summary' && end !== undefined) props.onStep?.(end);
  };
  const go = (step: number | undefined) => {
    if (step === undefined) return;
    setIdx(step);
    setScreen('scene');
    props.onStep?.(step);
  };
  const before = (list: readonly number[]) => [...list].reverse().find(i => i < idx);
  const after = (list: readonly number[]) => list.find(i => i > idx);
  const beside = (by: 1 | -1) => (steps[idx + by] === undefined || steps[idx + by].kind === 'summary' ? undefined : idx + by);
  React.useEffect(() => { if (sheet.current) sheet.current.scrollTop = 0; }, [idx, tab]);

  const keys = React.useRef({ go, before, after, stops, on: false });
  keys.current = { go, before, after, stops, on: screen === 'scene' && !menu };
  React.useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const { go, before, after, stops, on } = keys.current;
      if (!on || e.altKey || e.ctrlKey || e.metaKey || (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight')) return;
      e.preventDefault();
      go(e.key === 'ArrowLeft' ? before(stops) : after(stops));
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  // The table takes the window's width; in a short window it gives some of its height to the decision under it.
  const size = useWindow();
  const wide = size.width / TABLE.width;
  const scale = Math.max(Math.min(wide, 0.78), Math.min(wide, 1.25, (size.height - 432) / TABLE.height));
  const tile = Math.min(30, Math.floor((size.width - 24) / 14));
  const st = steps[idx];
  const ended = st.kind === 'declare' || st.kind === 'end' || st.kind === 'nagashi' || st.kind === 'final';
  const open = (path: string | null | undefined) => { if (path) window.open(path, '_blank', 'noopener'); setMenu(false); };

  return (
    <div className="phone" style={{ '--hand': `${tile}px` } as React.CSSProperties}>
      <header className="ph-head">
        <BackButton label={t.backHome} onClick={props.onHome} />
        <nav className="ph-screens" aria-label={p.screens}>
          {(['summary', 'scene', 'hands'] as const).map(name => (
            <button type="button" key={name} aria-pressed={screen === name} disabled={name === 'summary' && end === undefined} onClick={() => show(name)}><Fit>{p[name]}</Fit></button>
          ))}
        </nav>
        <button type="button" className="ph-icon" aria-label={p.more} aria-haspopup="dialog" onClick={() => setMenu(true)}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="5" cy="12" r="2" /><circle cx="12" cy="12" r="2" /><circle cx="19" cy="12" r="2" /></svg>
        </button>
      </header>

      {screen === 'summary' && <>
        <Summary review={review} read={read} badStops={badStops} onGo={go} />
        <footer className="ph-foot"><button type="button" className="ph-main" onClick={() => go(opening)}>{badStops.length > 0 ? p.first : p.start}</button></footer>
      </>}

      {screen === 'hands' && <Hands review={review} read={read} onGo={hand => go(stops.find(i => i >= hands[hand].start && steps[i].hand === hand) ?? hands[hand].start)} />}

      {screen === 'scene' && <>
        <PhoneTable state={st} viewer={review.seat} scale={scale} onStep={by => go(beside(by))} />
        <PhoneHand at={at} />
        <PhoneTimeline view={view} viewer={review.seat} byStep={byStep} stops={stops} step={idx} onGo={go} />
        <div className="ph-sheet" ref={sheet}>
          <PhoneDecision at={{ ...at, review }} step={idx} openHands={openHands} tab={tab} onTab={setTab} />
          <Original />
        </div>
        <footer className="ph-foot ph-steps">
          <button type="button" className="soft" disabled={before(badStops) === undefined} onClick={() => go(before(badStops))}><Fit>{p.prevBad}</Fit></button>
          <button type="button" className="step" aria-label={p.prev} disabled={before(stops) === undefined} onClick={() => go(before(stops))}><Chevron kind="prev" /></button>
          <button type="button" className="step" aria-label={p.next} disabled={after(stops) === undefined} onClick={() => go(after(stops))}><Chevron kind="next" /></button>
          <button type="button" className="ph-main" disabled={after(badStops) === undefined} onClick={() => go(after(badStops))}><Fit>{p.nextBad}</Fit></button>
        </footer>
      </>}

      {menu && (
        <Menu onClose={() => setMenu(false)}>
          {models.choose !== null && <Models models={models} onChosen={() => setMenu(false)} />}
          {screen === 'scene' && <button type="button" onClick={() => { setOpenHands(on => !on); setMenu(false); }}>{openHands ? p.hideHands : p.openHands}</button>}
          {screen === 'scene' && st.kind !== 'final' && branching?.edit && <button type="button" onClick={() => open(branching.edit!(st.at + 1))}>{p.edit}</button>}
          {screen === 'scene' && !ended && !current.external && branching && <button type="button" onClick={() => open(branching.simulate(st.at + 1, 'recorded-draws'))}>{p.simulate}</button>}
          {original != null && branching && <button type="button" onClick={() => branching.original(original)}>{p.original}</button>}
        </Menu>
      )}
    </div>
  );
}

function Menu(props: { onClose: () => void; children: React.ReactNode }): JSX.Element {
  const p = useStrings(phoneStrings);
  const box = React.useRef<HTMLDialogElement>(null);
  React.useEffect(() => { box.current?.showModal(); }, []);
  return (
    <dialog className="ph-menu" ref={box} aria-label={p.more} onClose={props.onClose} onClick={e => { if (e.target === box.current) props.onClose(); }}>
      <div>{props.children}<button type="button" className="ph-close" onClick={props.onClose}>{p.close}</button></div>
    </dialog>
  );
}

/** The other models: one already read is shown at a press, one not yet is asked for. */
function Models(props: { models: ModelReviews; onChosen: () => void }): JSX.Element {
  const t = useStrings(strings);
  const p = useStrings(phoneStrings);
  const { choices, current, choose, source } = props.models;
  const [open, setOpen] = React.useState(false);
  const [offers, setOffers] = React.useState<Offer[]>([]);
  const players = current.review.names.length === 3 ? 3 : 4;
  React.useEffect(() => {
    let live = true;
    if (open) void reviewOffers(players).then(rows => { if (live) setOffers(rows); }, () => undefined);
    return () => { live = false; };
  }, [open, players]);
  const asking = choices.some(choice => choice.state === 'pending') || source?.busy === true;
  const rows = [
    ...choices.map(choice => ({ choice, offer: offers.find(offer => offer.name === choice.name) })),
    ...(source === null ? [] : offers.filter(offer => !choices.some(choice => choice.name === offer.name)).map(offer => ({ choice: null, offer }))),
  ];
  return (
    <>
      <button type="button" aria-expanded={open} onClick={() => setOpen(on => !on)}>{p.otherModel}<span>{current.name}</span></button>
      {open && <div className="ph-models">
        {rows.map(({ choice, offer }) => {
          const mode = choice?.review?.mode ?? offer?.mode;
          const name = <span><b>{choice?.name ?? offer!.name}</b>{mode !== undefined && mode !== 'custom' && <small>{modeName(t, mode)}</small>}</span>;
          if (choice?.state === 'ready') {
            return <button type="button" key={choice.number} aria-pressed={choice.number === current.number} onClick={() => { choose!(choice.number); props.onChosen(); }}>{name}</button>;
          }
          if (choice?.state === 'pending') {
            return <button type="button" key={choice.number} disabled>{name}<span role="status">{choice.progress?.status === 'queued' ? t.modelQueued(choice.progress.ahead) : t.modelPending}</span></button>;
          }
          return (
            <button type="button" key={offer?.name ?? choice!.number} disabled={asking || source === null || offer === undefined}
              onClick={() => { if (source && offer) void addComparison(source.id, source.main, source, offer, choice?.number ?? null); }}>
              {name}<span className="ask">{choice ? `${t.modelFailed} · ${p.analyse}` : p.analyse}</span>
            </button>
          );
        })}
      </div>}
    </>
  );
}

function SplitBar(props: { label: string; value: number; below: number; span: number }): JSX.Element {
  const { value, below, span } = props;
  const left = (below + Math.min(0, value)) / span * 100;
  return (
    <div className="ph-split">
      <span>{props.label}</span>
      <span className="track"><i className="zero" style={{ left: `${below / span * 100}%` }} /><i className={value < 0 ? 'neg' : 'pos'} style={{ left: `${left}%`, width: `${Math.abs(value) / span * 100}%` }} /></span>
      <b>{signedPt(value)}</b>
    </div>
  );
}

const WORST = 3;

function Summary(props: { review: Review; read: ReadReview; badStops: readonly number[]; onGo: (step: number) => void }): JSX.Element {
  const t = useStrings(strings);
  const p = useStrings(phoneStrings);
  const { review, read } = props;
  const { byStep, view } = read;
  const total = review.summary;
  const losses = lossesOf(review), stars = losses === null ? null : starsFor(losses.mean);
  const split = luckOf(review), place = finalPlaceOf(review), big = bigBlundersOf(review);
  const score = review.events.find(e => e.type === 'end_game')?.scores?.[review.seat];
  const line = split === null ? 0 : luckLineOf(review);
  const skill = stars === null ? null : skillVerdict(stars);
  const luck = split === null ? null : luckVerdict(split, line);
  const below = split === null ? 0 : Math.max(0, -split.skill, -split.luck), above = split === null ? 0 : Math.max(0, split.skill, split.luck);
  const worst = props.badStops.map(step => ({ step, d: byStep.get(step)! })).sort((a, b) => (lossOf(b.d) ?? 0) - (lossOf(a.d) ?? 0)).slice(0, WORST);
  const say = (option: Parameters<typeof moveName>[1]) => (option.event.type === 'dahai' ? p.cut(moveName(t, option)) : moveName(t, option));
  return (
    <div className="ph-scroll">
      <section className="ph-panel ph-result">
        <div className="who">
          {place !== null && <b className={`place place-${place}`}>{t.place(place)}</b>}
          <span><b>{review.names[review.seat]}</b>
            <span className="sub">{[score === undefined ? null : p.points(score.toLocaleString('en-US')), review.east ? t.eastOnly : t.hanchan, review.mode === 'custom' ? null : modeName(t, review.mode)].filter(Boolean).join(' · ')}</span></span>
        </div>
        {stars !== null && <div className="rating"><Stars stars={stars} label={t.ratingStars(stars)} /><b aria-hidden="true">{stars.toFixed(1)}</b></div>}
        {(skill !== null || luck !== null) && <div className="verdicts" title={t.verdictHelp(PLAYED_WELL, PLAYED_BADLY, line.toFixed(1))}>
          {skill !== null && <span className={skill}><Fit>{t.skillVerdicts[skill]}</Fit></span>}
          {luck !== null && <span className={luck}><Fit>{t.luckVerdicts[luck]}</Fit></span>}
        </div>}
      </section>
      <section className="ph-panel ph-rates">
        <div><b>{t.rate(total.agreement, total.decisions)}</b><Fit>{t.colAgreement}</Fit></div>
        <div><b className={total.bad ? 'neg' : ''}>{t.rate(total.bad, total.decisions)}</b><Fit>{t.colBadRate}</Fit></div>
        {big !== null && <div><b className={big ? 'neg' : ''}>{t.rate(big, total.decisions)}</b><Fit>{t.colBigBlunderRate}</Fit></div>}
      </section>
      {split !== null && <section className="ph-panel">
        <div className="ph-title"><b>{t.gameResult}</b><b>{signedPt(split.result)}pt</b></div>
        <SplitBar label={t.colSkill} value={split.skill} below={below} span={below + above || 1} />
        <SplitBar label={t.colLuck} value={split.luck} below={below} span={below + above || 1} />
      </section>}
      {worst.length > 0 && <section className="ph-panel ph-worst">
        <div className="ph-title"><b>{p.worst}</b></div>
        {worst.map(({ step, d }) => {
          const made = d.options[d.played!], loss = lossOf(d);
          return (
            <button type="button" key={step} onClick={() => props.onGo(step)}>
              <span className="face"><MoveTiles option={made} size="tb" /></span>
              <span className="words"><b>{say(made)}</b><Fit>{round(t, view.hands[view.steps[step].hand])} {t.timelineTurn(turnAt(read, step))} · {p.miai(say(d.options[0]))}</Fit></span>
              {loss !== null && <b className="neg">{givenUp(loss)}</b>}
            </button>
          );
        })}
      </section>}
      <Original />
    </div>
  );
}

/** What each hand's judged moves gave up, for its stars; null where it has none. */
function handMeans(read: ReadReview): (number | null)[] {
  const rows = read.view.hands.map(() => ({ judged: 0, loss: 0 as number | null }));
  for (const [step, d] of read.byStep) {
    if (d.matched === null) continue;
    const row = rows[read.view.steps[step].hand];
    const pick = d.options[0].reward, made = d.played === null ? null : d.options[d.played].reward;
    row.judged += 1;
    row.loss = row.loss === null || pick === null || made === null ? null : row.loss + (pick - made) / REWARD_UNIT;
  }
  return rows.map(row => (row.judged === 0 || row.loss === null ? null : row.loss / row.judged));
}

/** A hand's result as the seat had it: its own win by its kind, its deal-in by the winner. */
function resultOf(t: RiichiStrings, dealtInTo: (name: string) => string, hand: HandSummary, names: string[], seat: number): string {
  const result = hand.result;
  if (result === null) return '';
  if (result.kind === 'draw') return t.drawReason(result.reason);
  const own = result.wins.find(win => win.actor === seat);
  if (own) return own.target === seat ? t.tsumo : `${t.ron} · ${t.dealtIn(names[own.target])}`;
  const paid = result.wins.filter(win => win.target === seat);
  if (paid.length > 0) return dealtInTo(paid.map(win => names[win.actor]).join('·'));
  const { actor, target } = result.wins[0];
  return actor === target ? t.wonByTsumo(names[actor]) : t.wonByRon(result.wins.map(win => names[win.actor]).join('·'), names[target]);
}

function Hands(props: { review: Review; read: ReadReview; onGo: (hand: number) => void }): JSX.Element {
  const t = useStrings(strings);
  const p = useStrings(phoneStrings);
  const { review, read } = props;
  const { hands, steps } = read.view;
  const seat = review.seat;
  const means = handMeans(read), losses = lossesOf(review);
  const all = luckOf(review), split = all !== null && all.hands.length === hands.length ? all : null;
  const places = placeNames(steps[0], review.names.length, seat, t);
  const change = gameChange(review.events, hands, seat);
  const stars = (mean: number | null) => (mean === null ? null : <Stars stars={starsFor(mean)} label={t.ratingStars(starsFor(mean))} />);
  const parts = (skill: number, luck: number) => <span className="sub">{t.colSkill} {signedPt(skill)} · {t.colLuck} {signedPt(luck)}</span>;
  return (
    <div className="ph-scroll ph-hands">
      <section className="ph-panel total">
        <b>{t.colTotal}</b>{stars(losses?.mean ?? null)}
        <span className="figures"><b className={tone(change)}>{signedPoints(change)}</b>{split && parts(split.skill, split.luck)}</span>
      </section>
      <section className="ph-panel list">
        {hands.map((hand, i) => {
          const made = hand.deltas?.[seat] ?? null;
          return (
            <button type="button" key={i} onClick={() => props.onGo(i)}>
              <span className="name"><b>{t.roundShort(WIND_INDEX[hand.bakaze] ?? 0, hand.kyoku)}</b>{hand.honba > 0 && <small>{t.honba(hand.honba).replace(/^ · /, '')}</small>}</span>
              <span className="result"><Fit>{resultOf(t, p.dealtInTo, hand, places, seat)}</Fit>{stars(means[i])}</span>
              <span className="figures"><b className={tone(made)}>{signedPoints(made)}</b>{split && parts(split.hands[i].skill, split.hands[i].luck)}</span>
              <Chevron kind="next" />
            </button>
          );
        })}
      </section>
      <Original />
    </div>
  );
}
