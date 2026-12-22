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
/** What this browser remembers of its play between pages: the settings of the last table it opened
 * and the last table whose final standings it has shown. A browser that keeps nothing (private mode, storage
 * off) forgets them, and every page works without. */

import { modeAcross, modesFor } from '../review/review.js';
import type { Players, ReviewMode } from '../review/review.js';
/** A table's length: a single hand (East 1 of a hanchan, the game over at its end), East only, or a hanchan. */
export type GameLength = 'single' | 'east' | 'hanchan';

const LENGTHS: readonly GameLength[] = ['single', 'east', 'hanchan'];
const PLAYERS: readonly Players[] = [4, 3];

export interface PlaySettings {
  players: Players;
  length: GameLength;
  style: ReviewMode;
  /** As typed: empty for a player who left the name to its default. */
  name: string;
}

export const DEFAULT_SETTINGS: PlaySettings = { players: 4, length: 'east', style: 'avoid_fourth', name: '' };

// Apart from the seats' tokens, which `liveSessions` keeps under riichi:<code>.
const SETTINGS = 'riichi-play:settings';
const FINAL = 'riichi-play:final';

type Storage = Pick<globalThis.Storage, 'getItem' | 'setItem' | 'removeItem'>;

export interface PlayMemory {
  settings(): PlaySettings;
  keepSettings(settings: PlaySettings): void;
  finalShown(code: string): boolean;
  /** The table's game has been seen to its end: a reload opens on its final standings. */
  keepFinalShown(code: string): void;
  /** The table is gone from the server: nothing of it is kept. */
  forget(code: string): void;
}

export function createPlayMemory(storage: () => Storage): PlayMemory {
  const read = (key: string): string | null => {
    try {
      return storage().getItem(key);
    } catch {
      return null;
    }
  };
  const write = (key: string, value: string | null): void => {
    try {
      if (value === null) storage().removeItem(key);
      else storage().setItem(key, value);
    } catch {
      // Nothing is kept: the next page starts from the defaults.
    }
  };
  return {
    settings(): PlaySettings {
      try {
        const kept = JSON.parse(read(SETTINGS) ?? 'null') as (Partial<PlaySettings> & { east?: unknown }) | null;
        if (kept === null || typeof kept !== 'object') return DEFAULT_SETTINGS;
        // Settings kept before a single hand could be chosen name the length by East only or not.
        const earlier = typeof kept.east === 'boolean' ? (kept.east ? 'east' : 'hanchan') : undefined;
        const players = PLAYERS.find(count => count === kept.players) ?? DEFAULT_SETTINGS.players;
        return {
          players,
          length: LENGTHS.find(length => length === kept.length) ?? earlier ?? DEFAULT_SETTINGS.length,
          style: modesFor(players).find(mode => mode === kept.style) ?? modeAcross(DEFAULT_SETTINGS.style, DEFAULT_SETTINGS.players, players),
          name: typeof kept.name === 'string' ? kept.name : DEFAULT_SETTINGS.name,
        };
      } catch {
        return DEFAULT_SETTINGS;
      }
    },
    keepSettings: settings => write(SETTINGS, JSON.stringify(settings)),
    finalShown: code => read(FINAL) === code,
    keepFinalShown: code => write(FINAL, code),
    forget(code: string): void {
      if (read(FINAL) === code) write(FINAL, null);
    },
  };
}

export const playMemory = createPlayMemory(() => localStorage);
