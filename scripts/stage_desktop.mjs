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
// Stage the application in an empty Electron resources directory. CMake installs
// the native libraries and their Python bindings for the target platform.
import { execFileSync } from 'node:child_process';
import { copyFileSync, cpSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { checkout } from '../miai/riichi/local/viewer.mjs';

const [version, resources] = process.argv.slice(2);
const app = join(resources, 'app');
mkdirSync(app);
const { name, productName, type, main } = JSON.parse(readFileSync(join(checkout, 'package.json'), 'utf8'));
writeFileSync(join(app, 'package.json'), JSON.stringify({ name, productName, type, version, main }, null, 2) + '\n');
copyFileSync(join(checkout, 'scripts/updates.pem'), join(resources, 'updates.pem'));

// Only tracked runtime sources and data travel with the built page. The page
// contract is generated at development time. Its generators stay in the checkout.
const paths = [
  'runtime.lock', 'viewer.revision', 'miai/__init__.py', 'miai/broker.toml', 'miai/deploy.toml',
  'miai/requests/*.py', 'miai/server/*.py', 'miai/riichi/*.py', 'riichi_runtime/*.py',
  'miai/riichi/local/*.mjs', 'miai/riichi/local/*.cjs', 'miai/riichi/local/about.json', 'miai/riichi/local/failure.html',
  'miai/riichi/contract.json', 'miai/riichi/worker/warmup*.json',
  'riichi_runtime/*.npz', 'riichi_runtime/mahjax/LICENSE', 'riichi_runtime/mahjax/NOTICE',
  'riichi_runtime/mahjax/source_manifest.json',
  ':(exclude)**/tests/**', ':(exclude)miai/riichi/frontend/**',
  ':(exclude)miai/server/contract.py', ':(exclude)miai/server/contract_ts.py',
];
const files = execFileSync('git', ['ls-files', '-z', '--', ...paths], { cwd: checkout, encoding: 'utf8' });
for (const file of files.split('\0').filter(Boolean)) {
  const dest = join(app, file);
  mkdirSync(dirname(dest), { recursive: true });
  copyFileSync(join(checkout, file), dest);
}
const failure = 'miai/riichi/local/dist';
mkdirSync(join(app, failure));
for (const file of ['failure.cjs', 'failure.css']) {
  copyFileSync(join(checkout, failure, file), join(app, failure, file));
}
const dist = 'miai/riichi/frontend/dist';
cpSync(join(checkout, dist), join(app, dist), { recursive: true });
