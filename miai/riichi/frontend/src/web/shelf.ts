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
/** The web edition's reviews live here, in the visitor's own browser: the server deletes what it made minutes after
 * handing it over (miai/riichi/web/forget.py). A review opens from here without the server. What only the server can
 * do with one, play it on or judge it by another model, first gives back the sealed copy it handed out. */

import { API_ORIGIN, ServerError } from '@miai/ui';
import { finalPlaceOf, lossesOf } from '../review/review';
import type { Review, ReviewMode } from '../review/review';
import { WEB } from './edition';

/** What the list shows of a review, kept apart from its bulk. A `part` is a simulation or an edited position, made
 * from another review and listed under none: it goes when that one goes, or after PART_DAYS. */
export interface HeldReview {
  id: string;
  savedAt: number;
  part: boolean;
  from: string | null;
  player: string;
  names: string[];
  mode: ReviewMode;
  place: number | null;
  loss: number | null;
}

interface Bulk { id: string; review: ArrayBuffer | string; copy: ArrayBuffer | null }

const PART_DAYS = 30;
const COMPARISONS = 'miai.comparisons.';
const listeners = new Set<() => void>();
let opened: Promise<IDBDatabase> | null = null;

function done<T>(request: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

function shelf(): Promise<IDBDatabase> {
  opened ??= new Promise((resolve, reject) => {
    const request = indexedDB.open('miai-reviews', 1);
    request.onupgradeneeded = () => {
      request.result.createObjectStore('list', { keyPath: 'id' });
      request.result.createObjectStore('bulk', { keyPath: 'id' });
    };
    request.onsuccess = () => {
      // Another tab that deletes or upgrades the shelf waits for nobody here.
      request.result.onversionchange = () => { request.result.close(); opened = null; };
      resolve(request.result);
    };
    request.onerror = () => { opened = null; reject(request.error); };
  });
  return opened;
}

async function write(change: (list: IDBObjectStore, bulk: IDBObjectStore) => void): Promise<void> {
  const db = await shelf();
  await new Promise<void>((resolve, reject) => {
    const work = db.transaction(['list', 'bulk'], 'readwrite');
    work.oncomplete = () => resolve();
    work.onerror = work.onabort = () => reject(work.error);
    change(work.objectStore('list'), work.objectStore('bulk'));
  });
  for (const listener of listeners) listener();
}

async function bulkOf(id: string): Promise<Bulk | undefined> {
  return done((await shelf()).transaction('bulk').objectStore('bulk').get(id) as IDBRequest<Bulk | undefined>);
}

async function through(data: BodyInit, stream: GenericTransformStream): Promise<Response> {
  return new Response(new Response(data).body!.pipeThrough(stream as ReadableWritablePair<Uint8Array, Uint8Array>));
}

const packed = async (text: string): Promise<ArrayBuffer | string> => (
  typeof CompressionStream === 'undefined' ? text : (await through(text, new CompressionStream('gzip'))).arrayBuffer());
const unpacked = async (data: ArrayBuffer | string): Promise<string> => (
  typeof data === 'string' ? data : (await through(data, new DecompressionStream('gzip'))).text());

const copyAt = (id: string): string => `${API_ORIGIN}/api/reviews/${id}/copy`;

/** The review as it was saved, or null when this browser has none under that id. */
export async function heldReview(id: string): Promise<Review | null> {
  try {
    const bulk = await bulkOf(id);
    if (bulk === undefined) return null;
    if (bulk.copy === null) void holdCopy(id).catch(() => undefined);
    return JSON.parse(await unpacked(bulk.review)) as Review;
  } catch {
    // A browser that keeps nothing asks the server, which has the review for some minutes.
    return null;
  }
}

/** The server's own copy, asked for while it still has the review. */
async function holdCopy(id: string): Promise<void> {
  const answer = await fetch(copyAt(id));
  if (!answer.ok) return;
  const copy = await answer.arrayBuffer();
  const bulk = await bulkOf(id);
  if (bulk !== undefined) await write((_, store) => { store.put({ ...bulk, copy }); });
}

/** Save a finished review, then its copy. */
export async function holdReview(id: string, review: Review): Promise<void> {
  const text = await packed(JSON.stringify(review));
  const part = Boolean(review.branch || review.edited);
  const entry: HeldReview = {
    id, savedAt: Date.now(), part, from: review.branch?.review ?? review.edited?.review ?? null,
    player: review.names[review.seat], names: review.names, mode: review.mode as ReviewMode,
    place: part ? null : finalPlaceOf(review), loss: part ? null : lossesOf(review)?.mean ?? null,
  };
  const old = (await listed()).filter(held => held.part && held.savedAt < Date.now() - PART_DAYS * 86_400_000);
  await write((list, bulk) => {
    list.put(entry);
    bulk.put({ id, review: text, copy: null } satisfies Bulk);
    for (const { id: gone } of old) { list.delete(gone); bulk.delete(gone); }
  });
  // Asks the browser not to clear the shelf when its disk runs short. Firefox alone would open a prompt for it.
  if (!navigator.userAgent.includes('Firefox')) void navigator.storage?.persist?.().catch(() => undefined);
  await holdCopy(id);
}

/** Do what needs a review on the server, giving the review back first when the server has already forgotten it. */
export async function withReview<T>(id: string | null, ask: () => Promise<T>): Promise<T> {
  try {
    return await ask();
  } catch (error) {
    if (!WEB || id === null || !(error instanceof ServerError) || error.code !== 'review_not_found') throw error;
    const copy = (await bulkOf(id).catch(() => undefined))?.copy ?? null;
    if (copy === null) throw error;
    const answer = await fetch(copyAt(id), { method: 'POST', body: copy, headers: { 'Content-Type': 'application/octet-stream' } });
    if (!answer.ok) throw error;
    return ask();
  }
}

async function listed(): Promise<HeldReview[]> {
  return done((await shelf()).transaction('list').objectStore('list').getAll() as IDBRequest<HeldReview[]>);
}

/** The other models' reviews asked for beside a review (comparisons.ts). */
function beside(id: string): string[] {
  try {
    const set = JSON.parse(localStorage.getItem(COMPARISONS + id) ?? 'null') as { comparisons: { id?: string }[] } | null;
    return (set?.comparisons ?? []).flatMap(entry => entry.id ?? []);
  } catch {
    return [];
  }
}

/** The games reviewed in this browser, newest first; another model's review of one is reached through it. */
export async function heldGames(): Promise<HeldReview[]> {
  const games = (await listed()).filter(held => !held.part).sort((a, b) => b.savedAt - a.savedAt);
  const byId = new Set(games.map(held => held.id));
  const inside = new Set<string>();
  for (const { id } of [...games].sort((a, b) => a.savedAt - b.savedAt)) {
    if (!inside.has(id)) for (const other of beside(id)) if (other !== id && byId.has(other)) inside.add(other);
  }
  return games.filter(held => !inside.has(held.id));
}

/** Delete a review with what was made from it; the ids deleted. */
export async function dropReview(id: string): Promise<Iterable<string>> {
  const all = await listed();
  const gone = new Set([id, ...beside(id)]);
  for (let size = 0; size !== gone.size;) {
    size = gone.size;
    for (const held of all) if (held.from !== null && gone.has(held.from)) gone.add(held.id);
  }
  await write((list, bulk) => { for (const each of gone) { list.delete(each); bulk.delete(each); } });
  return gone;
}

export async function dropAll(): Promise<Iterable<string>> {
  const all = await listed();
  await write((list, bulk) => { list.clear(); bulk.clear(); });
  return all.map(held => held.id);
}

export function onShelf(listener: () => void): () => void {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}
