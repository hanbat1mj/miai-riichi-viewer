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
/** A review's decision on the table, as every page shows one: the review page at each of its steps and the editor its
 *  analysis (an edited position's review) alike. The table is the review's own replay at the step; around it stand the
 *  two analysis panels, Miai's card and the switch for the marks; on it, the pointer on a move, a panel zoomed, and a
 *  riichi looked into (its discards). A page lays these out in its own frame and adds only what is its own (the review
 *  page's way through the game, the editor's palette and round). */

import React from 'react';
import { AnalysisPanel, AnalysisZoom, useAnalysisVisibility, useOddsVisibility } from './AnalysisPanel';
import type { AnalysisArea, AnalysisSide, ZoomGroup } from './AnalysisPanel';
import { attackRows, defenceColumns, defenceRows } from './analysis';
import { openingSeat } from '../board/replay';
import { Board } from '../board/Board';
import type { BoardProps } from '../board/Board';
import { DecisionCard } from './DecisionCard';
import type { ReviewHover } from '../board/handInteraction';
import type { DecisionAt } from './reviewStep';

/** What a page holds while it shows a decision: the pointer on a move, the panel zoomed, the riichi looked into by its
 *  button, and the panels and the hand's marks on or off (both remembered for the person). Leaving the decision (another
 *  step, an edit) leaves the pointer, the zoom and the riichi. */
export function useDecisionView(initial: { analysis?: boolean; odds?: boolean; declaring?: boolean; hover: ReviewHover | null }) {
  const [hover, setHover] = React.useState(initial.hover);
  const [pointed, setPointed] = React.useState<{ side: AnalysisSide; index: number | null } | null>(null);
  const [zooms, setZooms] = React.useState<Record<AnalysisSide, ZoomGroup | null>>({ defence: null, attack: null });
  // One setter a side, each the same function for the page's life: a panel names its zoom when the zoom changes, not
  // at every draw.
  const setZoom = React.useMemo(() => {
    const set = (side: AnalysisSide) => (group: ZoomGroup | null) => setZooms(held => (held[side] === group ? held : { ...held, [side]: group }));
    return { defence: set('defence'), attack: set('attack') };
  }, []);
  const [declaring, setDeclaring] = React.useState(initial.declaring ?? false);
  const [shown, changeShown] = useAnalysisVisibility(initial.analysis);
  const [peeking, setPeeking] = React.useState<AnalysisArea | 'hands' | null>(null);
  // During a peek the hovered move stays in that region, even when other panels are enabled.
  const hoverFor = (area: AnalysisArea | 'hands') => peeking === null || peeking === area ? hover : null;
  React.useEffect(() => {
    if (peeking === null) return;
    const release = () => {
      setPeeking(null);
      if (peeking !== 'hands') { setHover(null); setPointed(null); }
    };
    const up = (e: MouseEvent) => { if (e.button === 2) release(); };
    window.addEventListener('mouseup', up);
    window.addEventListener('pointercancel', release);
    window.addEventListener('blur', release);
    return () => {
      window.removeEventListener('mouseup', up);
      window.removeEventListener('pointercancel', release);
      window.removeEventListener('blur', release);
    };
  }, [peeking]);
  const [odds, changeOdds] = useOddsVisibility(initial.odds);
  const leave = () => { setHover(null); setPointed(null); setDeclaring(false); };
  return { hover, hoverFor, setHover, pointed, setPointed, zooms, setZoom, declaring, setDeclaring,
    shown, changeShown, peeking, setPeeking, odds, changeOdds, leave };
}
export type DecisionView = ReturnType<typeof useDecisionView>;

/** The left panel: how likely each tile deals in, and to whom. */
export function DefencePanel(props: { at: DecisionAt; ui: DecisionView; count: number }): JSX.Element {
  const { at, ui } = props;
  const columns = React.useMemo(() => defenceColumns(openingSeat(at.state, at.review.seat), at.state.players), [at]);
  const rows = React.useMemo(() => defenceRows(at.tiles, at.decision, props.count, columns), [at, props.count, columns]);
  return <AnalysisPanel side="defence" count={props.count} rows={rows} enabled={ui.shown.defence} peeking={ui.peeking === 'defence'} seated={columns.map(c => c !== null)}
    onShown={on => ui.changeShown('defence', on)} hover={ui.hoverFor('defence')} onHover={ui.setHover}
    onPoint={pointed => ui.setPointed(pointed && { side: 'defence', ...pointed })}
    pointed={ui.pointed} onZoom={ui.setZoom.defence} />;
}

const ALL_SEATED = [true, true, true];

/** The right panel: Miai's moves and where each leads. */
export function AttackPanel(props: { at: DecisionAt; ui: DecisionView; count: number }): JSX.Element {
  const { at, ui } = props;
  const rows = React.useMemo(() => attackRows(at.attack, props.count), [at, props.count]);
  return <AnalysisPanel side="attack" count={props.count} rows={rows} enabled={ui.shown.attack} peeking={ui.peeking === 'attack'} seated={ALL_SEATED}
    onShown={on => ui.changeShown('attack', on)} hover={ui.hoverFor('attack')} onHover={ui.setHover}
    onPoint={pointed => ui.setPointed(pointed && { side: 'attack', ...pointed })}
    pointed={ui.pointed} onZoom={ui.setZoom.attack} />;
}

/** Miai's card: its move beside the one played. */
export function MiaiCard(props: { name: string; at: DecisionAt; ui: DecisionView }): JSX.Element {
  return <DecisionCard name={props.name} decision={props.at.attack} onHover={props.ui.setHover} open={props.at.open} />;
}

/** The table at the step, its marks and its riichi to look into. A page adds what its table does besides. */
export function DecisionBoard(props: { at: DecisionAt; ui: DecisionView; names: string[] }
  & Pick<BoardProps, 'models' | 'open' | 'onRound' | 'onTurns' | 'onRiverJump'>): JSX.Element {
  const { at, ui, names, ...rest } = props;
  return <Board state={at.state} viewer={at.review.seat} names={names} decision={at.decision} odds={ui.odds}
    declaring={ui.declaring} onDeclaring={ui.setDeclaring} believed={at.believed} hover={ui.hoverFor('hands')} onHover={ui.setHover} {...rest} />;
}

/** The pointed move enlarged, as each panel that is on and drawn names it. */
export function DecisionZoom(props: { ui: DecisionView }): JSX.Element {
  return <><AnalysisZoom group={props.ui.zooms.defence} /><AnalysisZoom group={props.ui.zooms.attack} /></>;
}
