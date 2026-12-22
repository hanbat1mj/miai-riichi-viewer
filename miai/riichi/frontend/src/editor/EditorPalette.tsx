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
import { strings } from '../i18n';
import { MiniMeld } from '../board/Board';
import { Tile } from '../board/Tile';
import { kindOf } from '../board/tiles';
import { placeOf } from '../board/seats';
import { PALETTE_LINES } from '../review/roomLayout';
import { NEXT_AT, addAddedKan, addClosedKan, addKita, forcedCut, left, pickConflict, rulesOf, sameCall, seatLines, setCall, setDeclaration, setRiichiNext, viewOf, wayCount } from './editor';
import type { Call, DeclKind, Discard, Position, Target } from './editor';

/** The palette as the defence table stands on the panel's fifteen lines: its head, then fourteen ruled rows. These are
 *  the first ten, the tiles in four columns read down: each suit 1 to 9 with the red five after its fives, and the honours. */
const PALETTE_ROWS: (string | null)[][] = Array.from({ length: PALETTE_LINES }, (_, row) => {
  const n = ['1', '2', '3', '4', '5', '5r', '6', '7', '8', '9'][row];
  const suits = ['m', 'p', 's'].map(suit => (n === '5r' ? `5${suit}r` : `${n}${suit}`));
  return [...suits, ['E', 'S', 'W', 'N', 'P', 'F', 'C'][row] ?? null];
});

export interface Choice { by: number; kind: DeclKind }

type Edit = (p: Position, focus: Target | null, options?: { notice: string | null }) => void;
type RelName = (seat: number) => string;
interface TilesProps {
  p: Position; focus: Target; place: Target; counts: Map<string, number>;
  cutNext: boolean; cutAt: (at: number) => void; pickAll: (tiles: string[], drawnCut: boolean) => void;
  deletable: boolean; del: () => void; undo: (() => void) | null;
}

interface ActionsProps {
  choosing: Choice | null; setChoosing: (choice: Choice | null) => void;
  p: Position; focus: Target; seats: ReturnType<typeof seatLines>; edit: Edit; cutBy: (k: number) => string | null; relName: RelName;
  /** `seat`: a line to each seat, in its place at the table. `turn`: two lines, the eight declarations a moment allows. */
  lines: 'seat' | 'turn';
}

type PaletteProps = TilesProps & ActionsProps;

function ShortcutsHelp() {
  const t = useStrings(strings);
  return (
    <span className="nav-help palette-help" tabIndex={0} role="img" aria-label={t.shortcutsLabel}>
      ?
      <span className="nav-help-tip" role="tooltip">
        {t.editShortcuts.split('\n').map(line => line.split('|')).map(([keys, what]) => (
          <span className="nav-help-row" key={keys}><b>{keys}</b><span>{what}</span></span>))}
      </span>
    </span>
  );
}

/** The palette's lines `from` up to `to`, the tiles and its three keys: a column holds all ten, a portrait editor's two
 *  panels a run each. What cannot go into the frame is off. */
export function PaletteTiles({ p, focus, place, counts, cutNext, cutAt, pickAll, deletable, del, undo, from, to }: TilesProps & { from: number; to: number }) {
  const t = useStrings(strings);
  const rules = rulesOf(p);
  const atNext = focus.kind === 'next';
  const framedStep = focus.kind === 'step' ? viewOf(p).play[focus.k] : undefined;
  const discardFramed = atNext || (framedStep?.kind === 'discard' && framedStep.call === null);
  const cell = (pai: string) => {
    const rest = left(rules, counts, pai);
    const primary = pickConflict(p, place, pai, atNext ? cutNext : undefined) === null;
    const drawnCut = discardFramed && pickConflict(p, place, pai, true) === null;
    return (
      <button type="button" key={pai} className="edit-tile palette-cell" disabled={!primary && !drawnCut} title={t.editCellHint}
        onMouseDown={e => e.preventDefault()} onClick={() => pickAll([pai], false)}
        onContextMenu={e => { e.preventDefault(); if (drawnCut) pickAll([pai], true); }}>
        <Tile name={pai} size="tb" />
        <small>×{Math.max(0, rest)}</small>
      </button>
    );
  };

  const cutIndex = atNext ? viewOf(p).play.length : focus.kind === 'step' && framedStep?.kind === 'discard' ? focus.k : null;
  const forced = cutIndex === null ? null : forcedCut(p, cutIndex);
  const cutOn = atNext ? forced ?? cutNext : framedStep?.kind === 'discard' && framedStep.tsumogiri;
  const cutLocked = cutIndex === null || (forced !== null && forced === cutOn);
  const keyCells: Record<number, React.ReactNode> = {
    7: <button type="button" key="cut" className="action-btn palette-key" aria-pressed={cutOn} disabled={cutLocked} onClick={() => cutAt(atNext ? NEXT_AT : cutIndex!)}>{t.editTsumogiri}</button>,
    8: <button type="button" key="delete" className="action-btn palette-key" aria-keyshortcuts="Delete Backspace" disabled={!deletable} onClick={del}>{t.editRemove}</button>,
    9: <button type="button" key="undo" className="action-btn palette-key" aria-keyshortcuts="Control+Z" disabled={!undo} onClick={undo ?? undefined}>{t.editUndo}</button>,
  };
  return (
    <div className="palette-tiles">
      {PALETTE_ROWS.slice(from, to).map((row, i) => row.map((pai, k) => (
        pai !== null && rules.kinds.includes(kindOf(pai)) && (!pai.endsWith('r') || rules.reds.includes(pai)) ? cell(pai)
          : k === 3 && keyCells[from + i] !== undefined ? keyCells[from + i] : <span key={`${from + i}-${k}`} aria-hidden="true" />)))}
    </div>
  );
}

/** The declarations; while one's ways are open, the ways. */
export function PaletteActions({ p, focus, seats, choosing, setChoosing, edit, cutBy, relName, lines }: ActionsProps) {
  const t = useStrings(strings);
  const viewer = p.seat;
  const rules = rulesOf(p);
  const { subjectK, subject, current, actor } = seats;
  const applyCall = (call: Call) => {
    if (subjectK !== null) edit(setCall(p, subjectK, sameCall(call, current) ? null : call), null, { notice: cutBy(subjectK) });
  };
  const atNext = focus.kind === 'next';
  // A closed kan is a "?" kan, its kind chosen on the palette; the seat's own hand is the person's, apart from it.
  const declareClosed = () => {
    const next = addClosedKan(p);
    edit(next, { kind: 'step', k: viewOf(next).play.length - 1 });
  };
  const choose = (by: number, kind: DeclKind) => {
    const line = seats.lines[by];
    if (line.pressed[kind] && current !== null) { applyCall(current); return; }
    const w = line.ways[kind];
    if (wayCount(w) > 1) { setChoosing({ by, kind }); return; }
    if (w.open.length === 1) applyCall(w.open[0]);
    else if (w.closed) declareClosed();
    else if (w.added.length === 1) edit(addAddedKan(p, w.added[0]), null);
  };
  const toggleDeclaration = (seat: number) => {
    if (atNext) edit(setRiichiNext(p, !viewOf(p).riichiNext), focus);
    else if (focus.kind === 'step' && viewOf(p).play[focus.k]?.seat === seat) edit(setDeclaration(p, focus.k, !seats.lines[seat].riichi.on), focus);
  };
  const kindName = { chi: t.editChi, pon: t.editPon, kan: t.editKan } as const;
  let actionRows: React.ReactNode[];
  if (choosing !== null) {
    // Cancel, which leaves the choice; then each way drawn as the meld it makes, the called tile on its side. A call
    // has five ways at most, so the places hold them all.
    const w = seats.lines[choosing.by].ways[choosing.kind];
    const ways: React.ReactNode[] = [
      <button type="button" className="action-btn action-way" key="cancel" aria-keyshortcuts="Escape"
        aria-label={`${t.cancel} ${t.seatAction(relName(choosing.by), kindName[choosing.kind])}`} onClick={() => setChoosing(null)}>{t.cancel}</button>,
      ...w.open.map((call, i) => (
        <button type="button" className="action-btn action-way" key={`call${i}`} aria-pressed={sameCall(call, current)} onClick={() => applyCall(call)}>
          <MiniMeld option={{ event: { type: call.kind, actor: call.by, target: subject?.seat, pai: subject?.pai,
            consumed: call.tiles.filter((_, j) => j !== call.tiles.indexOf(subject?.pai ?? '')) } }} />
        </button>)),
      ...(w.closed ? [<button type="button" className="action-btn action-way" key="closed" onClick={declareClosed}>{t.editAnkan}</button>] : []),
      ...w.added.map(k => {
        const tiles = (viewOf(p).play[k] as Discard).call!.tiles;
        return (
          <button type="button" className="action-btn action-way" key={`added${k}`} onClick={() => edit(addAddedKan(p, k), null)}>
            <MiniMeld option={{ event: { type: 'kakan', actor, pai: kindOf(tiles[0]), consumed: tiles } }} />
          </button>);
      }),
    ];
    // Four lines hold them two to a line; two lines three to a line.
    actionRows = lines === 'seat'
      ? [0, 1, 2, 3].map(r => <div className="palette-row action-row" key={r}>{ways.slice(r * 2, r * 2 + 2)}</div>)
      : [0, 1].map(r => <div className="palette-row action-row way-row" key={r}>{ways.slice(r * 3, r * 3 + 3)}</div>);
  } else {
    const kitaKey = (seat: number) => (
      <button type="button" className="action-btn" key="kita" disabled={!seats.lines[seat].kita}
        onClick={() => edit(addKita(p), null)}>{t.seatAction(relName(seat), t.kita)}</button>);
    const callKey = (seat: number, kind: DeclKind) => {
      const line = seats.lines[seat];
      return (
        <button type="button" className="action-btn" key={`${kind}${seat}`} aria-pressed={line.pressed[kind]}
          disabled={!line.pressed[kind] && wayCount(line.ways[kind]) === 0} title={subjectK === null ? t.editNoSubject : undefined}
          onClick={() => choose(seat, kind)}>{t.seatAction(relName(seat), kindName[kind])}</button>);
    };
    const riichiKey = (seat: number) => {
      const { riichi } = seats.lines[seat];
      return (
        <button type="button" className="action-btn" key="riichi" aria-pressed={riichi.on} disabled={!riichi.on && !riichi.allowed}
          onClick={() => toggleDeclaration(seat)}>{t.seatAction(relName(seat), t.editRiichiShort)}</button>);
    };
    if (lines === 'seat') {
      const seatAt = (place: number) => seats.lines.findIndex((_, s) => placeOf(s, viewer) === place);
      // A seat's line keeps its place at the table: at three seats the opening North stays empty, and the chi a
      // three-seat table has none of gives its place to setting a North aside.
      actionRows = [0, 1, 2, 3].map(place => {
        const seat = seatAt(place);
        return (
          <div className="palette-row action-row seat-row" key={place}>
            {seat >= 0 && <>
              {rules.kita ? kitaKey(seat) : null}
              {(rules.chi ? ['chi', 'pon', 'kan'] as const : ['pon', 'kan'] as const).map(kind => callKey(seat, kind))}
              {riichiKey(seat)}
            </>}
          </div>
        );
      });
    } else {
      // One moment allows eight declarations at most: the discard's next seat may chi it, each other seat pon or kan it,
      // and one seat declares riichi, the framed discard's or the seat to discard next. So eight places, each one kind's,
      // named by the seat that holds it now: the callers in turn order from the discard's next seat, the seat to
      // discard next where no discard is acted on. A three-seat table has a caller less, and setting a North aside in
      // the chi's place.
      const count = seats.lines.length;
      const first = subject === null ? actor : (subject.seat + 1) % count;
      const callers = Array.from({ length: count - 1 }, (_, i) => (first + i) % count);
      const declarer = focus.kind === 'step' && subject !== null ? subject.seat : actor;
      const pad = Array.from({ length: 3 - callers.length }, (_, i) => <span key={`pad${i}`} />);
      actionRows = [
        <div className="palette-row action-row seat-row" key="calls">
          {rules.kita ? kitaKey(actor) : rules.chi ? callKey(first, 'chi') : <span key="none" />}
          {callers.map(seat => callKey(seat, 'pon'))}
          {pad}
        </div>,
        <div className="palette-row action-row seat-row" key="kans">
          {riichiKey(declarer)}
          {callers.map(seat => callKey(seat, 'kan'))}
          {pad}
        </div>,
      ];
    }
  }
  return <div className="palette-actions">{actionRows}</div>;
}

/** The palette as a column: its name, the open declaration and the shortcuts on the head line, the tiles, then the
 *  declarations. */
export function EditorPalette(props: PaletteProps) {
  const t = useStrings(strings);
  return (
    <aside className="side-panel palette" aria-label={t.editPalette}>
      <div className="palette-row action-row action-head">
        <span className="edit-title palette-title">{t.editPositionTitle}</span>
        <ShortcutsHelp />
      </div>
      <PaletteTiles {...props} from={0} to={PALETTE_LINES} />
      <PaletteActions {...props} />
    </aside>
  );
}
