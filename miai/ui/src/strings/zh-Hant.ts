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
import { uiLabels } from '../labels.js';
import type { ChromeStrings } from './en.js';

const day = (date: Date): string => `${date.getUTCFullYear()} 年 ${date.getUTCMonth() + 1} 月 ${date.getUTCDate()} 日`;

export const zhHant: ChromeStrings = {
  ...uiLabels['zh-Hant'],
  changelog: '更新日誌',
  serviceStatus: '服務狀態',
  reportProblem: '回報問題',
  privacy: '隱私政策',
  api: '評測 API',
  home: '全部遊戲',
  builtBy: '製作',
  jointWith: '與 {name} 的合作專案',
  sort: '排序',
  sortOffHint: '關閉排序後可拖曳牌來調整順序',
  errorRoomNotFound: '這個房間已過期或不再可用。',
  errorInvalidToken: '你在這個房間的座位已失效。',
  errorPageOutdated: '頁面已過期，重新整理後可回到牌桌。',
  errorNotAuthorized: '你不在這個房間的座位上。',
  errorRoomNotInvitable: '這個房間沒有可邀請好友的座位。',
  errorSeatTaken: '邀請座位已經有人了。',
  errorRoundNotFinished: '這一副還沒有打完。',
  errorHandNotFound: '這副牌的回放已不可用。',
  errorLinkUnrecognized: '這不是天鳳或雀魂的牌譜連結，也不是一番街牌譜 ID。',
  errorLogNotFound: '找不到這個連結的牌譜。',
  errorLogFetchFailed: '這份牌譜讀取失敗了~ 請改用 tenhou.net/6 格式牌譜~',
  errorLogFetchBusy: '現在讀取的連結太多了~ 請過幾秒再試，或改用 tenhou.net/6 格式牌譜~',
  errorLogFetchQuota: '雀魂牌譜的讀取次數暫時用完了~ 請改用天鳳連結或 tenhou.net/6 格式牌譜~',
  errorLogFetchResting: '雀魂暫時不提供牌譜~ 請過一會兒再試~',
  errorLogUnreadable: '這個牌譜記錄似乎格式有誤 qwq，無法讀取',
  errorLogTooLong: '這個牌譜過長，無法分析。請選擇較短的牌譜。',
  errorLogUnsupported: '牌譜不符合分析規則，請換一份。',
  errorReviewModeMismatch: '請選擇與牌譜人數相符的模式。',
  errorLogNoRedFives: '這局無赤牌，請使用有赤牌的牌譜。',
  errorLogNegativeScores: '本局有人起始負分，無法分析。',
  errorLogKuikae: '牌譜中有食替，無法分析。',
  errorLogOutsideOurRules: '牌譜中的行牌不符合支援的規則，無法分析。',
  errorLogMissingInformation: '牌譜缺少分析此座位所需的資訊。',
  errorLogHandNotRebuilt: '無法從牌譜還原本局行牌或結果。',
  errorLogAmbiguousRecord: '牌譜未註明副露取自哪次捨牌。',
  errorReviewNotFound: '這份分析已不可用，請回到首頁重新提交。',
  errorReviewQueueFull: '等待分析的牌譜太多了，請過幾分鐘再試。',
  errorReviewLimit: '今天的分析次數用完了，明天再來吧~',
  errorReviewFailed: '這份分析未能完成。',
  errorHumanCheckFailed: '驗證碼拉取失敗，請再試一次。',
  errorTablesFull: '牌桌都滿了，請過幾分鐘再來。',
  errorSeatLimit: '你所在的網路已有 6 位 Miai 在打，等一局結束再來~',
  errorBranchUnavailable: '無法從這一步接著打，換一步試試。',
  errorGameNotFinished: '這一場還沒有打完。',
  errorReportLimit: '今天的回報夠多了，謝謝~',
  errorInvalidRequest: '這個請求無效，請檢查輸入後再試。',
  errorServiceUnavailable: '暫時用不了，請稍後再試。',
  errorInternalError: '我們這邊出了點問題，請稍後再試。',
  errorDispatchNotFound: '這次派遣已經找不到了，請再派遣一次。',
  errorEvaluationNotFound: '沒有這個名字的評估。',
  errorMoveStale: '這一步送到之前牌桌已經往下走了，請重新選擇。',
  errorNotYourTurn: '還沒輪到你。',
  errorMoveIllegal: '這裡不能這樣出，請換一個。',
  errorHandOver: '這一局已經結束了。',
  errorTableWaiting: '牌桌還在進行中，請稍後再試。',
  errorGameNotStarted: '遊戲還沒有開始。',
  errorMoveFailed: '這一步沒能執行，請再試一次。',
  errorBadRoomCode: '房間代碼是 6 位字母或數字。',
  panelUnavailable: '這一部分無法顯示。',
  errorPageRender: '頁面無法顯示。',
  reloadPage: '重新載入頁面',
  errorNetwork: '無法連線至伺服器，請檢查網路後重試。',
  errorUnavailable: (status: number) => `伺服器暫時無法使用（${status}），請稍後再試。`,
  errorRefused: (detail: string) => `請求被拒絕：${detail}`,
  botSeat: (name, where) => `${name}「${where}」`,
  showOriginal: '顯示原文',
  showTranslation: '顯示譯文',
  machineTranslated: '本文為自動翻譯',
  lastUpdate: date => `最後更新：${day(date)}`,
  createdAndUpdated: (created, updated) => `建立於 ${day(created)}，最後更新 ${day(updated)}`,
};
