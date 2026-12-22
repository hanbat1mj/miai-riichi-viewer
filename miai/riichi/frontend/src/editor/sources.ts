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
import { copyEvents } from '../board/replay.js';
import type { MjaiEvent } from '../review/review.js';
import { payments } from './order.js';
import type { Position } from './record.js';
import { EMPTY, HIDDEN, sortTiles } from '../board/tiles.js';

type Ref = { at: number; slot?: number };
type Held = { pai: string; ref: Ref; unknown: boolean };
const sourceKey = (ref: Ref) => `${ref.at}:${ref.slot ?? 'draw'}`;
/** A source the record does not name: unknown, or still to be chosen. */
const unnamed = (pai: string) => pai === HIDDEN || pai === EMPTY;
/** A source's tile as the record writes it: a tile still to be chosen is not named there. */
const sourceTile = (pai: string) => (pai === EMPTY ? HIDDEN : pai);

function spentTiles(event: MjaiEvent): string[] {
  if (event.type === 'dahai' || event.type === 'kakan' || event.type === 'kita') return [event.pai!];
  if (['chi', 'pon', 'daiminkan', 'ankan'].includes(event.type)) {
    return event.consumed!.every(pai => pai === EMPTY) ? [] : event.consumed!;
  }
  return [];
}

function inventory(events: MjaiEvent[], seat: number, facts: Map<string, string> = new Map()) {
  const held: Held[] = [];
  const sources: Held[] = [];
  const spent = new Map<number, Ref[]>();
  let drawn: Held | null = null;
  const tileOf = (pai: string, ref: Ref) => (unnamed(pai) ? facts.get(sourceKey(ref)) ?? HIDDEN : pai);
  events.forEach((event, at) => {
    if (event.type === 'start_kyoku') {
      held.splice(0, held.length, ...(event.tehais![seat] ?? []).map((pai, slot) => ({
        pai: tileOf(pai, { at, slot }), ref: { at, slot }, unknown: unnamed(pai),
      })));
      sources.push(...held);
      drawn = null;
    }
    if (event.actor !== seat) return;
    if (event.type === 'tsumo') {
      drawn = { pai: tileOf(event.pai!, { at }), ref: { at }, unknown: unnamed(event.pai!) };
      held.push(drawn); sources.push(drawn);
    }
    const tiles = spentTiles(event);
    const refs: Ref[] = [];
    const cut = event.type === 'dahai';
    for (const pai of tiles) {
      let index = (cut && event.tsumogiri) || (event.type === 'kita' && drawn?.pai === pai) ? (drawn === null ? -1 : held.indexOf(drawn))
        : held.findIndex(tile => tile.pai === pai && (!cut || tile !== drawn));
      // Else an unknown source with no tile of its own yet; never one holding a tile the hand shows.
      if (index < 0 && !(cut && event.tsumogiri)) index = held.findIndex(tile => tile.unknown && unnamed(tile.pai) && (!cut || tile !== drawn));
      if (index >= 0) {
        const tile = held.splice(index, 1)[0];
        if (tile.unknown) tile.pai = pai;
        refs.push(tile.ref);
      }
    }
    if (tiles.length) { spent.set(at, refs); drawn = null; }
  });
  const fact = events[events.length - 1];
  if (fact?.tehai_seat === seat) {
    const remaining = [...fact.tehai!];
    const pending = drawn as Held | null;
    if (pending !== null && pending.unknown && fact.tehai_drawn !== null && fact.tehai_drawn !== undefined) pending.pai = fact.tehai_drawn;
    const known = held.filter(tile => !tile.unknown || tile === pending);
    for (const tile of known) { const index = remaining.indexOf(tile.pai); if (index >= 0) remaining.splice(index, 1); }
    held.filter(tile => tile.unknown && tile !== pending).forEach(tile => { tile.pai = remaining.shift() ?? HIDDEN; });
  }
  return { held, spent, sources, drawn: drawn as Held | null };
}

/** An unnamed pending draw can stand in for the held source of a hand cut. */
const canStandIn = (draw: Held | null) => draw !== null && draw.unknown && unnamed(draw.pai);

/** The deal slot whose tile paid the seat's discard at `at`, when a held tile rather than the draw paid it. */
export function dealSlotOf(events: MjaiEvent[], seat: number, at: number): number | null {
  return inventory(events.slice(0, at + 1), seat).spent.get(at)?.[0]?.slot ?? null;
}

function writeTile(events: MjaiEvent[], seat: number, ref: Ref, pai: string): void {
  if (ref.slot === undefined) events[ref.at].pai = pai;
  else events[ref.at].tehais![seat]![ref.slot] = pai;
}

/** Read the viewer's held tiles and pending draw from the final observation or their recorded sources. */
export function concealed(events: MjaiEvent[], seat: number) {
  const own = inventory(events, seat);
  const observed = events[events.length - 1];
  const tiles = observed.tehai_seat === seat ? [...observed.tehai!] : own.held.map(tile => tile.pai);
  const pending = observed.tehai_seat === seat ? observed.tehai_drawn : own.drawn?.pai;
  const drawn = pending === HIDDEN ? EMPTY : pending ?? EMPTY;
  if (pending !== undefined && pending !== null) { const index = tiles.lastIndexOf(pending); if (index >= 0) tiles.splice(index, 1); }

  return { hand: sortTiles(tiles.map(tile => tile === HIDDEN ? EMPTY : tile)), drawn, pending: pending != null };
}

/** Write the viewer's current concealed tiles and pending draw onto the last event. */
export function observe(events: MjaiEvent[], seat: number, hand: string[], draw: string | null): void {
  Object.assign(events[events.length - 1], {
    tehai_seat: seat, tehai_drawn: draw, tehai: [...sortTiles(hand), ...(draw === null ? [] : [draw])],
  });
}

/** A field-only edit leaves every timed observation intact. A raw MJAI prefix can
 * also be edited; attach its current observation when it first becomes a shareable position. */
export function fieldRecord(p: Position): MjaiEvent[] {
  const events = copyEvents(p.events);
  if (events[events.length - 1].tehai_seat === undefined) {
    const current = concealed(p.events, p.seat);
    observe(events, p.seat, current.hand, current.pending ? current.drawn : null);
  }
  return events;
}

/** Return to an actual event boundary. Undo the seat's later spends and draws in reverse order to carry its hand
 * observation back to that instant. An unnamed draw that stood in for a hand cut leaves with that cut. The
 * observation belongs on the retained prefix; its unknown concealed sources stay unknown. */
export function historyThrough(p: Position, at: number): Position {
  const events = copyEvents(p.events.slice(0, at + 1));
  const end = events[at];
  // The viewer's draw at the decision is the draw slot's: a cut before it sets the tile aside.
  const draw = inventory(p.events, p.seat).drawn;
  const shown = concealed(p.events, p.seat).drawn;
  const drawSlot = draw !== null && draw.ref.at > at && shown !== EMPTY ? shown : p.drawSlot;
  if (end.tehai_seat !== p.seat) {
    const own = inventory(p.events, p.seat);
    const { hand, drawn: pendingDraw } = concealed(p.events, p.seat);
    const held = [...hand, ...(own.drawn === null ? [] : [pendingDraw])];
    const sources = new Map(own.sources.map(tile => [sourceKey(tile.ref), tile]));
    let size = own.held.length;
    let returnedCut: string | null = null;
    // The tile each undone spend returned, by its source: undoing that source's draw takes exactly that tile back.
    const returned = new Map<string, string>();
    const undoDraw = (at: number) => {
      const event = p.events[at];
      const pai = event.tehai_drawn ?? event.pai!;
      const own = returned.get(sourceKey({ at }));
      if (own !== undefined) { returned.delete(sourceKey({ at })); takeFrom(held, own); }
      else if (!unnamed(pai)) takeFrom(held, pai);
      else if (returnedCut === null || !takeFrom(held, returnedCut)) takeFrom(held, EMPTY);
    };
    for (let i = p.events.length - 1; i > at; i--) {
      const event = p.events[i];
      if (event.actor !== p.seat) continue;
      if (event.type === 'tsumo') {
        undoDraw(i);
        size -= 1;
        returnedCut = null;
      } else if (spentTiles(event).length) {
        returnedCut = event.type === 'dahai' ? event.pai! : null;
        for (const ref of own.spent.get(i)!) {
          const tile = sources.get(sourceKey(ref))!;
          size += 1;
          if (!tile.unknown || held.length < size) { held.push(tile.pai); returned.set(sourceKey(ref), tile.pai); }
        }
      }
    }
    const pending = inventory(events, p.seat).drawn;
    const drawn = pending === null ? null : unnamed(pending.pai) ? EMPTY : pending.pai;
    if (pending !== null) undoDraw(pending.ref.at);
    end.tehai_seat = p.seat;
    end.tehai_drawn = drawn;
    end.tehai = [...sortTiles(held), ...(drawn === null ? [] : [drawn])];
  }
  payments(events);
  return { ...p, events, drawSlot };
}

const takeFrom = (tiles: string[], pai: string): boolean => {
  const at = tiles.indexOf(pai);
  if (at >= 0) tiles.splice(at, 1);
  return at >= 0;
};

/** Own source and observation changes for one record operation. An unknown deal slot
 * remains unknown on the wire, even when its current tile is observed. */
export class EditSources {
  readonly events: MjaiEvent[];
  readonly hand: string[];
  drawn: string | null;
  private drawSlot: string | null;
  private readonly origin;
  private readonly heldSources: Set<string>;
  private readonly facts: Map<string, string>;

  constructor(readonly position: Position) {
    const { seat, events } = position;
    this.events = copyEvents(events);
    this.origin = inventory(events, seat);
    this.heldSources = new Set(this.origin.held.map(tile => sourceKey(tile.ref)));
    this.facts = new Map(this.origin.sources.map(tile => [sourceKey(tile.ref), tile.pai]));
    const current = concealed(events, seat);
    this.hand = current.hand;
    this.drawn = this.origin.drawn === null ? null : current.drawn;
    this.drawSlot = position.drawSlot;
    for (const event of this.events.slice(2)) if (event.tehai_seat !== undefined) {
      delete event.tehai; delete event.tehai_seat; delete event.tehai_drawn; delete event.completion;
    }
  }

  /** Take back the pending draw: it goes with what began its turn (the acceptance of a riichi discard) and the
   *  viewer's declaration on it. An indicator recorded after the last discard stays. */
  dropDraw(): void {
    const draw = this.origin.drawn!.ref.at;
    const discard = this.events.map(e => e.type).lastIndexOf('dahai', draw);
    const indicators = this.events.slice(discard + 1, draw).filter(e => e.type === 'dora');
    this.events.splice(discard + 1, this.events.length, ...indicators);
    this.drawn = null;
  }

  /** Set a named pending draw aside into the draw slot before a discard typed into the viewer's river: the turn's
   *  draw becomes unknown and stands in for the cut, so the hand stays as shown. */
  setDrawAside(): void {
    const draw = this.origin.drawn;
    if (draw === null || this.drawn === null || this.drawn === EMPTY) return;
    this.drawSlot = this.drawn;
    writeTile(this.events, this.position.seat, draw.ref, HIDDEN);
    this.facts.delete(sourceKey(draw.ref));
    this.drawn = EMPTY;
  }

  finish(): Position {
    payments(this.events);
    observe(this.events, this.position.seat, this.hand, this.drawn);
    return { ...this.position, events: this.events, drawSlot: this.drawSlot };
  }

  private rename(tile: Held, pai: string) {
    if (!tile.unknown) writeTile(this.events, this.position.seat, tile.ref, sourceTile(pai));
    this.facts.set(sourceKey(tile.ref), pai);
    tile.pai = pai;
  }

  handTile(index: number, pai: string, size: number) {
    const before = this.hand[index];
    const held = this.origin.held.filter(tile => tile !== this.origin.drawn && tile.pai === before);
    const source = held.find(tile => !tile.unknown) ?? held[0];
    if (source) this.rename(source, pai);
    this.hand[index] = pai;
    if (pai === EMPTY && this.hand.length > size) this.hand.splice(index, 1);
  }

  nameDraw(pai: string) {
    const own = inventory(this.events, this.position.seat);
    writeTile(this.events, this.position.seat, own.drawn!.ref, sourceTile(pai));
    this.drawn = pai;
  }

  /** Change only the sources that paid for this event. The prefix bounds what can be spent. */
  spend(at: number, event: MjaiEvent) {
    const before = this.events[at];
    if (event.actor === this.position.seat && spentTiles(event).length) {
      const own = inventory(this.events.slice(0, at), this.position.seat, this.facts);
      const available = [...own.held];
      let retainedDraw = own.drawn;
      const refs = before === undefined ? [] : this.origin.spent.get(at) ?? [];
      const cut = event.type === 'dahai';
      const previousTiles = before === undefined ? [] : spentTiles(before);
      const fresh = previousTiles.length === 0;
      const replacementsFromHand: string[] = [];
      const standIn = fresh && cut && !event.tsumogiri && canStandIn(own.drawn);
      const consume = (pai: string) => {
        if (!takeFrom(this.hand, pai)) takeFrom(this.hand, EMPTY);
      };
      // An unsourceable hand cut left an extra tile. Changing to a drawn cut spends that retained draw.
      if (!fresh && cut && event.tsumogiri && !before.tsumogiri && own.drawn
        && this.hand.length > this.origin.held.length - Number(this.origin.drawn !== null)) takeFrom(this.hand, own.drawn.pai);
      for (const [index, pai] of spentTiles(event).entries()) {
        const candidates = available.filter(tile => !cut || tile !== own.drawn);
        const ref = refs[index];
        const previous = ref && available.find(tile => sourceKey(tile.ref) === sourceKey(ref));
        const matching = candidates.find(tile => tile.pai === pai && !tile.unknown) ?? candidates.find(tile => tile.pai === pai);
        const unknown = [...candidates].reverse().find(tile => tile.unknown);
        const chosen = (cut && event.tsumogiri) || (event.type === 'kita' && own.drawn?.pai === pai) ? own.drawn
          : previous && candidates.includes(previous) ? previous
          : matching ?? unknown ?? (standIn || !fresh ? candidates[candidates.length - 1] : undefined);
        if (chosen) {
          if (standIn) this.rename(own.drawn!, chosen.pai);
          if (!fresh && chosen !== previous) {
            // Moving a spend releases its old source to carry the tile from the new one.
            const wasHeld = this.heldSources.delete(sourceKey(chosen.ref));
            if (previous) {
              this.rename(previous, chosen.pai);
              if (wasHeld) this.heldSources.add(sourceKey(previous.ref));
            } else if (wasHeld && !cut) consume(chosen.pai);
          } else if (!fresh && !cut && previousTiles[index] !== pai) {
            if (chosen.unknown) {
              this.hand.push(previousTiles[index]);
              replacementsFromHand.push(pai);
            } else {
              const partner = available.find(tile => tile.pai === pai && this.heldSources.has(sourceKey(tile.ref)));
              const slot = this.hand.indexOf(pai);
              if (partner && slot >= 0) {
                this.hand[slot] = chosen.pai;
                this.rename(partner, chosen.pai);
              }
            }
          }
          this.rename(chosen, pai);
          available.splice(available.indexOf(chosen), 1);
        }
        if (fresh) {
          if (chosen && (chosen === own.drawn || standIn)) retainedDraw = null;
          else consume(pai);
        }
      }
      // A replacement can use a tile another unnamed source in this meld has just returned.
      replacementsFromHand.forEach(consume);
      if (fresh) {
        if (retainedDraw) this.hand.push(unnamed(retainedDraw.pai) ? EMPTY : retainedDraw.pai);
        this.drawn = null;
      }
    }
    this.events[at] = event;
  }
}
