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
/** A day as a reading page writes it. */
const day = (date: Date): string =>
  date.toLocaleDateString('en-US', { month: 'long', day: 'numeric', year: 'numeric', timeZone: 'UTC' });

/** Shared chrome strings (header, footer, picker, sort toggle, errors), English. */
export const en = {
  ...uiLabels['en'],
  changelog: 'Changelog',
  serviceStatus: 'Service status',
  reportProblem: 'Report a problem',
  privacy: 'Privacy',
  api: 'Evaluation API',
  home: 'All games',
  builtBy: 'Built by',
  jointWith: 'A joint project with {name}',
  sort: 'Sort',
  sortOffHint: 'Turn Sort off to arrange your cards by dragging them',
  panelUnavailable: 'This part could not be shown.',
  errorPageRender: 'This page could not be displayed.',
  reloadPage: 'Reload page',
  errorRoomNotFound: 'This room expired or is no longer available.',
  errorInvalidToken: 'Your seat in this room is no longer valid.',
  errorPageOutdated: 'This page is out of date. Reload it to go back to your table.',
  errorNotAuthorized: 'You are not seated in this room.',
  errorRoomNotInvitable: 'This room has no seat for a friend.',
  errorSeatTaken: 'Someone has already taken the invited seat.',
  errorRoundNotFinished: 'This deal is not finished yet.',
  errorHandNotFound: 'This hand is not available for replay.',
  errorLinkUnrecognized: 'That is not a Tenhou, Majsoul or Riichi City game link.',
  errorLogNotFound: 'There is no game at that link.',
  errorLogFetchFailed: 'This game could not be read~ Try its tenhou.net/6 log instead~',
  errorLogFetchBusy: 'Too many links are being read right now~ Try again in a few seconds, or paste its tenhou.net/6 log~',
  errorLogFetchQuota: 'Majsoul replay reads have run out for now~ Try a Tenhou link or a tenhou.net/6 log instead~',
  errorLogFetchResting: 'Majsoul is not handing out replays right now~ Please try again in a while~',
  errorLogUnreadable: 'This game log seems to be malformed qwq, so it could not be read',
  errorLogTooLong: 'This game log is too long to analyse. Choose a shorter log.',
  errorLogUnsupported: 'This game doesn’t match the review rules. Choose another log.',
  errorReviewModeMismatch: 'Choose a mode that matches the number of players in this log.',
  errorLogNoRedFives: 'This game has no red fives. Use a log with red fives.',
  errorLogNegativeScores: 'This hand starts with a negative score and cannot be reviewed.',
  errorLogKuikae: 'The log contains a kuikae discard, which is not supported.',
  errorLogOutsideOurRules: 'A recorded move is outside the supported rules.',
  errorLogMissingInformation: 'The log is missing information needed to review this seat.',
  errorLogHandNotRebuilt: 'This hand’s play or result cannot be read from the log.',
  errorLogAmbiguousRecord: 'The log does not say which discard a call took.',
  errorReviewNotFound: 'This review is no longer available. Ask for it again from the home page.',
  errorReviewQueueFull: 'Too many reviews are waiting. Try again in a few minutes.',
  errorReviewLimit: 'You have reached today’s review limit. Come back tomorrow.',
  errorReviewFailed: 'This review could not be finished.',
  errorHumanCheckFailed: 'Could not load the captcha. Try again.',
  errorTablesFull: 'Every table is in play. Try again in a few minutes.',
  errorSeatLimit: 'Your network already has six Miai seats in play. Try again when a game ends.',
  errorBranchUnavailable: 'Play cannot go on from this moment. Try another step.',
  errorGameNotFinished: 'The game is not finished yet.',
  errorReportLimit: 'You have reported enough for today. Thank you.',
  errorInvalidRequest: 'That request is not valid. Check what you entered and try again.',
  errorServiceUnavailable: 'This is not available right now. Try again in a moment.',
  errorInternalError: 'Something went wrong on our side. Try again in a moment.',
  errorDispatchNotFound: 'This room request is no longer here. Send Miai again.',
  errorEvaluationNotFound: 'There is no evaluation by this name.',
  errorMoveStale: 'The table moved on before that move arrived. Choose again.',
  errorNotYourTurn: 'It is not your turn.',
  errorMoveIllegal: 'That move is not allowed here. Choose another.',
  errorHandOver: 'This hand is over.',
  errorTableWaiting: 'The table is still moving. Try again in a moment.',
  errorGameNotStarted: 'The game has not started yet.',
  errorMoveFailed: 'That move could not be taken. Try again.',
  errorBadRoomCode: 'Room codes are 6 letters or digits.',
  errorNetwork: 'Could not reach the server. Check your connection and try again.',
  errorUnavailable: (status: number) => `The server is unavailable right now (${status}). Try again in a moment.`,
  errorRefused: (detail: string) => `Request refused: ${detail}`,
  /** A Miai seat's name with where it sits from the viewer, in the language's brackets; a player's seat is their name
   *  alone. Each game's strings take it as `botSeat`. */
  botSeat: (name: string, where: string) => `${name} [${where}]`,
  /** The switch beside a translated reading page's title: to the English original, and back. */
  showOriginal: 'Show original',
  showTranslation: 'Show translation',
  /** Under the switch, while the translation is shown. */
  machineTranslated: 'This page was machine translated',
  /** The line under a reading page's title, in the language the page is shown in: its last update, alone or after
   *  the day it was created. */
  lastUpdate: (date: Date) => `Last update: ${day(date)}`,
  createdAndUpdated: (created: Date, updated: Date) => `Created: ${day(created)} · Last update: ${day(updated)}`,
};

export type ChromeStrings = typeof en;
