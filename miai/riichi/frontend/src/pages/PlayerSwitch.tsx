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
import { useStrings } from '@miai/ui';
import { reviewerLabels } from '../reviewerLabels';
import type { Players } from '../board/rules';
import './player-switch.css';

/** Two labels on one track, the chosen one carried by a plate that slides under it. Each label is its own button, so
 *  a click or the keyboard picks it directly. */
export function PairSwitch<K>({ label, value, options, onChange }: {
  label: string; value: K; options: readonly [{ key: K; label: string }, { key: K; label: string }]; onChange: (key: K) => void;
}): JSX.Element {
  return (
    <div className="player-switch" role="group" aria-label={label} data-second={value === options[1].key}>
      <span className="player-switch-plate" aria-hidden="true" />
      {options.map(option => (
        <button type="button" key={String(option.key)} aria-pressed={value === option.key} onClick={() => onChange(option.key)}>
          {option.label}
        </button>
      ))}
    </div>
  );
}

/** The home's table size beside its title. */
export default function PlayerSwitch({ players, onPlayers }: { players: Players; onPlayers: (players: Players) => void }): JSX.Element {
  const t = useStrings(reviewerLabels);
  return <PairSwitch<Players> label={t.players} value={players} onChange={onPlayers}
    options={[{ key: 4, label: t.fourPlayer }, { key: 3, label: t.threePlayer }]} />;
}
