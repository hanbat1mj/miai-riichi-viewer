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
import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import { miaiProtocol } from '../../ui/viteProtocol';
import { miaiBuild } from '../../ui/viteBuild';
import { heldReloadBeforePaint, languageBeforePaint, themeBeforePaint } from '../../ui/vite-theme';
import { actDocsAssets } from '../../ui/viteActDocs';
import { webEdition } from './webEdition';

export default defineConfig(({ mode }) => {
  const shared = [react(), miaiProtocol('riichi'), miaiBuild('riichi'), themeBeforePaint(), languageBeforePaint(), heldReloadBeforePaint()];
  // The public web edition is static files alone: its own public folder, its own head, and headers that name its scripts.
  if (mode === 'web') {
    const site = loadEnv(mode, import.meta.dirname);
    return { plugins: [...shared, webEdition(site)], publicDir: 'public-web', build: { outDir: 'dist-web' } };
  }
  return { plugins: [...shared, actDocsAssets()], build: { outDir: 'dist' } };
});
