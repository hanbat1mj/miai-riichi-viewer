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
export const ATTACK_ROWS = 8;
const REVIEW_ATTACK_ROWS = 7; // a review's fifth button line takes one
export const DEFENCE_ROWS = 14;
const MIN_ROWS = 3;
const TABLE = 688;
const EDGES = 8 * 2;
const GAP = 20;
const LINE = 45;
const NAV = 5 * LINE + 8; // five button lines, padding and rule
const PANEL_FRAME = 2;
const CARD = TABLE - PANEL_FRAME - ((REVIEW_ATTACK_ROWS + 1) * LINE + 6) - NAV; // what remains in the desktop right column
const BELOW_TABLE = EDGES + TABLE + GAP;
const TIMELINE = 64; // portrait: the marks' names over the bar

export const REVIEW_PORTRAIT = { desktopExtra: 48, minHeight: BELOW_TABLE + TIMELINE + GAP + NAV + GAP + PANEL_FRAME + (MIN_ROWS + 1) * LINE };
export const EDITOR_PORTRAIT = { height: BELOW_TABLE + TABLE };
export const portraitReviewTracks = `${TABLE}px ${TIMELINE}px ${CARD}px minmax(0, 1fr) ${NAV}px`;

export function roomRows(layout: { height: number; portrait: boolean }) {
  if (!layout.portrait) return { attack: REVIEW_ATTACK_ROWS, defence: DEFENCE_ROWS };
  const available = layout.height - BELOW_TABLE - TIMELINE - GAP - GAP - PANEL_FRAME;
  // The first whole line is the panel head.
  return { attack: Math.floor((available - NAV) / LINE) - 1, defence: Math.floor((available - CARD) / LINE) - 1 };
}
