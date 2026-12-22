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

export const zhHans: ChromeStrings = {
  ...uiLabels['zh-Hans'],
  changelog: '更新日志',
  serviceStatus: '服务状态',
  reportProblem: '报告问题',
  privacy: '隐私政策',
  api: '评测 API',
  home: '全部游戏',
  builtBy: '制作',
  jointWith: '与 {name} 的合作项目',
  sort: '排序',
  sortOffHint: '关闭排序后可拖动牌来调整顺序',
  errorRoomNotFound: '这个房间已过期或不再可用。',
  errorInvalidToken: '你在这个房间的座位已失效。',
  errorPageOutdated: '页面已过期，刷新后可回到牌桌。',
  errorNotAuthorized: '你不在这个房间的座位上。',
  errorRoomNotInvitable: '这个房间没有可邀请好友的座位。',
  errorSeatTaken: '邀请座位已经有人了。',
  errorRoundNotFinished: '这一副还没有打完。',
  errorHandNotFound: '这副牌的回放已不可用。',
  errorLinkUnrecognized: '这不是天凤或雀魂的牌谱链接，也不是一番街牌谱 ID。',
  errorLogNotFound: '找不到这个链接的牌谱。',
  errorLogFetchFailed: '这份牌谱读取失败了~ 请改用 tenhou.net/6 格式牌谱~',
  errorLogFetchBusy: '现在读取的链接太多了~ 请过几秒再试，或改用 tenhou.net/6 格式牌谱~',
  errorLogFetchQuota: '雀魂牌谱的读取次数暂时用完了~ 请改用天凤链接或 tenhou.net/6 格式牌谱~',
  errorLogFetchResting: '雀魂暂时不提供牌谱~ 请过一会儿再试~',
  errorLogUnreadable: '这个牌谱记录似乎格式有误 qwq，无法读取',
  errorLogTooLong: '这个牌谱过长，无法分析。请选择较短的牌谱。',
  errorLogUnsupported: '牌谱不符合分析规则，请换一份。',
  errorReviewModeMismatch: '请选择与牌谱人数相符的模式。',
  errorLogNoRedFives: '这局无赤牌，请使用有赤牌的牌谱。',
  errorLogNegativeScores: '本局有人起始负分，无法分析。',
  errorLogKuikae: '牌谱中有食替，无法分析。',
  errorLogOutsideOurRules: '牌谱中的行牌不符合支持的规则，无法分析。',
  errorLogMissingInformation: '牌谱缺少分析此座位所需的信息。',
  errorLogHandNotRebuilt: '无法从牌谱还原本局行牌或结果。',
  errorLogAmbiguousRecord: '牌谱未注明副露取自哪次舍牌。',
  errorReviewNotFound: '这份分析已不可用，请回到首页重新提交。',
  errorReviewQueueFull: '等待分析的牌谱太多了，请过几分钟再试。',
  errorReviewLimit: '今天的分析次数用完了，明天再来吧~',
  errorReviewFailed: '这份分析未能完成。',
  errorHumanCheckFailed: '验证码拉取失败，请再试一次。',
  errorTablesFull: '牌桌都满了，请过几分钟再来。',
  errorSeatLimit: '你所在的网络已有 6 位 Miai 在打，等一局结束再来~',
  errorBranchUnavailable: '无法从这一步接着打，换一步试试。',
  errorGameNotFinished: '这一场还没有打完。',
  errorReportLimit: '今天的反馈够多了，谢谢~',
  errorInvalidRequest: '这个请求无效，请检查输入后再试。',
  errorServiceUnavailable: '暂时用不了，请稍后再试。',
  errorInternalError: '我们这边出了点问题，请稍后再试。',
  errorDispatchNotFound: '这次派遣已经找不到了，请再派遣一次。',
  errorEvaluationNotFound: '没有这个名字的评估。',
  errorMoveStale: '这一步送到之前牌桌已经往下走了，请重新选择。',
  errorNotYourTurn: '还没轮到你。',
  errorMoveIllegal: '这里不能这样出，请换一个。',
  errorHandOver: '这一局已经结束了。',
  errorTableWaiting: '牌桌还在进行中，请稍后再试。',
  errorGameNotStarted: '游戏还没有开始。',
  errorMoveFailed: '这一步没能执行，请再试一次。',
  errorBadRoomCode: '房间号是 6 位字母或数字。',
  panelUnavailable: '这一部分无法显示。',
  errorPageRender: '页面无法显示。',
  reloadPage: '重新加载页面',
  errorNetwork: '无法连接服务器，请检查网络后重试。',
  errorUnavailable: (status: number) => `服务器暂时不可用（${status}），请稍后再试。`,
  errorRefused: (detail: string) => `请求被拒绝：${detail}`,
  botSeat: (name, where) => `${name}「${where}」`,
  showOriginal: '显示原文',
  showTranslation: '显示译文',
  machineTranslated: '本文为自动翻译',
  lastUpdate: date => `最后更新：${day(date)}`,
  createdAndUpdated: (created, updated) => `创建于 ${day(created)}，最后更新 ${day(updated)}`,
};
