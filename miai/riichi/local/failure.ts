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
import { ipcRenderer } from 'electron';
import '../../ui/tokens.css';
import '../../ui/chrome.css';
import './failure.css';
import { readChosenTheme, SYSTEM_DARK } from '../../ui/src/theme';
import { initialLanguage, type Catalog } from '../../ui/src/i18n';

const en = {
  startup: 'Miai couldn’t start.',
  running: 'The local service stopped unexpectedly.',
  restart: 'Reopen Miai to try again.',
  code: (value: string) => `Exit code ${value}`,
  copy: 'Copy details', copied: 'Copied',
  manual: 'Couldn’t copy. Select and copy the text above.',
  close: 'Close',
};

const messages: Catalog<typeof en> = {
  en,
  'zh-Hans': {
    startup: 'Miai 启动失败。',
    running: '本地服务意外停止。',
    restart: '请重新打开 Miai 再试。',
    code: value => `退出码 ${value}`,
    copy: '复制错误信息', copied: '已复制',
    manual: '复制失败，请选中上方文字后手动复制。',
    close: '关闭',
  },
  'zh-Hant': {
    startup: 'Miai 啟動失敗。',
    running: '本機服務意外停止。',
    restart: '請重新開啟 Miai 再試。',
    code: value => `結束代碼 ${value}`,
    copy: '複製錯誤資訊', copied: '已複製',
    manual: '複製失敗，請選取上方文字後手動複製。',
    close: '關閉',
  },
  ja: {
    startup: 'Miai を起動できませんでした。',
    running: 'ローカルサービスが予期せず終了しました。',
    restart: 'Miai を開き直してください。',
    code: value => `終了コード ${value}`,
    copy: 'エラーをコピー', copied: 'コピーしました',
    manual: 'コピーできませんでした。上のテキストを選択してコピーしてください。',
    close: '閉じる',
  },
  ko: {
    startup: 'Miai를 시작하지 못했습니다.',
    running: '로컬 서비스가 갑자기 멈췄습니다.',
    restart: 'Miai를 다시 열어 주세요.',
    code: value => `종료 코드 ${value}`,
    copy: '오류 복사', copied: '복사했습니다',
    manual: '복사하지 못했습니다. 위 글을 선택해서 복사하세요.',
    close: '닫기',
  },
};

interface Failure {
  cookie: string;
  preferred: string[];
  phase: 'startup' | 'running';
  code: string;
  text: string;
}

ipcRenderer.once('failure:show', (_event, { cookie, preferred, phase, code, text }: Failure) => {
  const language = initialLanguage(cookie, preferred);
  const theme = readChosenTheme(cookie);
  document.documentElement.lang = language;
  if (theme === 'night' || (theme === 'system' && matchMedia(SYSTEM_DARK).matches)) {
    document.documentElement.dataset.theme = 'night';
  }
  const t = messages[language];
  document.querySelector('h1')!.textContent = t[phase];
  const status = document.querySelector('p')!;
  const hint = [t.restart, code && t.code(code)].filter(Boolean).join(' · ');
  status.textContent = hint;
  const details = document.querySelector('textarea')!;
  details.value = text;
  const copy = document.querySelector<HTMLButtonElement>('#copy')!;
  copy.textContent = t.copy;
  copy.onclick = async () => {
    try {
      await ipcRenderer.invoke('failure:copy');
      copy.textContent = t.copied;
      status.textContent = hint;
    } catch {
      details.select();
      status.textContent = t.manual;
      copy.textContent = t.copy;
    }
  };
  const close = () => ipcRenderer.send('failure:close');
  const dismiss = document.querySelector<HTMLButtonElement>('#close')!;
  dismiss.textContent = t.close;
  dismiss.onclick = close;
  window.addEventListener('keydown', event => { if (event.key === 'Escape') close(); });
  copy.focus();
});
