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
import type { Catalog } from './i18n.js';

export const uiLabels = {
  'en': {
    language: 'Language',
    themeNight: 'Switch to night colours',
    themeDay: 'Switch to day colours',
    backToHome: 'Back to home',
    connected: 'Connected to server',
    reconnecting: 'Disconnected — reconnecting…',
  },
  'ko': {
    language: '언어',
    themeNight: '야간 모드로 전환',
    themeDay: '주간 모드로 전환',
    backToHome: '홈으로',
    connected: '서버에 연결됨',
    reconnecting: '연결 끊김 — 재연결 중…',
  },
  'zh-Hans': {
    language: '语言',
    themeNight: '换成夜间配色',
    themeDay: '换成日间配色',
    backToHome: '返回首页',
    connected: '已连接服务器',
    reconnecting: '连接中断，正在重连…',
  },
  'zh-Hant': {
    language: '語言',
    themeNight: '換成夜間配色',
    themeDay: '換成日間配色',
    backToHome: '返回首頁',
    connected: '已連線至伺服器',
    reconnecting: '連線中斷，正在重新連線…',
  },
  'ja': {
    language: '言語',
    themeNight: '夜の配色に切り替える',
    themeDay: '昼の配色に切り替える',
    backToHome: 'ホームに戻る',
    connected: 'サーバーに接続中',
    reconnecting: '切断されました。再接続中…',
  },
} satisfies Catalog<Record<string, string>>;
