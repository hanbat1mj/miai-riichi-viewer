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
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { format } from 'node:util';

function header(version) {
  return `${new Date().toISOString()} Miai ${version} ${process.platform} ${process.arch}\n`;
}

// Capture the service's error stream even when the disk itself is failing.
// A normal launch never overwrites the last crash.
export function desktopLog(directory, version) {
  const started = header(version);
  const errors = [];
  return {
    append(text) {
      errors.push(text);
    },
    crash(error) {
      const text = `${started}${errors.join('')}\n${new Date().toISOString()}\n${format(error)}`;
      console.error(text);
      try {
        mkdirSync(directory, { recursive: true });
        writeFileSync(join(directory, 'last-crash.log'), text, { mode: 0o600 });
      } catch (writeError) {
        console.error(writeError);
        return text + '\n' + format(writeError);
      }
      return text;
    },
  };
}

export function updateFailure(directory, version, stage, error) {
  console.error(stage, error);
  try {
    mkdirSync(directory, { recursive: true });
    writeFileSync(join(directory, 'last-update-error.log'),
      `${header(version)}${stage}\n${format(error)}\n`, { mode: 0o600 });
    return true;
  } catch (writeError) {
    console.error(writeError);
    return false;
  }
}
