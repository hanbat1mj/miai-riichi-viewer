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
import { optionKey } from './analysis';
import { MeldTiles, meldOf } from '../board/Board';
import type { ReviewHover } from '../board/handInteraction';
import { strings } from '../i18n';
import type { RiichiStrings } from '../i18n';
import { faultOf, followingDiscards, lossText, worthAgainst, worthOf, worthText } from './review';
import type { ReviewDecision, ReviewOption } from './review';
import { Tile } from '../board/Tile';

/** One option as the card says it: a verb, its tiles, and how a discard left the hand. */
interface Action {
  verb: string;
  note: string;
  tiles: string[];
  side: number | null;
  /** The tile a call takes, or the discarded or won tile; '' for none. */
  called: string;
  /** A closed kan: its meld lies with the end tiles face down. */
  closed: boolean;
  /** A riichi named with its discard: the tile lies sideways, as the declaration does in a river. */
  declared: boolean;
  /** The tile a chi or pon would discard next; '' for none. */
  then: string;
}

/** Miai's riichi with the discard it would declare with, where the review read one. */
function riichiWith(t: RiichiStrings, discard: ReviewOption): Action {
  const e = discard.event;
  return { verb: t.riichi, note: e.tsumogiri ? t.tsumogiriNote : t.tedashi, tiles: [e.pai!], side: null, called: e.pai!, closed: false, declared: true, then: '' };
}

export function actionOf(t: RiichiStrings, option: ReviewOption): Action {
  const e = option.event;
  const none = { note: '', tiles: [], side: null, called: '', closed: false, declared: false, then: '' };
  switch (e.type) {
    case 'dahai':
      return { ...none, verb: t.discardVerb, note: e.tsumogiri ? t.tsumogiriNote : t.tedashi, tiles: [e.pai!], called: e.pai! };
    case 'chi': case 'pon': case 'daiminkan': case 'ankan': case 'kakan':
      return { ...none, verb: e.type === 'chi' ? t.chi : e.type === 'pon' ? t.pon : t.kan, ...meldOf(option), called: e.type === 'ankan' ? e.consumed![0] : e.pai!, closed: e.type === 'ankan' };
    case 'kita': return { ...none, verb: t.kita, tiles: [e.pai!], called: e.pai! };
    case 'reach': return { ...none, verb: t.riichi };
    case 'hora': return { ...none, verb: e.actor === e.target ? t.tsumo : t.ron, tiles: [e.pai!], called: e.pai! };
    case 'ryukyoku': return { ...none, verb: t.kyuushu };
    case 'none': return { ...none, verb: t.skip };
    default: throw new Error(`No decision is a ${e.type}.`);
  }
}

/** One action: its tiles as the table draws them, the verb, and how a discard left the hand. A chi or pon draws its
 *  whole meld at either card width, a kan its one tile; a pass, a riichi or nine terminals has no tiles. */
function ActionLine(props: { action: Action; half: boolean }): JSX.Element {
  const t = useStrings(strings);
  const { action } = props;
  const meld = action.tiles.length === 3;
  return (
    <div className={`dact${meld ? ' call' : ''}`}>
      {action.tiles.length > 0 && (
        <span className="dact-tiles">
          {meld ? <MeldTiles tiles={action.tiles} side={action.side} closed={action.closed} size="cm" /> : <Tile name={action.called} size="tb" side={action.declared} />}
        </span>
      )}
      {/* The note sits under the verb, so half a card holds "Cut" and "from hand" alike; the discard a call
          leads to stands there too, its word and the tile, small. */}
      <span className="dact-words">
        <strong className="dact-verb">{action.verb}</strong>
        {action.note && <em className="dact-note">{action.note}</em>}
        {action.then && <span className="dact-then">{t.discardVerb}<Tile name={action.then} size="sm" /></span>}
      </span>
    </div>
  );
}

/** The viewer's decision, after Washizu's decision card: one block when the move played is Miai's choice
 *  (labelled the same), or Miai's ≠ the played one side by side, the played one labelled by its verdict (a
 *  difference, or a bad move). A claim another seat's higher claim overrode leaves the played move unknown, as the
 *  log records no pass: Miai's block then stands beside an unknown one. Miai's block has the worth
 *  it expects of the game in its top right corner, a played move that differs its difference from that. The card keeps its place and height on every step, stays through the step after a
 *  decision as the attack panel does, and is blank otherwise. A block under the pointer marks its move in the
 *  panels and the hand. */
export function DecisionCard(props: {
  name: string;
  decision: ReviewDecision | null; onHover: (hover: ReviewHover | null) => void;
  /** A decision nothing has answered yet: an edited position's, the game stopping at it. Miai's block stands alone. */
  open?: boolean;
}): JSX.Element {
  const t = useStrings(strings);
  const d = props.decision;
  if (d === null) return <div className="dcard" />;
  // Each block is filled as a hand tile is, to the move's chance; a move Miai agrees with and a bad move are filled whole.
  // Miai's riichi names the tile it would declare with, and Miai's chi or pon the tile it would discard next, where the
  // player did not make that move. Where the player made it too, the shared block is the word: the tile is the next
  // step's decision, judged there. A riichi, chi or pon that is the player's alone is the word as well.
  const following = followingDiscards(d);
  const block = (label: string, option: ReviewOption, kind: string, half: boolean, fill: number) => {
    const next = option === d.options[0] ? following[0] : undefined;
    const declared = option.event.type === 'reach' ? next : undefined;
    // The corner of Miai's block is what the game is expected to be worth after its move; the corner of a played move
    // that is not Miai's is the difference from that. A move's chance is the height its block is filled to, and the
    // figure over its tile or button.
    const value = worthOf(option);
    const worth = worthAgainst(option, d.options[0]);
    const action = declared !== undefined ? riichiWith(t, declared) : { ...actionOf(t, option), then: next?.event.pai ?? '' };
    return (
      <div className={`dside ${kind}`} style={{ '--fill-to': `${fill * 100}%` } as React.CSSProperties} onMouseEnter={() => props.onHover({ key: optionKey(option.event), event: option.event })}
        onMouseLeave={() => props.onHover(null)}>
        <span className="dside-head"><small title={label}>{label}</small>{value === null ? null : worth === null ? <span>E[V] = {worthText(value)}pt</span> : <span>{lossText(worth)}pt</span>}</span>
        <ActionLine action={action} half={half} />
      </div>
    );
  };
  const pick = d.options[0];
  const label = props.name;
  if (props.open && d.played === null) return <div className="dcard">{block(label, pick, 'miai', false, pick.p)}</div>;
  if (d.played === null) {
    return (
      <div className="dcard vs">
        {block(label, pick, 'miai', true, pick.p)}
        <span className="dvs-sep" aria-hidden="true" />
        <div className="dside unknown">
          <span className="dside-head"><small>{t.unknownMove}</small></span>
          <div className="dact"><span className="dact-words"><span className="dact-overridden">{t.overridden}</span></span></div>
        </div>
      </div>
    );
  }
  if (d.played === 0) return <div className="dcard">{block(d.matched === null ? label : `${label} · ${t.same}`, pick, d.matched === null ? 'miai' : 'same', false, 1)}</div>;
  const fault = faultOf(d);
  return (
    <div className="dcard vs">
      {block(label, pick, 'miai', true, d.bad ? 1 : pick.p)}
      <span className="dvs-sep" aria-hidden="true">≠</span>
      {block(fault === 'big' ? t.bigBadMove : d.bad ? t.badMove : fault === 'doubtful' ? t.doubtfulMove : t.differs, d.options[d.played], d.bad ? 'bad' : 'differs', true, d.bad ? 1 : d.options[d.played].p)}
    </div>
  );
}
