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
import { readPublicJson, type RequestHeaders } from '@miai/ui';
import { askReview } from './api';
import { decodeLink, encodeLink } from './editor/editLink';
import type { Position } from './editor/editor';
import type { Players, ReviewMode, TenhouLog } from './review/review';

export const RIICHI_SITE = 'https://riichi.miai.moe';

export function editorPath(players: Players): string {
  return players === 3 ? '/e?players=3' : '/e';
}

export async function positionLink(position: Position): Promise<string> {
  return RIICHI_SITE + '/e' + await encodeLink(position);
}

export async function importPosition(text: string): Promise<string> {
  const url = new URL(text);
  if (url.origin !== RIICHI_SITE || url.pathname !== '/e') throw new Error('Expected a Riichi editor link.');
  const position = await decodeLink(url.hash);
  if (!position) throw new Error('The link has no position.');
  return '/e' + await encodeLink(position);
}

/** Input is the canonical path from pastedReview. Only an explicit import contacts the site: it reads the public game a
 * review is of, and the seat and mode it was reviewed for. */
export async function readReviewLog(path: string, signal: AbortSignal): Promise<{ log: TenhouLog; seat: number; mode: ReviewMode }> {
  const { pathname } = new URL(path, RIICHI_SITE);
  const url = new URL('/api/review-logs/' + pathname.slice('/r/'.length), RIICHI_SITE);
  const { log, seat, mode } = await readPublicJson<{ log: TenhouLog; seat: number; mode: ReviewMode }>(url, signal);
  signal.throwIfAborted();
  return { log, seat, mode };
}

/** Ask our ordinary local analysis queue for a result under the installed model identity. */
export async function importReview(path: string, headers: RequestHeaders, signal: AbortSignal): Promise<string> {
  const { search } = new URL(path, RIICHI_SITE);
  const { log, seat, mode } = await readReviewLog(path, signal);
  const answer = await askReview(log, seat, mode, headers, signal);
  signal.throwIfAborted();
  return '/r/' + answer.id + search;
}
