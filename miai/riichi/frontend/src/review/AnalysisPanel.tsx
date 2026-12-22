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
import { useStrings } from '@miai/ui';
import { MiniMeld } from '../board/Board';
import { actionOf } from './DecisionCard';
import { ATTACK_FULL, shownRows, barHeight, DEFENCE_FULL, POINT_TIERS, sum, tierSums } from './analysis';
import type { AnalysisRow } from './analysis';
import type { ReviewHover } from '../board/handInteraction';
import { strings } from '../i18n';
import { percent } from '../board/percent';
import { Tile } from '../board/Tile';
import type { TileSize } from '../board/Tile';

export type AnalysisSide = 'defence' | 'attack';
export type AnalysisArea = AnalysisSide | 'decision';
const ZOOM_GAP = 4; // room units between a row and its zoom
/** What a panel shows enlarged of one row: one of its three groups, or with none the row as a whole, its chances summed. */
export interface ZoomGroup {
  side: AnalysisSide;
  row: AnalysisRow;
  index: number | null;
  /** Whether the pointer is in this panel. There a zoom opens beside its row; pointed at from elsewhere it keeps one place,
   *  level with the page's buttons. */
  within: boolean;
}

/** The pointed move's row in a panel that is on, zoomed. A pointer in a panel opens that panel's alone: the group it is on,
 *  the whole row otherwise. Pointed at from the table or the card, both panels open the row whole. */
function zoomOf(side: AnalysisSide, rows: AnalysisRow[], shown: boolean, key: string | undefined,
  pointed: { side: AnalysisSide; index: number | null } | null): ZoomGroup | null {
  const row = shown && (pointed === null || pointed.side === side) ? rows.find(r => r.key === key) : undefined;
  return row === undefined ? null : { side, row, index: pointed === null ? null : pointed.index, within: pointed !== null };
}

function RowHead(props: { row: AnalysisRow; size?: TileSize }): JSX.Element {
  const t = useStrings(strings);
  const { row } = props;
  if (row.pai) return <Tile name={row.pai} size={props.size ?? 'tb'} />;
  const action = actionOf(t, row.option!);
  // A kan is its word and its tile; four copies of one tile say nothing more.
  if (action.tiles.length === 4) return <span className="od-head"><span>{action.verb}</span><Tile name={action.called} size="cm" /></span>;
  return <span className="od-head">{action.tiles.length > 1 ? <MiniMeld option={row.option!} /> : <span>{action.verb}</span>}</span>;
}

/** A viewer's independent switches. Storage can be blocked; the choice still lasts for this page. */
export function useAnalysisVisibility(initial?: boolean): [Record<AnalysisArea, boolean>, (side: AnalysisArea, on: boolean) => void] {
  const [shown, setShown] = React.useState(() => {
    if (initial !== undefined) return { defence: initial, attack: initial, decision: initial };
    try {
      const saved = JSON.parse(localStorage.getItem('riichi-review-analysis') ?? '{}');
      return { defence: saved.defence !== false, attack: saved.attack !== false, decision: saved.decision !== false };
    } catch { return { defence: true, attack: true, decision: true }; }
  });
  const change = (side: AnalysisArea, on: boolean) => setShown(previous => {
    const next = { ...previous, [side]: on };
    try { localStorage.setItem('riichi-review-analysis', JSON.stringify(next)); } catch { /* page preference only */ }
    return next;
  });
  return [shown, change];
}

/** Whether the table draws its marks on the hand's tiles and the call block; kept for the next review. */
export function useOddsVisibility(initial?: boolean): [boolean, (on: boolean) => void] {
  const [shown, setShown] = React.useState(() => {
    if (initial !== undefined) return initial;
    try { return localStorage.getItem('riichi-review-odds') !== 'off'; } catch { return true; }
  });
  const change = (on: boolean) => {
    setShown(on);
    try { localStorage.setItem('riichi-review-odds', on ? 'on' : 'off'); } catch { /* page preference only */ }
  };
  return [shown, change];
}

export function AnalysisPanel(props: {
  side: AnalysisSide; rows: AnalysisRow[]; count: number; enabled: boolean; peeking: boolean; onShown: (on: boolean) => void;
  hover: ReviewHover | null; onHover: (hover: ReviewHover | null) => void; onPoint: (pointed: { index: number | null } | null) => void;
  pointed: { side: AnalysisSide; index: number | null } | null; onZoom: (group: ZoomGroup | null) => void;
  /** Per column, whether anyone sits there: a three-player table leaves one defence column blank. */
  seated: readonly boolean[];
}): JSX.Element {
  const t = useStrings(strings);
  const { side, rows } = props;
  const shown = props.enabled || props.peeking;
  const attack = side === 'attack';
  const visible = shownRows(rows, props.count, props.hover?.key);
  const labels = attack ? [t.riichi, t.dama, t.called] : [t.previousSeat, t.oppositeSeat, t.nextSeat];
  const titles = attack ? [t.winRiichi, t.winDama, t.winCalled] : [t.dealPrevious, t.dealOpposite, t.dealNext];
  const cells = (head: React.ReactNode, groups: React.ReactNode) => attack ? <>{groups}{head}</> : <>{head}{groups}</>;
  const leave = () => { props.onHover(null); props.onPoint(null); };
  // The panel names its own zoom, from its own rows: a panel that fails to draw names none, and its failure stays its own.
  // The zoom is one value while the rows, the pointed move and the pointer's place are what they were, so naming it
  // again changes nothing.
  const pointedKey = props.hover?.key;
  const { pointed, onZoom } = props;
  const zoom = React.useMemo(() => zoomOf(side, rows, shown, pointedKey, pointed), [side, rows, shown, pointedKey, pointed]);
  React.useLayoutEffect(() => {
    onZoom(zoom);
    return () => onZoom(null);
  }, [zoom, onZoom]);
  return (
    <aside className={`side-panel ${side}${shown ? '' : ' covered'}`} aria-label={t[side]} onMouseEnter={() => props.onPoint({ index: null })} onMouseLeave={leave}>
      <div className={`side-body od ${attack ? 'good' : 'bad'}`}>
        <table className="od-table">
          <colgroup>{cells(<col className="tile" />, <><col /><col /><col /></>)}</colgroup>
          <thead><tr>{cells(
            <th scope="col" className="head"><label className="od-switch">
              <input type="checkbox" checked={props.enabled} aria-label={attack ? t.showAttack : t.showDefence}
                onChange={e => { props.onShown(e.target.checked); leave(); }} />
              <span className="hand-sort-switch" aria-hidden="true" />
              <span>{attack ? t.switchAttack : t.switchDefence}</span>
            </label></th>,
            labels.map((label, i) => <th scope="col" key={i} aria-hidden={!shown}>{props.seated[i] ? label : null}</th>),
          )}</tr></thead>
          <tbody aria-hidden={!shown}>{Array.from({ length: props.count }, (_, index) => {
            const row = visible[index];
            if (row === undefined) return (
              <tr key={`empty-${index}`} aria-hidden="true">
                {cells(<td className="head" />, props.seated.map((seated, i) => <td key={i}>{seated ? <div className="od-hist" /> : null}</td>))}
              </tr>
            );
            return (
              <tr key={index} tabIndex={shown ? 0 : -1}
                className={['row', row.played ? 'played' : row.pick ? 'pick' : '', shown && props.hover?.key === row.key ? 'on' : ''].join(' ')} data-row={row.key}
                onMouseEnter={() => props.onHover({ key: row.key, event: row.option?.event })}
                onMouseLeave={() => props.onHover(null)} onFocus={() => props.onHover({ key: row.key, event: row.option?.event })}
                onBlur={() => props.onHover(null)}>
                {cells(<td className="head"><RowHead row={row} /></td>, row.groups.map((values, i) => values === null ? <td key={i} /> : (
                  <td key={i} onMouseEnter={() => props.onPoint({ index: i })} onMouseLeave={() => props.onPoint({ index: null })}><div className="od-hist" role="img" aria-label={`${titles[i]} ${percent(sum(values))}`}>
                    {values.map((v, k) => <span key={k}><i className={k >= 3 ? 'big' : ''}
                      style={{ height: `${barHeight(v, attack ? ATTACK_FULL : DEFENCE_FULL)}%` }} /></span>)}
                  </div></td>
                )))}
              </tr>
            );
          })}</tbody>
        </table>
      </div>
    </aside>
  );
}

/** A sibling of the cards, positioned in room coordinates so their overflow never clips it. It opens within its panel, away from its row. */
export function AnalysisZoom(props: { group: ZoomGroup | null }): JSX.Element {
  const t = useStrings(strings);
  const box = React.useRef<HTMLDivElement>(null);
  const last = React.useRef<ZoomGroup | null>(null);
  if (props.group !== null) last.current = props.group;
  const group = last.current;
  const [open, setOpen] = React.useState(false);
  React.useLayoutEffect(() => {
    const el = box.current;
    if (props.group === null || el === null) { setOpen(false); return undefined; }
    const parent = el.parentElement!;
    const { side, row: { key }, within } = props.group;
    const line = [...parent.querySelectorAll<HTMLElement>(`.side-panel.${side} tr.row`)].find(tr => tr.dataset.row === key)!;
    const room = parent.getBoundingClientRect();
    const scale = room.width / parent.offsetWidth;
    const panel = line.closest('.side-panel')!.getBoundingClientRect();
    const row = line.getBoundingClientRect();
    const from = (panel.left - room.left) / scale;
    const to = (panel.right - room.left) / scale - el.offsetWidth;
    // Pointed at from the table or the card, every move's zoom takes one height: over the page's buttons on the right, and
    // level with them on the left.
    const foot = parent.querySelector('.side-foot')!.getBoundingClientRect();
    // Every zoom sits in the middle of its panel's width.
    const left = (from + to) / 2;
    // It stays over its panel, for the table's discards, and opens away from the row it speaks of: down from the upper
    // half and up from the lower, so that row stays in sight. Where the canvas ends too soon on that side (a short
    // portrait panel, a tall zoom over a low row) it opens on the other, and where neither side holds it, it stays
    // within the canvas and covers what it must.
    const below = (row.bottom - room.top) / scale + ZOOM_GAP;
    const above = (row.top - room.top) / scale - ZOOM_GAP - el.offsetHeight;
    const upperHalf = row.top + row.height / 2 < panel.top + panel.height / 2;
    const fitsBelow = below + el.offsetHeight <= parent.clientHeight;
    const fitsAbove = above >= 0;
    const down = within && fitsBelow && (upperHalf || !fitsAbove);
    const top = !within ? ((foot.top + foot.bottom) / 2 - room.top) / scale - el.offsetHeight / 2 : down ? below : Math.max(0, Math.min(parent.clientHeight - el.offsetHeight, above));
    Object.assign(el.style, { left: `${left}px`, top: `${top}px` });
    setOpen(true);
  }, [props.group]);
  const attack = group?.side === 'attack';
  const titles = attack ? [t.winRiichi, t.winDama, t.winCalled] : [t.dealPrevious, t.dealOpposite, t.dealNext];
  // A whole row sums its three groups by size: a tile's deal-ins to whomever, an option's wins however it wins.
  const values = group === null ? [] : group.index !== null ? group.row.groups[group.index]! : tierSums(group.row.groups);
  return (
    <div ref={box} className={`od-zoom ${attack ? 'good' : 'bad'}${open ? ' open' : ''}`} aria-hidden="true">
      <div className="od-zoom-content">{group && <>
        <div className="od-zoom-head"><RowHead row={group.row} size="cm" />
          <span>{group.index === null ? attack ? t.winAll : t.dealAll : titles[group.index]}</span>
          <b>{percent(sum(values))}</b></div>
        <div className="od-zoom-bars">{values.map((v, i) => (
          <div key={i}><span>{percent(v)}</span><i className={i >= 3 ? 'big' : ''}
            style={{ height: `calc((100% - var(--bar-label)) * ${barHeight(v, attack ? ATTACK_FULL : DEFENCE_FULL) / 100})` }} /></div>
        ))}</div>
        <div className="od-zoom-tags">{POINT_TIERS.map((n, i) => <span className={i >= 3 ? 'big' : ''} key={n}>{n}</span>)}</div>
      </>}</div>
    </div>
  );
}
