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
/** The phone screens' own words, in every language; the rest is the room's (`i18n`). */
export const phoneStrings = {
  en: {
    title: 'Mahjong review',
    link: 'Game log link', paste: 'Paste', pasteBlocked: 'Press and hold the box to paste.',
    sites: 'Mahjong Soul · Tenhou · Riichi City',
    seat: 'My seat', goal: 'Goal', close: 'Close', more: 'More',
    screens: 'Review screens', summary: 'Summary', scene: 'Table', hands: 'Hands',
    points: (n: string) => `${n} points`,
    worst: 'Costliest moves', first: 'Go to the first blunder', start: 'Go to the first move',
    cut: (tile: string) => `Cut ${tile}`, miai: (action: string) => `Miai: ${action}`,
    dealtInTo: (name: string) => `Dealt into ${name}`,
    same: 'Same as Miai', pick: 'Miai’s pick', best: 'Best',
    ranking: 'Ranking', dealIn: 'Deal-in', win: 'Win',
    noChoice: 'Nothing to choose here.',
    prevBad: 'Prev. blunder', nextBad: 'Next blunder', prev: 'Back one move', next: 'On one move',
    otherModel: 'Another model', openHands: 'Show other hands', hideHands: 'Hide other hands',
    edit: 'Edit this position', simulate: 'Miai plays on from here', original: 'Back to the original review',
    analyse: 'Analyse', theirHands: 'Other hands',
  },
  ko: {
    title: '마작 복기',
    link: '패보 링크', paste: '붙여넣기', pasteBlocked: '입력 칸을 길게 눌러 붙여넣으세요.',
    sites: '작혼 · 텐호 · 마작일번가',
    seat: '내 자리', goal: '목표', close: '닫기', more: '더 보기',
    screens: '복기 화면', summary: '요약', scene: '장면', hands: '국별',
    points: (n: string) => `${n}점`,
    worst: '크게 손해 본 장면', first: '첫 실수부터 보기', start: '처음부터 보기',
    cut: (tile: string) => `${tile} 버림`, miai: (action: string) => `Miai는 ${action}`,
    dealtInTo: (name: string) => `${name}에게 방총`,
    same: 'Miai와 같음', pick: 'Miai 추천', best: '최선',
    ranking: '추천 순위', dealIn: '방총률', win: '화료율',
    noChoice: '고를 것이 없는 장면입니다.',
    prevBad: '이전 실수', nextBad: '다음 실수', prev: '이전 수', next: '다음 수',
    otherModel: '다른 모델로 보기', openHands: '상대 손패 공개', hideHands: '상대 손패 숨기기',
    edit: '이 국면 편집', simulate: '여기서부터 Miai가 치기', original: '원래 복기로',
    analyse: '분석하기', theirHands: '상대 손패',
  },
  'zh-Hans': {
    title: '麻将复盘',
    link: '牌谱链接', paste: '粘贴', pasteBlocked: '请长按输入框粘贴。',
    sites: '雀魂 · 天凤 · 麻雀一番街',
    seat: '我的座位', goal: '目标', close: '关闭', more: '更多',
    screens: '复盘画面', summary: '总结', scene: '牌桌', hands: '各局',
    points: (n: string) => `${n} 点`,
    worst: '损失最大的几手', first: '从第一个失误看起', start: '从头看起',
    cut: (tile: string) => `打${tile}`, miai: (action: string) => `Miai：${action}`,
    dealtInTo: (name: string) => `放铳给${name}`,
    same: '与 Miai 相同', pick: 'Miai 推荐', best: '最佳',
    ranking: '推荐顺序', dealIn: '放铳率', win: '和牌率',
    noChoice: '这一手没有选择。',
    prevBad: '上个失误', nextBad: '下个失误', prev: '上一手', next: '下一手',
    otherModel: '换个模型看', openHands: '显示他家手牌', hideHands: '隐藏他家手牌',
    edit: '编辑此局面', simulate: '由 Miai 从这里打下去', original: '回到原复盘',
    analyse: '分析', theirHands: '他家手牌',
  },
  'zh-Hant': {
    title: '麻將檢討',
    link: '牌譜連結', paste: '貼上', pasteBlocked: '請長按輸入框貼上。',
    sites: '雀魂 · 天鳳 · 麻雀一番街',
    seat: '我的座位', goal: '目標', close: '關閉', more: '更多',
    screens: '檢討畫面', summary: '總結', scene: '牌桌', hands: '各局',
    points: (n: string) => `${n} 點`,
    worst: '損失最大的幾手', first: '從第一個失誤看起', start: '從頭看起',
    cut: (tile: string) => `打${tile}`, miai: (action: string) => `Miai：${action}`,
    dealtInTo: (name: string) => `放銃給${name}`,
    same: '與 Miai 相同', pick: 'Miai 推薦', best: '最佳',
    ranking: '推薦順序', dealIn: '放銃率', win: '和牌率',
    noChoice: '這一手沒有選擇。',
    prevBad: '上個失誤', nextBad: '下個失誤', prev: '上一手', next: '下一手',
    otherModel: '換個模型看', openHands: '顯示他家手牌', hideHands: '隱藏他家手牌',
    edit: '編輯此局面', simulate: '由 Miai 從這裡打下去', original: '回到原檢討',
    analyse: '分析', theirHands: '他家手牌',
  },
  ja: {
    title: '麻雀検討',
    link: '牌譜リンク', paste: '貼り付け', pasteBlocked: '入力欄を長押しして貼り付けてください。',
    sites: '雀魂 · 天鳳 · 麻雀一番街',
    seat: '自分の席', goal: '目標', close: '閉じる', more: 'その他',
    screens: '検討画面', summary: '要約', scene: '場面', hands: '局別',
    points: (n: string) => `${n}点`,
    worst: '損の大きかった場面', first: '最初のミスから見る', start: '最初から見る',
    cut: (tile: string) => `打${tile}`, miai: (action: string) => `Miaiは${action}`,
    dealtInTo: (name: string) => `${name}に放銃`,
    same: 'Miaiと同じ', pick: 'Miaiの推奨', best: '最善',
    ranking: '推奨順', dealIn: '放銃率', win: '和了率',
    noChoice: '選択のない場面です。',
    prevBad: '前のミス', nextBad: '次のミス', prev: '一手戻る', next: '一手進む',
    otherModel: '別のモデルで見る', openHands: '他家の手牌を見る', hideHands: '他家の手牌を隠す',
    edit: 'この局面を編集', simulate: 'ここから Miai が打つ', original: '元の検討へ',
    analyse: '検討する', theirHands: '他家の手牌',
  },
};
export type PhoneStrings = typeof phoneStrings['en'];
