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
import { canvasLayout, DESKTOP_WINDOW } from './canvasLayout';
import type { CanvasLayout, PortraitForm } from './canvasLayout';

export type CanvasContent = React.ReactNode | ((layout: CanvasLayout) => React.ReactNode);

/** The footprint reserves the scaled dimensions because a transform alone takes no room in the layout. */
export function ScaledCanvas(props: { layout: CanvasLayout; className: string; children: CanvasContent }): JSX.Element {
  const { layout, children } = props;
  return (
    <div className="canvas-footprint" style={{ width: layout.width * layout.scale, height: layout.height * layout.scale }}>
      <div className={props.className + (layout.portrait ? ' portrait' : '')}
        style={{ width: layout.width, height: layout.height }}>
        {typeof children === 'function' ? children(layout) : children}
      </div>
    </div>
  );
}

/** Space reserved at each vertical edge of the desktop window, even with its toolbar hidden. */
export const CanvasCaption = React.createContext(0);

/** Tables fit a 1280×720 canvas. In taller windows Riichi review, branch and editor pages use
 * a 656px canvas at window width, or narrower where the window is too short for its height. */
export function CanvasFrame(props: { portrait: PortraitForm; children: CanvasContent }): JSX.Element {
  const caption = React.useContext(CanvasCaption);
  const [size, setSize] = React.useState(DESKTOP_WINDOW);
  React.useLayoutEffect(() => {
    const update = () => setSize({ width: window.innerWidth, height: window.innerHeight });
    update();
    window.addEventListener('resize', update);
    return () => window.removeEventListener('resize', update);
  }, []);
  const layout = canvasLayout(props.portrait, size, caption);
  React.useLayoutEffect(() => {
    document.documentElement.style.setProperty('--canvas-scale', String(layout.scale));
  }, [layout.scale]);
  return (
    <div className={layout.portrait ? 'canvas-wrap portrait' : 'canvas-wrap'} style={{ insetBlock: caption }}>
      <ScaledCanvas layout={layout} className="canvas">{props.children}</ScaledCanvas>
    </div>
  );
}
