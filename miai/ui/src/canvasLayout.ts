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
export const DESKTOP_WINDOW = { width: 1280, height: 720 };
const PORTRAIT_WIDTH = 656;

export type PortraitForm = 'none' | { minHeight: number; step: number; /** What a landscape canvas adds below the standard one, 16px of it from the margins. */ desktopExtra?: number } | { height: number };
export interface CanvasLayout {
  portrait: boolean;
  height: number;
  width: number;
  scale: number;
}

/** One uniform scale, the whole canvas inside the window. A portrait canvas is as wide as the window while the window
 * holds its height at that scale; a shorter window holds that height instead, the canvas narrower than the window.
 * `height` is a canvas of one height. `minHeight` grows from it a `step` at a time: between two counts of steps it
 * takes the one that leaves less of the window unused, a band under the lower or a band beside the higher. */
export function canvasLayout(form: PortraitForm, { width, height: windowHeight }: typeof DESKTOP_WINDOW, caption: number): CanvasLayout {
  const height = windowHeight - 2 * caption;
  if (form !== 'none' && height > width) {
    const fits = (canvas: number) => ({ portrait: true, width: PORTRAIT_WIDTH, height: canvas,
      scale: Math.min(width / PORTRAIT_WIDTH, height / canvas) });
    if ('height' in form) return fits(form.height);
    const room = height * PORTRAIT_WIDTH / width;
    if (room <= form.minHeight) return fits(form.minHeight);
    const lower = form.minHeight + Math.floor((room - form.minHeight) / form.step) * form.step;
    const upper = lower + form.step;
    return fits(1 - room / upper < 1 - lower / room ? upper : lower);
  }
  // The centered canvas has 16px of padding on each edge. In a captioned
  // window, fit the content and 8px of each vertical margin inside the viewport.
  const extra = form !== 'none' && 'desktopExtra' in form ? form.desktopExtra ?? 0 : 0;
  const visibleHeight = DESKTOP_WINDOW.height + extra - (caption > 0 || extra > 0 ? 2 * 8 : 0);
  return { portrait: false, width: DESKTOP_WINDOW.width, height: DESKTOP_WINDOW.height + extra, scale: Math.min(width / DESKTOP_WINDOW.width, height / visibleHeight) };
}
