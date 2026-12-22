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
import { useErrorText, useStrings } from '@miai/ui';
import type { RequestHeaders } from '@miai/ui';
import { askReview, createRoom, tableRequest } from './api';
import type { GameLength } from './api';
import { playMemory } from './board/playMemory';
import { strings } from './i18n';
import { rowKey, rowsFor, standardRows } from './modelList';
import type { ModelRow } from './modelList';
import { leaveTables, liveSessions } from './pages/LiveRoom';
import { editorPath } from './recordLink';
import type { UseRequestCheck } from './requestCheck';
import { logPlayers, modeAcross, modesFor, stillTyped } from './review/review';
import type { Players, ReviewMode, TenhouLog } from './review/review';
import { useRecordInput } from './useRecordInput';
import type { OpenReview } from './useRecordInput';

export interface HomeProps {
  navigate: (path: string) => void;
  tab: 'play' | 'review';
}

/** A model list and the requests that refer to its rows. */
export interface HomeModels {
  rows(players: Players): ModelRow[];
  select(current: readonly string[], key: string): readonly string[];
  play(players: Players, length: GameLength, opponent: ModelRow, name: string, headers: RequestHeaders): ReturnType<typeof createRoom>;
  review(players: Players, log: TenhouLog, seat: number, rows: ModelRow[], selected: ModelRow[], headers: RequestHeaders, signal: AbortSignal): Promise<string>;
}

export const standardModels: HomeModels = {
  rows: standardRows,
  select: (_, key) => [key],
  play: (players, length, opponent, name, headers) => createRoom(tableRequest(players, length, opponent.mode!, name), headers),
  async review(_players, log, seat, _rows, selected, headers, signal) {
    return (await askReview(log, seat, selected[0].mode!, headers, signal)).id;
  },
};

/** Both tabs keep their own request check mounted across tab changes. */
export function useHome({ tab, navigate }: HomeProps, useCheck: UseRequestCheck, openReview: OpenReview, models: HomeModels) {
  const t = useStrings(strings);
  const errorText = useErrorText();
  const check = useCheck();
  const playCheck = useCheck();
  const services = check.services ?? playCheck.services;
  // Selections belong to a table size, even when both catalogs use the same names.
  const [selections, setSelections] = React.useState<Record<Players, readonly string[]>>({
    3: [modesFor(3)[2]], 4: [modesFor(4)[2]],
  });
  const reviewing = React.useRef<AbortController | null>(null);
  React.useEffect(() => () => {
    reviewing.current?.abort();
  }, []);
  const seatLabel = React.useId();
  // The Play tab starts from the last table's settings.
  const [kept] = React.useState(() => playMemory.settings());
  const [name, setName] = React.useState(kept.name);
  const [players, setPlayers] = React.useState<Players>(kept.players);
  const [length, setLength] = React.useState<GameLength>(kept.length);
  const [startStyles] = React.useState<Record<Players, ReviewMode>>(() => ({
    3: modeAcross(kept.style, kept.players, 3), 4: modeAcross(kept.style, kept.players, 4),
  }));
  const [opponents, setOpponents] = React.useState<Record<Players, string>>(startStyles);
  const editor = editorPath(players);
  const [starting, setStarting] = React.useState(false);
  const [playError, setPlayError] = React.useState<string | null>(null);

  function onPlayers(count: Players): void {
    setPlayers(count);
    const saved = playMemory.settings();
    if (saved.players !== count) {
      playMemory.keepSettings({ ...saved, players: count, style: modeAcross(saved.style, saved.players, count) });
    }
  }

  const record = useRecordInput(tab, check, services, onPlayers, openReview);
  const { log, seat, kind, text, left, setBusy, setError } = record;
  const majsoulDisabled = services?.majsoul_links === false;
  const unread = kind === 'neither' && text.trim() !== '' && (left || !stillTyped(text))
    ? (text.trim().startsWith('{') ? t.notALog : t.notALink)
    : null;
  const logSeats = logPlayers(log) ?? players;
  const analysisRows = models.rows(logSeats);
  const reviewers = rowsFor(analysisRows, 'review');
  const selection = selections[logSeats];
  const reviewerChosen = (row: ModelRow) => selection.includes(row.mode ?? rowKey(row));
  const selected = reviewers.filter(reviewerChosen);
  const playRows = rowsFor(models.rows(players), 'play');
  const opponentRow = playRows.find(row => (row.mode ?? rowKey(row)) === opponents[players]) ?? playRows.find(row => row.mode === startStyles[players]);
  const style = opponentRow?.mode ?? startStyles[players];

  function pickReviewer(row: ModelRow): void {
    const key = row.mode ?? rowKey(row);
    setSelections(old => ({ ...old, [logSeats]: models.select(old[logSeats], key) }));
  }
  function pickOpponent(row: ModelRow): void {
    setOpponents(old => ({ ...old, [players]: row.mode ?? rowKey(row) }));
  }
  const names = log ? Array.from({ length: logSeats }, (_, i) => {
    const name = log.name?.[i];
    return typeof name === 'string' && name.length ? name : `${t.player} ${i + 1}`;
  }) : null;

  async function onPlay(): Promise<void> {
    setStarting(true);
    setPlayError(null);
    const shown = name.trim() || t.player;
    try {
      await leaveTables();
      const room = await models.play(players, length, opponentRow!, shown, playCheck.headers);
      liveSessions.persist(room.room_id, { seat: String(room.your_seat), token: room.your_token });
      // A remote opponent leaves the previous style for this table size unchanged.
      playMemory.keepSettings({ players, length, style, name });
      navigate(`/p/${room.room_id}`);
    } catch (e) {
      setPlayError(errorText(e));
      setStarting(false);
    }
  }

  async function onReview(): Promise<void> {
    if (log === null || seat === null) return;
    const request = new AbortController();
    reviewing.current = request;
    setBusy('review');
    setError(null);
    let id: string;
    try {
      id = await models.review(logSeats, log, seat, analysisRows, selected, check.headers, request.signal);
    } catch (e) {
      if (request.signal.aborted) return;
      setError({ at: 'review', text: errorText(e) });
      setBusy(null);
      return;
    } finally {
      // Navigating unmounts Home. Only a submission still in flight belongs to its cleanup.
      reviewing.current = null;
    }
    if (!request.signal.aborted) navigate(`/r/${id}`);
  }

  return {
    check, playCheck, services, record, editor, majsoulDisabled, unread,
    name, setName, players, onPlayers, length, setLength, starting, playError, onPlay,
    playRows, opponentRow, pickOpponent, style,
    seatLabel, logSeats, names, reviewers, reviewerChosen, pickReviewer, onReview,
    canReview: log !== null && seat !== null && record.busy === null && selected.length > 0,
  };
}
