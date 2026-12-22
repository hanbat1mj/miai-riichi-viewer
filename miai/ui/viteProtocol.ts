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
import crypto from 'node:crypto';
import fs from 'node:fs';
import type { Plugin } from 'vite';

export type Game = 'bridge' | 'doudizhu' | 'guandan' | 'riichi';

/** A game's protocol identity: the SHA-256 of its committed `miai/<game>/contract.json`, as its servers compute it
 * (`identity_for` in miai/server/protocol.py), so changing one game's contract reloads only that game's pages. */
export function protocolIdentity(game: Game): string {
  return crypto.createHash('sha256').update(fs.readFileSync(new URL(`../${game}/contract.json`, import.meta.url))).digest('hex');
}

/** The desktop server and the reload check both read index.html. */
export function miaiProtocol(game: Game): Plugin {
  return {
    name: 'miai-protocol',
    transformIndexHtml() {
      return [{ tag: 'meta', attrs: { name: 'miai-protocol', content: protocolIdentity(game) }, injectTo: 'head' }];
    },
  };
}
