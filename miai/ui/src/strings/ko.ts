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

const day = (date: Date): string => `${date.getUTCFullYear()}년 ${date.getUTCMonth() + 1}월 ${date.getUTCDate()}일`;

export const ko: ChromeStrings = {
  ...uiLabels['ko'],
  changelog: '업데이트 내역',
  serviceStatus: '서비스 상태',
  reportProblem: '문제 신고',
  privacy: '개인정보 처리방침',
  api: '평가 API',
  home: '모든 게임',
  builtBy: '제작',
  jointWith: '{name} 공동 프로젝트',
  sort: '정렬',
  sortOffHint: '정렬을 끄면 카드를 드래그해서 배치할 수 있습니다',
  panelUnavailable: '이 부분을 표시할 수 없습니다.',
  errorPageRender: '페이지를 표시할 수 없습니다.',
  reloadPage: '새로고침',
  errorRoomNotFound: '만료되었거나 더 이상 없는 방입니다.',
  errorInvalidToken: '이 방의 자리가 더 이상 유효하지 않습니다.',
  errorPageOutdated: '페이지가 오래되었습니다. 새로고침하면 테이블로 돌아갑니다.',
  errorNotAuthorized: '이 방에 앉아 있지 않습니다.',
  errorRoomNotInvitable: '이 방에는 친구를 초대할 자리가 없습니다.',
  errorSeatTaken: '초대석에 이미 다른 사람이 앉았습니다.',
  errorRoundNotFinished: '아직 끝나지 않은 국입니다.',
  errorHandNotFound: '이 국은 다시 볼 수 없습니다.',
  errorLinkUnrecognized: '텐호, 작혼, 마작일번가 패보 링크가 아닙니다.',
  errorLogNotFound: '이 링크에 해당하는 패보가 없습니다.',
  errorLogFetchFailed: '패보를 읽지 못했습니다~ tenhou.net/6 형식 패보로 시도해 주세요~',
  errorLogFetchBusy: '지금 읽는 링크가 너무 많습니다~ 잠시 후 다시 시도하거나 tenhou.net/6 형식 패보를 붙여 넣어 주세요~',
  errorLogFetchQuota: '작혼 패보 읽기 한도를 다 썼습니다~ 텐호 링크나 tenhou.net/6 형식 패보로 시도해 주세요~',
  errorLogFetchResting: '지금은 작혼에서 패보를 받을 수 없습니다~ 잠시 뒤에 다시 시도해 주세요~',
  errorLogUnreadable: '패보 형식이 잘못된 것 같습니다 qwq 읽을 수 없습니다',
  errorLogTooLong: '패보가 너무 길어 분석할 수 없습니다. 더 짧은 패보를 선택해 주세요.',
  errorLogUnsupported: '복기 룰에 맞지 않는 패보입니다. 다른 패보를 고르세요.',
  errorReviewModeMismatch: '패보 인원수에 맞는 모드를 선택해 주세요.',
  errorLogNoRedFives: '아카도라가 없는 패보입니다. 아카도라가 있는 패보를 사용해 주세요.',
  errorLogNegativeScores: '마이너스 점수로 시작하는 국은 복기할 수 없습니다.',
  errorLogKuikae: '패보에 쿠이카에가 있어 복기할 수 없습니다.',
  errorLogOutsideOurRules: '지원하지 않는 규칙의 행동이 기록되어 있습니다.',
  errorLogMissingInformation: '이 자리를 복기하는 데 필요한 정보가 패보에 없습니다.',
  errorLogHandNotRebuilt: '패보에서 이 국의 진행이나 결과를 읽을 수 없습니다.',
  errorLogAmbiguousRecord: '어느 버림패를 울었는지 패보에 나와 있지 않습니다.',
  errorReviewNotFound: '더 이상 볼 수 없는 복기입니다. 홈에서 다시 요청해 주세요.',
  errorReviewQueueFull: '대기 중인 복기가 너무 많습니다. 몇 분 뒤 다시 시도해 주세요.',
  errorReviewLimit: '오늘 복기 한도에 도달했습니다. 내일 다시 이용해 주세요.',
  errorReviewFailed: '복기를 완료하지 못했습니다.',
  errorHumanCheckFailed: '캡차를 불러오지 못했습니다. 다시 시도해 주세요.',
  errorTablesFull: '모든 테이블이 사용 중입니다. 몇 분 뒤 다시 시도해 주세요.',
  errorSeatLimit: '이 네트워크에서 이미 Miai 6자리가 대국 중입니다. 대국이 끝나면 다시 시도해 주세요.',
  errorBranchUnavailable: '이 시점부터는 이어갈 수 없습니다. 다른 시점을 선택해 주세요.',
  errorGameNotFinished: '아직 끝나지 않은 대국입니다.',
  errorReportLimit: '오늘 신고 한도에 도달했습니다. 감사합니다.',
  errorInvalidRequest: '잘못된 요청입니다. 입력한 내용을 확인하고 다시 시도해 주세요.',
  errorServiceUnavailable: '지금은 이용할 수 없습니다. 잠시 후 다시 시도해 주세요.',
  errorInternalError: '서버에 문제가 생겼습니다. 잠시 후 다시 시도해 주세요.',
  errorDispatchNotFound: '이 방 요청은 더 이상 없습니다. Miai를 다시 보내 주세요.',
  errorEvaluationNotFound: '이 이름의 평가가 없습니다.',
  errorMoveStale: '선택이 전달되기 전에 진행되었습니다. 다시 선택해 주세요.',
  errorNotYourTurn: '아직 차례가 아닙니다.',
  errorMoveIllegal: '여기서는 할 수 없는 수입니다. 다른 수를 선택해 주세요.',
  errorHandOver: '이 국은 끝났습니다.',
  errorTableWaiting: '아직 진행 중입니다. 잠시 후 다시 시도해 주세요.',
  errorGameNotStarted: '아직 대국이 시작되지 않았습니다.',
  errorMoveFailed: '처리하지 못했습니다. 다시 시도해 주세요.',
  errorBadRoomCode: '방 코드는 영문자나 숫자 6자리입니다.',
  errorNetwork: '서버에 연결할 수 없습니다. 연결 상태를 확인하고 다시 시도해 주세요.',
  errorUnavailable: (status: number) => `지금은 서버를 이용할 수 없습니다(${status}). 잠시 후 다시 시도해 주세요.`,
  errorRefused: (detail: string) => `요청이 거부되었습니다: ${detail}`,
  botSeat: (name, where) => `${name} [${where}]`,
  showOriginal: '원문 보기',
  showTranslation: '번역 보기',
  machineTranslated: '기계 번역된 페이지입니다',
  lastUpdate: date => `최종 업데이트: ${day(date)}`,
  createdAndUpdated: (created, updated) => `작성: ${day(created)} · 최종 업데이트: ${day(updated)}`,
};
