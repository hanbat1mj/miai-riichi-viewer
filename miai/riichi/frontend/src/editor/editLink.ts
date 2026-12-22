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
import { FIELD_CONSTRAINTS } from '../generated/contract.js';
import { modesFor } from '../review/review.js';
/** The editor's position in its own address, so copying the address bar shares it.
 *
 * `#d=` and the position as JSON, deflated (the browser's CompressionStream) and in base64url. The part after `#` never
 * reaches the server: the page reads it back by itself. What comes back is checked to be a position before use. */

import { playersOf, readHistory } from './record.js';
import type { Position } from './editor.js';

const PREFIX = '#d=';

async function pipe(bytes: Uint8Array<ArrayBuffer>, stream: CompressionStream | DecompressionStream): Promise<Uint8Array<ArrayBuffer>> {
  const out = new Blob([bytes]).stream().pipeThrough(stream);
  return new Uint8Array(await new Response(out).arrayBuffer());
}

function toBase64Url(bytes: Uint8Array): string {
  let text = '';
  for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(text).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function fromBase64Url(text: string): Uint8Array<ArrayBuffer> {
  const binary = atob(text.replace(/-/g, '+').replace(/_/g, '/'));
  return Uint8Array.from(binary, c => c.charCodeAt(0));
}

// A shared position has seat labels only. Keep the source review on the open table, outside the link.
// Apply the same boundary when opening a link, before any automatic position check sends the events.
function sharedPosition({ seat, east, mode, events }: Position) {
  const names = ['A', 'B', 'C', 'D'].slice(0, playersOf(events));
  return { seat, east, mode, source: null, events: [{ ...events[0], names }, ...events.slice(1)] };
}

/** The address's `#` part for a position. */
export async function encodeLink(position: Position): Promise<string> {
  const json = new TextEncoder().encode(JSON.stringify(sharedPosition(position)));
  return PREFIX + toBase64Url(await pipe(json, new CompressionStream('deflate-raw')));
}

const isTiles = (value: unknown): value is string[] => Array.isArray(value) && value.every(t => typeof t === 'string');

/** The position an address's `#` part holds; null when it holds none; an error when it holds one that does not read. */
export async function decodeLink(hash: string): Promise<Position | null> {
  if (!hash.startsWith(PREFIX)) return null;
  const json = new TextDecoder().decode(await pipe(fromBase64Url(hash.slice(PREFIX.length)), new DecompressionStream('deflate-raw')));
  const p = JSON.parse(json) as Partial<Position>;
  const players = p.events?.[0]?.names?.length;
  // A shared draft can contain just start_game and start_kyoku before its first draw.
  const { maxItems } = FIELD_CONSTRAINTS.EditCheck.events;
  const ok = (players === 3 || players === 4)
    && typeof p.seat === 'number' && p.seat >= 0 && p.seat < players && typeof p.east === 'boolean'
    && (p.mode === 'custom' || (modesFor(players) as readonly string[]).includes(p.mode ?? ''))
    && (p.source === null || typeof p.source === 'string')
    && Array.isArray(p.events) && p.events.length >= 2 && p.events.length <= maxItems
    && p.events.every(event => typeof event === 'object' && event !== null && typeof event.type === 'string')
    && p.events[0].type === 'start_game' && isTiles(p.events[0].names)
    && p.events[1].type === 'start_kyoku' && Array.isArray(p.events[1].tehais) && p.events[1].scores?.length === players
    && p.events[p.events.length - 1]?.tehai_seat === p.seat && isTiles(p.events[p.events.length - 1]?.tehai);
  if (!ok) throw new Error('The address holds no editor position.');
  // What the play implies is kept as every edit keeps it.
  const shared = sharedPosition(p as Position);
  return readHistory(shared.events, shared);
}
