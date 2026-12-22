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
/** The models a review was made by: the main one and, on the desktop, each comparison asked for beside it. The room and
 *  the editor show one at a time on their panels (the current one) and the others' odds as bars beside its own on the table. */

import React from 'react';
import { getReview, unreachable } from '../api';
import { stillAsking, useComparisons } from '../comparisons';
import type { Queued, Running } from '../generated/contract';
import type { ComparisonSet, ComparisonSource } from '../comparisons';
import type { Review, ReviewDecision, ReviewOption } from './review';

const POLL_MS = 1500;
const RETRY_MS = 3000;

/** One model's review as the switch lists it. `number` is its place in the list, from 1: the table's bars stand in that order. */
interface Choice {
  number: number;
  name: string;
  external: boolean;
  /** Its review's id, null for one that was never started. */
  id: string | null;
}

/** A model whose review is there to show, and whether an external program made it (its review says so). */
export type ReadyModel = Choice & { state: 'ready'; review: Review };

/** A model as the switch lists it: ready, pending until its review is done, or failed when it could not be started or
 *  ended in an error. */
type Unfinished = { state: 'pending'; progress: Queued | Running | null } | { state: 'failed' };
export type ModelChoice = ReadyModel | (Choice & Unfinished & { review: null });

export interface ModelReviews {
  /** The main record owns the seat labels and original link, even when comparing models. Until it is ready, the model
   *  shown in its place does (the same game and seat). */
  seating: Pick<Review, 'names' | 'seat' | 'miai_seats' | 'branch' | 'edited'>;
  choices: ModelChoice[];
  current: ReadyModel;
  /** A full record or an editor position can be submitted to another model. */
  source: (ComparisonSource & { id: string; main: string; busy: boolean }) | null;
  choose: ((number: number) => void) | null;
}

/** The name captured when the bot produced the result. */
export function mainName(review: Review): string {
  return review.bot_name;
}

type Polled = Unfinished | { state: 'ready'; review: Review; external: boolean };

/** The main review as its page follows it: there to show, still waited for, or failed. */
export type MainReview = Polled;

/** A review alone: the site's, the debug page's, or one the desktop asked for no comparisons beside. */
export function singleModel(id: string | null, review: Review, external: boolean, name: string): ModelReviews {
  const only: ReadyModel = { number: 1, name, id, external, state: 'ready', review };
  return { seating: review, choices: [only], current: only, choose: null, source: null };
}

/** Follows each comparison remembered beside the main review `mainId` until it is done
 *  or failed, all in the settings' order. Each model's review is followed on its own: while the main one is still
 *  waited for or has failed, the first comparison that is ready is shown, and it stays shown when the main one comes,
 *  as a model chosen on the switch does. Null while no model has a review to show. */
export function useModelReviews(mainId: string | null, main: MainReview, source: ComparisonSource): ModelReviews | null {
  const set = useComparisons(mainId);
  const [polled, setPolled] = React.useState<ReadonlyMap<string, Polled>>(new Map());
  // The model shown, by its number; the main one until another is chosen or shown in its place.
  const [chosen, setChosen] = React.useState<number | null>(null);
  const ids = (set?.comparisons ?? []).flatMap(entry => (entry.state === 'started' ? [entry.id] : []));
  const idsKey = ids.join(' ');
  React.useEffect(() => {
    setChosen(null);
    setPolled(new Map());
  }, [mainId]);
  React.useEffect(() => {
    let stopped = false;
    const timers: number[] = [];
    const put = (id: string, value: Polled) => { if (!stopped) setPolled(old => new Map(old).set(id, value)); };
    async function poll(id: string): Promise<void> {
      try {
        const next = await getReview(id);
        if (next.status === 'done') put(id, { state: 'ready', review: next.review, external: next.reviewer === 'external' });
        else if (next.status === 'failed') put(id, { state: 'failed' });
        else if (!stopped) {
          put(id, { state: 'pending', progress: next });
          timers.push(window.setTimeout(() => void poll(id), POLL_MS));
        }
      } catch (e) {
        if (unreachable(e) && !stopped) timers.push(window.setTimeout(() => void poll(id), RETRY_MS));
        else put(id, { state: 'failed' });
      }
    }
    setPolled(old => new Map([...old].filter(([id]) => ids.includes(id))));
    for (const id of ids) if (!polled.has(id) || polled.get(id)?.state === 'pending') void poll(id);
    return () => { stopped = true; timers.forEach(timer => window.clearTimeout(timer)); };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- Follows the remembered ids; what was already read stays read.
  }, [idsKey]);
  const models = modelReviews(mainId, main, set === null ? null : { ...set, polled, asking: mainId !== null && stillAsking(mainId) },
    chosen, setChosen);
  // A comparison shown in the main one's place is held as if chosen: the main review coming later moves nothing.
  const standIn = models !== null && chosen === null && main.state !== 'ready' ? models.current.number : null;
  React.useEffect(() => { if (standIn !== null) setChosen(standIn); }, [standIn]);
  if (models === null || mainId === null || main.state !== 'ready') return models;
  const { review } = main;
  if (source.edit === null && (review.edited || !review.results.length || review.results.some(result => result === null))) return models;
  return { ...models, choose: setChosen, source: {
    ...source, id: mainId, main: set?.main ?? models.current.name, busy: stillAsking(mainId),
  } };
}

function modelReviews(mainId: string | null, main: MainReview, set: (ComparisonSet & { polled: ReadonlyMap<string, Polled>; asking: boolean }) | null,
                      chosen: number | null, choose: (number: number) => void): ModelReviews | null {
  if (set === null || mainId === null) {
    return main.state === 'ready' ? singleModel(mainId, main.review, main.external, mainName(main.review)) : null;
  }
  // In the settings' order, the main model in its place among the comparisons.
  const head: ModelChoice = main.state === 'ready' ? { number: set.mainAt + 1, name: set.main, id: mainId, ...main }
    : { number: set.mainAt + 1, name: set.main, id: mainId, external: false, ...main, review: null };
  const others = set.comparisons.map((entry, index): ModelChoice => {
    const read: Polled = entry.state === 'started' ? set.polled.get(entry.id) ?? { state: 'pending', progress: null }
      : entry.state === 'asking' && set.asking ? { state: 'pending', progress: null } : { state: 'failed' };
    const number = index < set.mainAt ? index + 1 : index + 2;
    const id = entry.state === 'started' ? entry.id : null;
    return read.state === 'ready' ? { number, name: entry.label, id, ...read } : { number, name: entry.label, id, external: entry.external, ...read, review: null };
  });
  const choices = [...others.slice(0, set.mainAt), head, ...others.slice(set.mainAt)];
  const ready = choices.filter((choice): choice is ReadyModel => choice.state === 'ready');
  const current = ready.find(choice => choice.number === chosen) ?? (head.state === 'ready' ? head : ready[0]);
  if (current === undefined) return null;
  return { seating: head.state === 'ready' ? head.review : current.review, choices, current, source: null, choose: choices.length > 1 ? choose : null };
}

/* A preview affects the analysis and markings only. The menu and branch actions keep the committed selection. */
export function useModelPreview(models: ModelReviews | null) {
  const [pointed, preview] = React.useState<number | null>(null);
  const choice = models?.choices.find(item => item.number === pointed);
  const shown = models && choice?.state === 'ready' ? { ...models, current: choice } : models;
  return { shown, preview };
}

export interface ModelOdds {
  current: boolean;
  options: ReviewOption[];
}

/** Only completed readings at this decision take space. One reading uses the normal full-width fill. */
export function oddsAt(models: ModelReviews | null, at: number | null): ModelOdds[] {
  if (models === null || at === null || models.choices.length < 2) return [];
  const readings: ModelOdds[] = [];
  for (const choice of models.choices) {
    if (choice.state !== 'ready') continue;
    const decision = decisionByAt(choice.review).get(at);
    if (decision) readings.push({ current: choice.number === models.current.number, options: decision.options });
  }
  return readings.length > 1 ? readings : [];
}

const byAt = new WeakMap<Review, Map<number, ReviewDecision>>();
export function decisionByAt(review: Review): Map<number, ReviewDecision> {
  let map = byAt.get(review);
  if (map === undefined) {
    map = new Map(review.decisions.map(decision => [decision.at, decision]));
    byAt.set(review, map);
  }
  return map;
}
