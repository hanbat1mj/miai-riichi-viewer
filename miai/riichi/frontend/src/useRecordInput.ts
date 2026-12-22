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
import { readLink } from './api';
import type { ReadLink } from './generated/contract';
import { strings } from './i18n';
import type { RequestCheck } from './requestCheck';
import { canReadLink, logPlayers, pastedKind, pastedLog, pastedReview } from './review/review';
import type { Players, TenhouLog } from './review/review';

type Tab = 'play' | 'review';
export type OpenReview = (path: string, signal: AbortSignal) => void | Promise<{ log: TenhouLog; seat: number }>;

/** Both forms own exactly one read. Opening a review navigates on the site and imports its game on desktop. */
export function useRecordInput(initial: Tab, check: RequestCheck, services: RequestCheck['services'],
                               onPlayers: (players: Players) => void, openReview: OpenReview) {
  const t = useStrings(strings);
  const errorText = useErrorText();
  const [tab, setTab] = React.useState(initial);
  const [text, setText] = React.useState('');
  const [linkLog, setLinkLog] = React.useState<TenhouLog | null>(null);
  const [seat, setSeat] = React.useState<number | null>(null);
  const [busy, setBusy] = React.useState<'link' | 'review' | null>(null);
  const [error, setError] = React.useState<{ at: 'link' | 'review'; text: string } | null>(null);
  const [left, setLeft] = React.useState(false);
  const pasting = React.useRef(false);
  const reading = React.useRef<AbortController | null>(null);

  const cancelRead = React.useCallback(() => {
    if (reading.current) {
      reading.current.abort();
      reading.current = null;
      setBusy(null);
    }
  }, []);

  React.useEffect(() => {
    const follow = () => {
      cancelRead();
      setTab(window.location.pathname === '/play' ? 'play' : 'review');
    };
    window.addEventListener('popstate', follow);
    return () => {
      window.removeEventListener('popstate', follow);
      reading.current?.abort();
    };
  }, [cancelRead]);

  function onTab(next: Tab): void {
    if (tab !== next) cancelRead();
    setTab(next);
    window.history.replaceState(window.history.state, '', `${next === 'play' ? '/play' : '/'}${window.location.search}`);
  }

  async function load(read: (signal: AbortSignal) => Promise<void>, explain: (error: unknown) => string) {
    reading.current?.abort();
    const request = new AbortController();
    reading.current = request;
    setBusy('link');
    setError(null);
    try {
      await read(request.signal);
    } catch (error) {
      if (!request.signal.aborted) setError({ at: 'link', text: explain(error) });
    } finally {
      if (reading.current === request) {
        reading.current = null;
        if (!request.signal.aborted) setBusy(null);
      }
    }
  }

  function onReadLink(value: string) {
    const review = pastedReview(value);
    return load(async signal => {
      if (pastedKind(value) === 'majsoul') {
        const configured = services ?? await check.configuration();
        if (signal.aborted || !configured.majsoul_links) return;
      }
      function accept(answer: ReadLink) {
        const record = answer.log as TenhouLog;
        setLinkLog(record);
        const count = logPlayers(record);
        if (count !== null) onPlayers(count);
        setSeat(answer.seat);
      }
      if (review === null) return readLink(value.trim(), check.headers, signal, accept);
      const answer = await openReview(review, signal);
      if (answer && !signal.aborted) accept(answer);
    }, review === null ? errorText : () => t.reviewImportFailed);
  }

  function onText(value: string, fromPaste: boolean): void {
    pasting.current = false;
    cancelRead();
    setText(value);
    setLinkLog(null);
    setError(null);
    setLeft(false);
    const count = logPlayers(pastedLog(value));
    if (count === null) setSeat(null);
    else {
      onPlayers(count);
      if (seat !== null && seat >= count) setSeat(null);
    }
    if (fromPaste && busy !== 'review') {
      const source = pastedKind(value);
      if (source === 'review' || source === 'link' || source === 'majsoul') void onReadLink(value);
    }
  }

  function onPaste(): void {
    pasting.current = true;
    // An unchanged paste sends no change event.
    window.setTimeout(() => { pasting.current = false; }, 0);
  }

  function openGame(game: Promise<TenhouLog>) {
    return load(async signal => {
      const record = await game;
      if (!signal.aborted) onText(JSON.stringify(record), false);
    }, () => t.libraryLoadFailed);
  }

  const kind = pastedKind(text);
  const linkReady = canReadLink(kind, services) || (kind === 'majsoul' && services === null);
  const canRead = (kind === 'review' || linkReady) && linkLog === null && busy === null;
  return {
    tab, onTab, text, kind, log: pastedLog(text) ?? linkLog, seat, setSeat, busy, setBusy, error, setError,
    left, setLeft, onPaste, onChange: (value: string) => onText(value, pasting.current),
    paste: (value: string) => onText(value, true), openGame, canRead, read: () => onReadLink(text),
  };
}
