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
/** The public web edition (`vite build --mode web`): the page is static and its server, found at `API_ORIGIN`, is
 * elsewhere. Unlike the author's own site it lists no service of theirs, and says whose work it is built on. */
export const WEB = import.meta.env.MODE === 'web';
export const ORIGINAL = { name: 'Miai Mahjong', href: 'https://riichi.miai.moe/' };
export const SOURCE = 'https://github.com/hanbat1mj/miai-riichi-viewer/tree/web';
export const ISSUES = 'https://github.com/hanbat1mj/miai-riichi-viewer/issues';
