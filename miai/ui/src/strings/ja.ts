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

const day = (date: Date): string => `${date.getUTCFullYear()}年${date.getUTCMonth() + 1}月${date.getUTCDate()}日`;

export const ja: ChromeStrings = {
  ...uiLabels['ja'],
  changelog: '更新履歴',
  serviceStatus: 'サービス状況',
  reportProblem: '問題を報告',
  privacy: 'プライバシーポリシー',
  api: '評価用 API',
  home: 'すべてのゲーム',
  builtBy: '制作',
  jointWith: '{name} との共同プロジェクト',
  sort: '整列',
  sortOffHint: '整列をオフにすると、カードをドラッグして並べ替えられます',
  errorRoomNotFound: 'この部屋は期限切れか、もう利用できません。',
  errorInvalidToken: 'この部屋でのあなたの席は無効になりました。',
  errorPageOutdated: 'このページは古くなっています。再読み込みすると卓に戻れます。',
  errorNotAuthorized: 'あなたはこの部屋の席に着いていません。',
  errorRoomNotInvitable: 'この部屋には友達を招待できる席がありません。',
  errorSeatTaken: '招待席はすでに埋まっています。',
  errorRoundNotFinished: 'この配りはまだ終わっていません。',
  errorHandNotFound: 'この配りのリプレイは見つかりません。',
  errorLinkUnrecognized: '天鳳・雀魂の牌譜リンク、または一番街の牌譜IDではありません。',
  errorLogNotFound: 'このリンクの牌譜は見つかりません。',
  errorLogFetchFailed: 'この牌譜を読み込めませんでした~ tenhou.net/6 形式の牌譜をお使いください~',
  errorLogFetchBusy: 'いま読み込み中のリンクが多すぎます~ 数秒後にもう一度お試しいただくか、tenhou.net/6 形式の牌譜をお使いください~',
  errorLogFetchQuota: '雀魂の牌譜の読み込み回数が一時的に上限に達しました~ 天鳳のリンクか tenhou.net/6 形式の牌譜をお使いください~',
  errorLogFetchResting: 'いまは雀魂から牌譜を受け取れません~ しばらくしてからもう一度お試しください~',
  errorLogUnreadable: 'この牌譜は記録の形式に誤りがあるようです qwq 読み込めませんでした',
  errorLogTooLong: 'この牌譜は長すぎるため解析できません。短い牌譜を選んでください。',
  errorLogUnsupported: '検討のルールに合わない牌譜です。別の牌譜を選んでください。',
  errorReviewModeMismatch: '牌譜の人数に合うモードを選んでください。',
  errorLogNoRedFives: '赤ドラなしの牌譜には対応していません。赤ドラありの牌譜を選んでください。',
  errorLogNegativeScores: '持ち点がマイナスで始まる局は検討できません。',
  errorLogKuikae: '牌譜に喰い替えがあるため、検討できません。',
  errorLogOutsideOurRules: '対応するルールで認められない行動があり、検討できません。',
  errorLogMissingInformation: 'この席の検討に必要な情報が牌譜に不足しています。',
  errorLogHandNotRebuilt: '牌譜からこの局の手順または結果を復元できません。',
  errorLogAmbiguousRecord: 'どの捨て牌を鳴いたか、牌譜から特定できません。',
  errorReviewNotFound: 'この検討はもう見られません。ホームからもう一度依頼してください。',
  errorReviewQueueFull: '検討待ちの牌譜が多すぎます。数分後にもう一度お試しください。',
  errorReviewLimit: '本日の検討回数の上限に達しました。また明日お試しください。',
  errorReviewFailed: 'この検討を完了できませんでした。',
  errorHumanCheckFailed: '認証の読み込みに失敗しました。もう一度お試しください。',
  errorTablesFull: 'すべての卓が使用中です。数分後にもう一度お試しください。',
  errorSeatLimit: 'ご利用のネットワークではすでに Miai が 6 人対局中です。対局が終わってからもう一度お試しください~',
  errorBranchUnavailable: 'この時点からは続けられません。別の時点でお試しください。',
  errorGameNotFinished: 'この対局はまだ終わっていません。',
  errorReportLimit: '本日の報告は上限に達しました。ありがとうございました。',
  errorInvalidRequest: 'このリクエストは無効です。入力内容を確かめてもう一度お試しください。',
  errorServiceUnavailable: 'ただいま利用できません。少し待ってからもう一度お試しください。',
  errorInternalError: 'こちら側で問題が起きました。少し待ってからもう一度お試しください。',
  errorDispatchNotFound: 'この部屋への派遣はもう見つかりません。もう一度派遣してください。',
  errorEvaluationNotFound: 'この名前の評価はありません。',
  errorMoveStale: 'その手が届く前に卓が進みました。もう一度選んでください。',
  errorNotYourTurn: 'まだあなたの番ではありません。',
  errorMoveIllegal: 'その手はここでは出せません。別の手を選んでください。',
  errorHandOver: 'この局は終わりました。',
  errorTableWaiting: '卓がまだ進行中です。少し待ってからもう一度お試しください。',
  errorGameNotStarted: 'ゲームはまだ始まっていません。',
  errorMoveFailed: 'その手を受け付けられませんでした。もう一度お試しください。',
  errorBadRoomCode: 'ルームコードは英数字6文字です。',
  panelUnavailable: 'この部分を表示できませんでした。',
  errorPageRender: 'ページを表示できませんでした。',
  reloadPage: 'ページを再読み込み',
  errorNetwork: 'サーバーに接続できません。接続を確認して、もう一度お試しください。',
  errorUnavailable: (status: number) => `サーバーが現在利用できません（${status}）。しばらくしてからもう一度お試しください。`,
  errorRefused: (detail: string) => `リクエストが拒否されました：${detail}`,
  botSeat: (name, where) => `${name}「${where}」`,
  showOriginal: '原文を表示',
  showTranslation: '翻訳を表示',
  machineTranslated: 'このページは自動翻訳です',
  lastUpdate: date => `最終更新：${day(date)}`,
  createdAndUpdated: (created, updated) => `作成：${day(created)}、最終更新：${day(updated)}`,
};
