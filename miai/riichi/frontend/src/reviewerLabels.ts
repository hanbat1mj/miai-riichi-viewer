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
const ordinal = (n: number): string => n + (['th', 'st', 'nd', 'rd'][n % 100 > 10 && n % 100 < 14 ? 0 : n % 10] ?? 'th');

export const reviewerLabels = {
  'en': {
    place: ordinal,
    brand: 'Riichi Mahjong',
    players: 'Players',
    fourPlayer: '4P',
    threePlayer: '3P',
    library: 'Game library',
    librarySearch: 'Player name',
    libraryTime: 'Played',
    libraryFrom: 'From',
    libraryTo: 'To',
    libraryPages: 'Pages',
    libraryPrevious: 'Previous page',
    libraryNext: 'Next page',
    libraryPage: (page: number, pages: number) => `${page} / ${pages}`,
    libraryCount: (n: number) => `${n} ${n === 1 ? 'game' : 'games'}`,
    libraryEmpty: 'No games yet.',
    libraryNoMatch: 'No games match.',
    libraryReadFailed: 'Could not read the library. Check the data folder and reopen it.',
  },
  'ko': {
    place: (n: number) => `${n}위`,
    brand: '리치 마작',
    players: '인원',
    fourPlayer: '4인',
    threePlayer: '3인',
    library: '패보 보관함',
    librarySearch: '플레이어 이름',
    libraryTime: '기간',
    libraryFrom: '시작일',
    libraryTo: '종료일',
    libraryPages: '페이지',
    libraryPrevious: '이전 페이지',
    libraryNext: '다음 페이지',
    libraryPage: (page: number, pages: number) => `${page} / ${pages}`,
    libraryCount: (n: number) => `${n}판`,
    libraryEmpty: '아직 패보가 없습니다.',
    libraryNoMatch: '일치하는 패보가 없습니다.',
    libraryReadFailed: '보관함을 읽을 수 없습니다. 데이터 폴더를 확인하고 다시 열어 주세요.',
  },
  'zh-Hans': {
    place: (n: number) => `第 ${n} 名`,
    brand: '立直麻将',
    players: '人数',
    fourPlayer: '四麻',
    threePlayer: '三麻',
    library: '牌谱库',
    librarySearch: '玩家名',
    libraryTime: '时间',
    libraryFrom: '起始日期',
    libraryTo: '结束日期',
    libraryPages: '翻页',
    libraryPrevious: '上一页',
    libraryNext: '下一页',
    libraryPage: (page: number, pages: number) => `${page} / ${pages}`,
    libraryCount: (n: number) => `${n} 局`,
    libraryEmpty: '还没有牌谱。',
    libraryNoMatch: '没有符合的牌谱。',
    libraryReadFailed: '无法读取牌谱库。请检查数据文件夹后重新打开。',
  },
  'zh-Hant': {
    place: (n: number) => `第 ${n} 名`,
    brand: '立直麻將',
    players: '人數',
    fourPlayer: '四麻',
    threePlayer: '三麻',
    library: '牌譜庫',
    librarySearch: '玩家名',
    libraryTime: '時間',
    libraryFrom: '起始日期',
    libraryTo: '結束日期',
    libraryPages: '翻頁',
    libraryPrevious: '上一頁',
    libraryNext: '下一頁',
    libraryPage: (page: number, pages: number) => `${page} / ${pages}`,
    libraryCount: (n: number) => `${n} 局`,
    libraryEmpty: '還沒有牌譜。',
    libraryNoMatch: '沒有符合的牌譜。',
    libraryReadFailed: '無法讀取牌譜庫。請檢查資料夾後重新開啟。',
  },
  'ja': {
    place: (n: number) => `${n}位`,
    brand: 'リーチ麻雀',
    players: '人数',
    fourPlayer: '四麻',
    threePlayer: '三麻',
    library: '牌譜ライブラリ',
    librarySearch: 'プレイヤー名',
    libraryTime: '期間',
    libraryFrom: '開始日',
    libraryTo: '終了日',
    libraryPages: 'ページ',
    libraryPrevious: '前のページ',
    libraryNext: '次のページ',
    libraryPage: (page: number, pages: number) => `${page} / ${pages}`,
    libraryCount: (n: number) => `${n} 局`,
    libraryEmpty: 'まだ牌譜がありません。',
    libraryNoMatch: '一致する牌譜がありません。',
    libraryReadFailed: 'ライブラリを読めません。データフォルダーを確認してから開き直してください。',
  },
};
