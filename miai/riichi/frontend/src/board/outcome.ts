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
/** Each hand's result as the tenhou.net/6 log states it: its wins (yaku, fu, han, points) or its draw.
 * The log writes Tenhou's Japanese terms; the names here render them in the page's language. */

/** The page's languages, as @miai/ui names them. */
type Language = 'en' | 'ko' | 'zh-Hans' | 'zh-Hant' | 'ja';

export interface Yaku {
  /** The log's own name, normalized (no spaces, ASCII digits). */
  key: string;
  /** Han, null for a yakuman, or undefined where the log names no han for it. */
  han: number | null | undefined;
}

export interface WinOutcome {
  winner: number;
  /** The seat that paid the ron; the winner's own seat for a tsumo. */
  from: number;
  deltas: number[] | null;
  yaku: Yaku[];
  fu: number | null;
  han: number | null;
  /** The limit the hand reached (満貫 … 役満), or null below mangan. */
  limit: string | null;
  /** As the log writes it: 2900, 1000-2000, or 4000 with `all` for a dealer's tsumo. */
  points: string;
  all: boolean;
}

export type HandOutcome =
  | { kind: 'win'; wins: WinOutcome[] }
  | { kind: 'draw'; reason: string; deltas: number[] };

const DRAWS: Readonly<Record<string, string>> = {
  流局: 'exhaustive', 全員聴牌: 'exhaustive', 全員不聴: 'exhaustive', 流し満貫: 'nagashi', 九種九牌: 'kyuushu',
  四風連打: 'four_winds', 四家立直: 'four_riichis', 三家和了: 'three_rons', 四槓散了: 'four_kans', 四開槓: 'four_kans',
};
// The draws whose entry carries payments.
const PAYING_DRAWS: ReadonlySet<string> = new Set(['流局', '流し満貫']);
// A point line as tenhou.net/6 logs write it: fu and han or a limit (either may be missing), then what was paid. Tenhou
// writes `1000-2000点` and `4000点∀`; its English client and other tools write `2000/1000`, `4000 ALL` and no 点.
const POINTS = /^(?:(\d+)符)?(?:(\d+)[飜翻])?(満貫|跳満|倍満|三倍満|数え役満|切り上げ満貫|役満|ダブル役満|トリプル役満)?(\d+)(?:([-/])(\d+))?(点∀|点| ?ALL)?$/;
// A separate han total some tools write after the yaku (`4翻`): no yaku of the hand.
const HAN_TOTAL = /^\d+[飜翻]$/;

function normalize(name: string): string {
  return name.replace(/[\s:：]/g, '').replace(/[０-９]/g, d => String.fromCharCode(d.charCodeAt(0) - 0xfee0));
}

function readYaku(text: string): Yaku | null {
  const yakuman = text.match(/^(.*)\(役満\)$/);
  if (yakuman) return { key: normalize(yakuman[1]), han: null };
  const counted = text.match(/^(.*)\((\d+)[飜翻]\)$/);
  if (counted) return { key: normalize(counted[1]), han: Number(counted[2]) };
  return null;
}

interface Value {
  fu: number | null;
  han: number | null;
  limit: string | null;
  points: string;
  all: boolean;
}

/** A point line's parts; null when the text is no point line. A tsumo's two payments read as `smaller-larger`, as
 * Tenhou writes them, whichever order the log gave. */
function readValue(text: string): Value | null {
  const match = text.match(POINTS);
  if (!match) return null;
  const [, fu, han, limit, first, separator, second, tail] = match;
  let points = first;
  if (separator !== undefined) {
    const [low, high] = [Number(first), Number(second)].sort((a, b) => a - b);
    points = `${low}-${high}`;
  }
  return {
    fu: fu !== undefined && han !== undefined ? Number(fu) : null,
    han: han !== undefined ? Number(han) : null,
    limit: limit ?? null,
    points,
    all: tail !== undefined && tail !== '点',
  };
}

/** One hand's result entry, read for a table of `players` seats; null when the log's entry is not one this page knows.
 * A three-player tenhou.net/6 entry keeps a fourth score slot, empty: each seat's change is read from the first slots. */
export function readOutcome(entry: unknown, players: number): HandOutcome | null {
  if (!Array.isArray(entry) || typeof entry[0] !== 'string') return null;
  const [head, ...rest] = entry as [string, ...unknown[]];
  if (head === '和了') {
    const wins: WinOutcome[] = [];
    for (let i = 0; i + 1 < rest.length; i += 2) {
      const change = rest[i];
      const deltas = Array.isArray(change) && change.length >= players && change.every(Number.isFinite)
        ? change.slice(0, players) : null;
      const details = rest[i + 1];
      if (!Array.isArray(details) || details.length < 2) continue;
      const [winner, from, , ...texts] = details;
      // The point line is the first text after the liable seat, or the first one that reads as one where a tool left
      // that field empty; the rest are yaku, but for a han total some tools add.
      const strings = texts.filter((text): text is string => typeof text === 'string');
      const at = strings.findIndex(text => readValue(text) !== null);
      const value = at >= 0 ? readValue(strings[at]) : null;
      const yaku = strings.filter((text, i) => i !== at && !(i === 0 && text === '') && !HAN_TOTAL.test(text))
        .map(text => readYaku(text) ?? { key: normalize(text), han: undefined })
        // A dora the hand does not hold (Tenhou writes 裏ドラ(0飜)) is no yaku of it.
        .filter(y => y.han !== 0);
      wins.push({
        winner: Number(winner), from: Number(from), deltas, yaku,
        fu: value?.fu ?? null,
        han: value?.han ?? null,
        limit: value?.limit ?? null,
        points: value?.points ?? '',
        all: value?.all ?? false,
      });
    }
    return wins.length ? { kind: 'win', wins } : null;
  }
  const reason = DRAWS[head];
  if (reason === undefined) return null;
  const deltas = rest[0];
  if (Array.isArray(deltas) && deltas.length >= players && deltas.every(delta => typeof delta === 'number')) return { kind: 'draw', reason, deltas: deltas.slice(0, players) };
  // A draw that pays (noten payments, nagashi mangan) is read only with its payments; one that pays nothing by rule
  // (every seat tenpai or noten, an abortive draw) moves no points.
  return PAYING_DRAWS.has(head) ? null : { kind: 'draw', reason, deltas: Array<number>(players).fill(0) };
}

/** [Tenhou's Japanese, 简体中文 (Mahjong Soul's words), 繁體中文, English, 한국어] by normalized key. */
const YAKU: Readonly<Record<string, readonly [string, string, string, string, string]>> = {
  門前清自摸和: ['門前清自摸和', '门前清自摸和', '門前清自摸和', 'Menzen tsumo', '멘젠쯔모'],
  立直: ['立直', '立直', '立直', 'Riichi', '리치'],
  一発: ['一発', '一发', '一發', 'Ippatsu', '일발'],
  槍槓: ['槍槓', '抢杠', '搶槓', 'Chankan', '창깡'],
  嶺上開花: ['嶺上開花', '岭上开花', '嶺上開花', 'Rinshan kaihou', '영상개화'],
  海底摸月: ['海底摸月', '海底摸月', '海底摸月', 'Haitei raoyue', '해저로월'],
  河底撈魚: ['河底撈魚', '河底捞鱼', '河底撈魚', 'Houtei raoyui', '하저로어'],
  平和: ['平和', '平和', '平和', 'Pinfu', '핑후'],
  断幺九: ['断幺九', '断幺九', '斷幺九', 'Tanyao', '탕야오'],
  断么九: ['断幺九', '断幺九', '斷幺九', 'Tanyao', '탕야오'],
  一盃口: ['一盃口', '一杯口', '一盃口', 'Iipeikou', '이페코'],
  自風東: ['自風 東', '自风 东', '自風 東', 'Seat wind: East', '자풍 동'],
  自風南: ['自風 南', '自风 南', '自風 南', 'Seat wind: South', '자풍 남'],
  自風西: ['自風 西', '自风 西', '自風 西', 'Seat wind: West', '자풍 서'],
  自風北: ['自風 北', '自风 北', '自風 北', 'Seat wind: North', '자풍 북'],
  場風東: ['場風 東', '场风 东', '場風 東', 'Round wind: East', '장풍 동'],
  場風南: ['場風 南', '场风 南', '場風 南', 'Round wind: South', '장풍 남'],
  場風西: ['場風 西', '场风 西', '場風 西', 'Round wind: West', '장풍 서'],
  場風北: ['場風 北', '场风 北', '場風 北', 'Round wind: North', '장풍 북'],
  役牌白: ['役牌 白', '役牌 白', '役牌 白', 'Yakuhai: haku', '역패 백'],
  役牌發: ['役牌 發', '役牌 发', '役牌 發', 'Yakuhai: hatsu', '역패 발'],
  役牌中: ['役牌 中', '役牌 中', '役牌 中', 'Yakuhai: chun', '역패 중'],
  両立直: ['両立直', '两立直', '兩立直', 'Double riichi', '더블 리치'],
  七対子: ['七対子', '七对子', '七對子', 'Chiitoitsu', '치또이츠'],
  混全帯幺九: ['混全帯幺九', '混全带幺九', '混全帶幺九', 'Chanta', '찬타'],
  混全帯么九: ['混全帯幺九', '混全带幺九', '混全帶幺九', 'Chanta', '찬타'],
  一気通貫: ['一気通貫', '一气通贯', '一氣通貫', 'Ittsu', '일기통관'],
  三色同順: ['三色同順', '三色同顺', '三色同順', 'Sanshoku doujun', '삼색동순'],
  三色同刻: ['三色同刻', '三色同刻', '三色同刻', 'Sanshoku doukou', '삼색동각'],
  三槓子: ['三槓子', '三杠子', '三槓子', 'Sankantsu', '산깡쯔'],
  対々和: ['対々和', '对对和', '對對和', 'Toitoi', '또이또이'],
  三暗刻: ['三暗刻', '三暗刻', '三暗刻', 'Sanankou', '산안커'],
  小三元: ['小三元', '小三元', '小三元', 'Shousangen', '소삼원'],
  混老頭: ['混老頭', '混老头', '混老頭', 'Honroutou', '혼노두'],
  二盃口: ['二盃口', '二杯口', '二盃口', 'Ryanpeikou', '량페코'],
  純全帯幺九: ['純全帯幺九', '纯全带幺九', '純全帶幺九', 'Junchan', '준찬타'],
  純全帯么九: ['純全帯幺九', '纯全带幺九', '純全帶幺九', 'Junchan', '준찬타'],
  混一色: ['混一色', '混一色', '混一色', 'Honitsu', '혼일색'],
  清一色: ['清一色', '清一色', '清一色', 'Chinitsu', '청일색'],
  人和: ['人和', '人和', '人和', 'Renhou', '인화'],
  八連荘: ['八連荘', '八连庄', '八連莊', 'Paarenchan', '팔연장'],
  天和: ['天和', '天和', '天和', 'Tenhou', '천화'],
  地和: ['地和', '地和', '地和', 'Chiihou', '지화'],
  大三元: ['大三元', '大三元', '大三元', 'Daisangen', '대삼원'],
  四暗刻: ['四暗刻', '四暗刻', '四暗刻', 'Suuankou', '스안커'],
  四暗刻単騎: ['四暗刻単騎', '四暗刻单骑', '四暗刻單騎', 'Suuankou tanki', '스안커 단기'],
  字一色: ['字一色', '字一色', '字一色', 'Tsuuiisou', '자일색'],
  緑一色: ['緑一色', '绿一色', '綠一色', 'Ryuuiisou', '녹일색'],
  清老頭: ['清老頭', '清老头', '清老頭', 'Chinroutou', '청노두'],
  九蓮宝燈: ['九蓮宝燈', '九莲宝灯', '九蓮寶燈', 'Chuuren poutou', '구련보등'],
  純正九蓮宝燈: ['純正九蓮宝燈', '纯正九莲宝灯', '純正九蓮寶燈', 'Junsei chuuren poutou', '순정구련보등'],
  国士無双: ['国士無双', '国士无双', '國士無雙', 'Kokushi musou', '국사무쌍'],
  国士無双13面: ['国士無双13面', '国士无双十三面', '國士無雙十三面', 'Kokushi musou, 13-sided', '국사무쌍 13면'],
  大四喜: ['大四喜', '大四喜', '大四喜', 'Daisuushii', '대사희'],
  小四喜: ['小四喜', '小四喜', '小四喜', 'Shousuushii', '소사희'],
  四槓子: ['四槓子', '四杠子', '四槓子', 'Suukantsu', '스깡쯔'],
  ドラ: ['ドラ', '宝牌', '寶牌', 'Dora', '도라'],
  裏ドラ: ['裏ドラ', '里宝牌', '裏寶牌', 'Ura dora', '뒷도라'],
  赤ドラ: ['赤ドラ', '红宝牌', '紅寶牌', 'Red fives', '아카도라'],
  抜きドラ: ['抜きドラ', '拔北宝牌', '拔北寶牌', 'Kita dora', '북빼기 도라'],
  流し満貫: ['流し満貫', '流局满贯', '流局滿貫', 'Nagashi mangan', '유국만관'],
  // A seat or round wind that a log names without its wind (役牌:場風牌, 场风牌).
  場風牌: ['場風牌', '场风牌', '場風牌', 'Round wind', '장풍패'],
  自風牌: ['自風牌', '自风牌', '自風牌', 'Seat wind', '자풍패'],
};

/** Other names logs give a yaku, by normalized name: Mahjong Soul's exports and other tools' (表宝牌, 赤宝牌, 場風牌),
 * and Tenhou's short ones (発, 白). Each row's own names in the five languages are found too. */
const ALIASES: Readonly<Record<string, string>> = {
  表宝牌: 'ドラ', 宝牌: 'ドラ', 赤宝牌: '赤ドラ', 红宝牌: '赤ドラ', 裏宝牌: '裏ドラ', 里宝牌: '裏ドラ',
  北ドラ: '抜きドラ', 北抜きドラ: '抜きドラ', 北宝牌: '抜きドラ',
  役牌場風牌: '場風牌', 役牌自風牌: '自風牌', 场风牌: '場風牌', 自风牌: '自風牌', 役牌场风牌: '場風牌', 役牌自风牌: '自風牌',
  白: '役牌白', 發: '役牌發', 発: '役牌發', 中: '役牌中', 役牌発: '役牌發', 役牌发: '役牌發',
  一杯口: '一盃口', 二杯口: '二盃口', 対对和: '対々和', 对对和: '対々和', 対対和: '対々和', Chantai: '混全帯幺九',
};

function row(key: string): readonly [string, string, string, string, string] | undefined {
  return YAKU[key] ?? YAKU[ALIASES[key] ?? ''] ?? NAMES.get(key);
}

const NAMES: ReadonlyMap<string, readonly [string, string, string, string, string]> = new Map(
  Object.values(YAKU).flatMap(names => names.map(name => [normalize(name), names] as const)).reverse());

const LIMITS: Readonly<Record<string, readonly [string, string, string, string, string]>> = {
  満貫: ['満貫', '满贯', '滿貫', 'Mangan', '만관'],
  跳満: ['跳満', '跳满', '跳滿', 'Haneman', '하네만'],
  倍満: ['倍満', '倍满', '倍滿', 'Baiman', '배만'],
  三倍満: ['三倍満', '三倍满', '三倍滿', 'Sanbaiman', '삼배만'],
  役満: ['役満', '役满', '役滿', 'Yakuman', '역만'],
  数え役満: ['数え役満', '累计役满', '累計役滿', 'Counted yakuman', '헤아림 역만'],
  切り上げ満貫: ['切り上げ満貫', '切上满贯', '切上滿貫', 'Mangan (rounded up)', '절상 만관'],
  ダブル役満: ['ダブル役満', '两倍役满', '兩倍役滿', 'Double yakuman', '더블 역만'],
  トリプル役満: ['トリプル役満', '三倍役满', '三倍役滿', 'Triple yakuman', '트리플 역만'],
};

const COLUMN: Readonly<Record<Language, number>> = { ja: 0, 'zh-Hans': 1, 'zh-Hant': 2, en: 3, ko: 4 };

/** A yaku's name in the page's language; a name the table lacks stays as the log wrote it. */
export function yakuName(key: string, language: Language): string {
  return row(normalize(key))?.[COLUMN[language]] ?? key;
}

export function limitName(limit: string, language: Language): string {
  return LIMITS[limit]?.[COLUMN[language]] ?? limit;
}
