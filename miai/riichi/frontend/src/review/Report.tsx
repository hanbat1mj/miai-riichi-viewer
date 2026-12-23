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
import { Fit } from '../Fit';
import { strings } from '../i18n';
import type { HandSummary } from '../board/replay';
import { faultOf, finalPlaceOf, lossesOf, lossText, luckLineOf, luckOf, luckVerdict, meanLossText, signedPt } from './review';
import type { Review } from './review';

/** Stars fall by one for each this much mean loss per judged decision, in pt; half stars, 0.5 to 5. Calibrated on
 *  four mid-rank Riichi City players in one hanchan (0.08 to 0.16 pt). */
const LOSS_PER_STAR = 0.06;

/** The big blunders among the judged decisions; null where the review says nothing of what a move gives up. */
export function bigBlundersOf(review: Review): number | null {
  if (review.decisions.some(d => d.bad && d.options[0].reward === null)) return null;
  return review.decisions.filter(d => faultOf(d) === 'big').length;
}

/** The game's rating from its mean loss per judged decision: 0.5 to 5 stars in halves. */
export function starsFor(meanLoss: number): number {
  const stars = Math.round((5 - Math.abs(meanLoss) / LOSS_PER_STAR) * 2) / 2;
  return Math.min(5, Math.max(0.5, stars));
}

/** The stars mid-rank players get lie between these: from the higher on a game was played well, down to the lower badly.
 *  `skill` of the split says nothing of that alone, as it is measured against Miai and never above 0. */
export const PLAYED_WELL = 4, PLAYED_BADLY = 2;
export const skillVerdict = (stars: number) => (stars >= PLAYED_WELL ? 'good' : stars <= PLAYED_BADLY ? 'bad' : 'even');

/** A five-point star in a 24 unit square, its points rounded. */
const STAR = 'M12 2.6l2.82 5.72c.15.3.43.5.76.55l6.31.92c.82.12 1.15 1.13.55 1.71l-4.56 4.45c-.24.23-.35.57-.29.9l1.08 6.28c.14.82-.72 1.44-1.45 1.06l-5.65-2.97a1 1 0 0 0-.93 0l-5.65 2.97c-.73.38-1.59-.24-1.45-1.06l1.08-6.28c.06-.33-.05-.67-.29-.9L2.24 11.5c-.6-.58-.27-1.59.55-1.71l6.31-.92c.33-.05.61-.25.76-.55z';

/** Five stars, each empty, half or full: a full star drawn over the empty one, cut to its left half for a half. */
export function Stars(props: { stars: number; label: string }): JSX.Element {
  return (
    <span className="stars" role="img" aria-label={props.label}>
      {[0, 1, 2, 3, 4].map(i => {
        const fill = props.stars - i, width = fill >= 1 ? 24 : fill >= 0.5 ? 12 : 0;
        return (
          <svg key={i} viewBox="0 0 24 24" aria-hidden="true">
            <path className="star-empty" d={STAR} />
            {width > 0 && <svg width={width} height="24" viewBox={`0 0 ${width} 24`}><path className="star-full" d={STAR} /></svg>}
          </svg>
        );
      })}
    </span>
  );
}

/* The review's last step, after NAGA's game report: the seat's agreement and bad-move rates, its own
 * record over the game, and what its moves gave up against Miai's on the game end's scale. The places are the game's own last step, before it. */

interface SeatRecord {
  wins: number;
  winPoints: number | null;
  dealIns: number;
  dealInPoints: number | null;
  riichi: number;
  calls: number;
}

/** The seat's own record over the game, from its events; a double ron counts its hand once. */
function recordOf(review: Review): SeatRecord {
  const seat = review.seat;
  const record: SeatRecord = { wins: 0, winPoints: 0, dealIns: 0, dealInPoints: 0, riichi: 0, calls: 0 };
  let dealtIn = false;
  let called = false;
  for (const e of review.events) {
    if (e.type === 'start_kyoku') {
      dealtIn = called = false;
    } else if (e.type === 'hora' && e.actor === seat) {
      record.wins += 1;
      record.winPoints = e.deltas && record.winPoints !== null ? record.winPoints + e.deltas[seat] : null;
    } else if (e.type === 'hora' && e.target === seat) {
      record.dealInPoints = e.deltas && record.dealInPoints !== null ? record.dealInPoints - e.deltas[seat] : null;
      if (!dealtIn) record.dealIns += 1;
      dealtIn = true;
    } else if (e.type === 'reach' && e.actor === seat) {
      record.riichi += 1;
    } else if (['chi', 'pon', 'daiminkan'].includes(e.type) && e.actor === seat && !called) {
      record.calls += 1;
      called = true;
    }
  }
  return record;
}

/** The score adjustment and rank bonuses must use the unit recorded by this review. */
function LossBasis(props: { placePoints: readonly number[]; pointsPerPt: number }): JSX.Element {
  const placeText = (points: number) => {
    const value = Math.round(Math.abs(points) * 100 / props.pointsPerPt) / 100;
    return `${points > 0 ? '+' : points < 0 ? '−' : ''}${value}pt`;
  };
  const t = useStrings(strings);
  const id = React.useId();
  return (
    <span className="nav-help stat-help" tabIndex={0} role="img" aria-label={t.lossBasis} aria-describedby={id}>
      ?
      <span className="nav-help-tip" role="tooltip" id={id}>
        <span className="tip-intro">{t.lossDefinition}</span>
        <span className="tip-head">{t.lossBasis}</span>
        {props.placePoints.map((points, place) => (
          <span className="nav-help-row" key={place}><b>{t.place(place + 1)}</b><span>{placeText(points)}</span></span>))}
        <span className="tip-head">{t.lossScore}</span>
        <span className="nav-help-row"><b>{t.lossScoreStep(props.pointsPerPt.toLocaleString('en-US'))}</b><span>1pt</span></span>
      </span>
    </span>
  );
}

export function ReviewReport(props: { review: Review; hands: HandSummary[]; onHands: () => void }): JSX.Element {
  const t = useStrings(strings);
  const { review, hands } = props;
  const total = review.summary;
  const record = recordOf(review);
  const losses = lossesOf(review);
  const big = bigBlundersOf(review);
  const stars = losses === null ? null : starsFor(losses.mean);
  const split = luckOf(review);
  const place = finalPlaceOf(review);
  const rows: [string, string, JSX.Element?][] = [
    [t.statHands, String(hands.length)],
    [t.statWins, String(record.wins)],
    [t.statWinPoints, String(record.winPoints ?? '–')],
    [t.statDealIns, String(record.dealIns)],
    [t.statDealInPoints, String(record.dealInPoints ?? '–')],
    [t.statRiichi, String(record.riichi)],
    [t.statCalls, String(record.calls)],
    [t.statDecisions, String(total.decisions)],
  ];
  if (losses !== null) rows.unshift(
    [t.statLoss, `${meanLossText(losses.mean)}pt`, review.points_per_pt !== null ? <LossBasis placePoints={review.place_points} pointsPerPt={review.points_per_pt} /> : undefined],
    [t.statBadLoss, `${lossText(losses.bad)}pt`],
  );
  return (
    // The game end's own place, the frame the places stood in a step before.
    <div className={`settle report${split !== null ? ' with-luck' : ''}`} role="group" aria-label={t.reviewSummary}>
      <div className="settle-head"><span className="settle-word">{t.reviewSummary}</span>
        {place !== null && <span className={`report-place place-${place}`}>{t.place(place)}</span>}<b>{review.names[review.seat]}</b></div>
      <div className="report-rates">
        <div><Fit className="lab">{t.colAgreement}</Fit><span className="big">{t.rate(total.agreement, total.decisions)}</span></div>
        <div><Fit className="lab">{t.colBadRate}</Fit><span className={`big ${total.bad ? 'neg' : ''}`}>{t.rate(total.bad, total.decisions)}</span></div>
        {big !== null && <div><Fit className="lab">{t.colBigBlunderRate}</Fit><span className={`big ${big ? 'neg' : ''}`}>{t.rate(big, total.decisions)}</span></div>}
        {stars !== null && <div className="rate-rating"><Fit className="lab">{t.colRating}</Fit><span className="rating"><Stars stars={stars} label={t.ratingStars(stars)} /><span className="big" aria-hidden="true">{stars.toFixed(1)}</span></span></div>}
      </div>
      {split !== null && (
        <div className="report-luck" title={t.luckHelp}>
          <Fit className="luck-sum">
            <span>{t.gameResult} <b className={split.result < 0 ? 'neg' : ''}>{signedPt(split.result)}pt</b></span>
            <span>= {t.colSkill} <b className={split.skill < 0 ? 'neg' : ''}>{signedPt(split.skill)}</b></span>
            <span>+ {t.colLuck} <b className={split.luck < 0 ? 'neg' : ''}>{signedPt(split.luck)}</b></span>
          </Fit>
          <span className="luck-verdicts" title={t.verdictHelp(PLAYED_WELL, PLAYED_BADLY, luckLineOf(review).toFixed(1))}>
            {stars !== null && <span className={skillVerdict(stars)}>{t.skillVerdicts[skillVerdict(stars)]}</span>}
            <span className={luckVerdict(split, luckLineOf(review))}>{t.luckVerdicts[luckVerdict(split, luckLineOf(review))]}</span>
          </span>
        </div>
      )}
      <div className="report-stats">
        {rows.map(([label, value, help]) => (
          <div className="stat" key={label}><span className="stat-name"><Fit>{label}</Fit>{help}</span><span className="num">{value}</span></div>
        ))}
      </div>
      <button type="button" className="report-hands" onClick={props.onHands}>{t.reviewByHand}</button>
    </div>
  );
}
