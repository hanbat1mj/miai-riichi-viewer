// Generated from miai/riichi/contract.json by miai/server/contract_ts.py; do not edit by hand.

export const FIELD_CONSTRAINTS = {"EditCheck": {"events": {"maxItems": 190, "minItems": 3}, "seat": {"maximum": 3.0, "minimum": 0.0}}, "EditRequest": {"events": {"maxItems": 190, "minItems": 3}, "focus": {"minimum": 0.0}, "names": {"maxItems": 4, "minItems": 3}, "results": {"maxItems": 64}, "seat": {"maximum": 3.0, "minimum": 0.0}}, "LocalEdit": {"events": {"maxItems": 190, "minItems": 3}, "focus": {"minimum": 0.0}, "names": {"maxItems": 4, "minItems": 3}, "results": {"maxItems": 64}, "seat": {"maximum": 3.0, "minimum": 0.0}}, "LocalReview": {"seat": {"maximum": 3.0, "minimum": 0.0}}, "ReviewRequest": {"seat": {"maximum": 3.0, "minimum": 0.0}}} as const;
export const PLAYER_ERROR_CODES = ["room_not_found", "invalid_token", "invalid_request", "service_unavailable", "internal_error", "not_authorized", "room_not_invitable", "seat_taken", "round_not_finished", "hand_not_found", "link_unrecognized", "log_not_found", "log_fetch_failed", "log_fetch_busy", "log_fetch_quota", "log_fetch_resting", "link_limit", "log_unreadable", "log_too_long", "log_unsupported", "review_mode_mismatch", "log_no_red_fives", "log_negative_scores", "log_kuikae", "log_outside_our_rules", "log_missing_information", "log_hand_not_rebuilt", "log_ambiguous_record", "review_not_found", "review_queue_full", "review_limit", "review_failed", "human_check_failed", "tables_full", "seat_limit", "branch_unavailable", "game_not_finished", "report_limit", "dispatch_not_found", "evaluation_not_found", "move_stale", "not_your_turn", "move_illegal", "hand_over", "table_waiting", "game_not_started", "move_failed", "page_outdated"] as const;
export const REVIEW_MODES = {"3": ["first", "balanced", "avoid_third"], "4": ["first", "balanced", "avoid_fourth", "human"]} as const;

export interface Action_LiveMove_ {
  type: "action";
  action: LiveMove;
  decision_key: string;
  submission: string;
}

export type BotMode = ReviewMode | "custom";

export type BranchBelief = "recorded-draws" | "recorded-wall";

export interface BranchRequest {
  at: number;
  belief: BranchBelief;
}

export interface CheckedEdit {
  conflict: EditConflict | null;
}

export interface CompletedField {
  at: number;
  field: string;
  slot?: number;
}

export interface Completion {
  belief: string;
  fields: CompletedField[];
}

export interface EditCheck {
  seat: number;
  east: boolean;
  events: Record<string, unknown>[];
}

export interface EditConflict {
  at: number;
  reason: string;
}

export interface EditRequest {
  names: string[];
  seat: number;
  east: boolean;
  mode: ReviewMode;
  events: Record<string, unknown>[];
  source?: string | null;
  results?: unknown[];
  focus: number;
}

export interface EditedFrom {
  review: string | null;
  focus: number;
  edited: number[];
  completion: Completion;
  belief: string | null;
}

export interface ErrorDetail {
  code: "room_not_found" | "invalid_token" | "invalid_request" | "service_unavailable" | "internal_error" | "not_authorized" | "room_not_invitable" | "seat_taken" | "round_not_finished" | "hand_not_found" | "link_unrecognized" | "log_not_found" | "log_fetch_failed" | "log_fetch_busy" | "log_fetch_quota" | "log_fetch_resting" | "link_limit" | "log_unreadable" | "log_too_long" | "log_unsupported" | "review_mode_mismatch" | "log_no_red_fives" | "log_negative_scores" | "log_kuikae" | "log_outside_our_rules" | "log_missing_information" | "log_hand_not_rebuilt" | "log_ambiguous_record" | "review_not_found" | "review_queue_full" | "review_limit" | "review_failed" | "human_check_failed" | "tables_full" | "seat_limit" | "branch_unavailable" | "game_not_finished" | "report_limit" | "dispatch_not_found" | "evaluation_not_found" | "move_stale" | "not_your_turn" | "move_illegal" | "hand_over" | "table_waiting" | "game_not_started" | "move_failed" | "page_outdated";
  message: string;
  params: Record<string, string | number>;
}

export interface ErrorEnvelope {
  detail: ErrorDetail;
}

export interface Failed {
  id: string;
  status: "failed";
  error: string;
  conflict?: EditConflict;
}

export interface Finished {
  id: string;
  status: "done";
}

export interface FinishedReview {
  id: string;
  reviewer: "miai" | "external";
  status: "done";
  review: Review;
}

export type FourPlayerMode = "first" | "balanced" | "avoid_fourth" | "human";

export interface HeldTile {
  pai: string;
  seats: number[][];
}

export interface Hello {
  type: "hello";
  player_token: string;
  protocol: string;
}

export interface HumanCheck {
  site_key: string | null;
  majsoul_links: boolean;
  tenhou_dispatch: boolean;
  health: boolean;
}

export interface KeptLog {
  id: string;
}

export interface LeftTable {
  state: "closed" | "over";
}

export interface LinkRequest {
  link: string;
}

export type LiveMove = Pick | Riichi | NextHand;

export interface LiveView {
  seat: number;
  names: string[];
  miai_seats: number[];
  east: boolean;
  single: boolean;
  events: MjaiEvent[];
  results: ResultEntry[];
  options: MjaiEvent[];
  riichi_discards: MjaiEvent[];
  turn: number;
  waiting: boolean;
  over: boolean;
  announcing: boolean;
  place_points: number[];
  points_per_pt: number | null;
}

export interface LocalEdit {
  names: string[];
  seat: number;
  east: boolean;
  mode: BotMode;
  events: Record<string, unknown>[];
  source?: string | null;
  results?: unknown[];
  focus: number;
}

export interface LocalReview {
  log: Record<string, unknown>;
  seat: number;
  mode: BotMode;
}

export interface LocalRoom {
  mode: RoomMode;
  east: boolean;
  single?: boolean;
  style: BotMode;
  display_name: string;
}

export interface MjaiEvent {
  type: string;
  id?: number;
  actor?: number;
  target?: number;
  pai?: string;
  tsumogiri?: boolean;
  consumed?: string[];
  names?: string[];
  num_players?: number;
  aka_flag?: boolean;
  rule?: Record<string, unknown>;
  bakaze?: string;
  kyoku?: number;
  honba?: number;
  kyotaku?: number;
  oya?: number;
  dora_marker?: string;
  scores?: number[];
  deltas?: number[];
  tehais?: (string[] | null)[];
  tehai?: string[];
  tehai_seat?: number;
  tehai_drawn?: string | null;
  completion?: Completion;
  ura_markers?: string[];
  reason?: string;
  yaku?: ([string, number | null])[];
  points?: string;
  pao?: number | null;
  fu?: number | null;
  han?: number | null;
}

export interface MoveRefusal {
  type: "error";
  code: "move_stale" | "not_your_turn" | "move_illegal" | "hand_over" | "table_waiting" | "game_not_started" | "move_failed";
  message: string;
  params: Record<string, string | number>;
  decision_key: string;
  submission: string;
}

export interface NextHand {
  next: true;
}

export interface NoMatch {
}

export interface OpenedTable {
  room_id: string;
  your_seat: number;
  your_token: string;
}

export interface OutdatedRefusal {
  type: "error";
  code: "page_outdated";
  message: string;
  params: Record<string, string | number>;
  protocol: string;
}

export interface PageProblem {
  kind: "render" | "error" | "rejection" | "unavailable";
  route: string;
  build: string;
  message: string;
  stack: string;
  component_stack: string;
}

export interface PageProblemAnswer {
  recorded: true;
}

export interface Pick {
  pick: number;
}

export interface Ping {
  type: "ping";
}

export interface Pong {
  type: "pong";
}

export interface Queued {
  id: string;
  status: "queued";
  ahead: number;
  elapsed: number;
  estimate: number;
}

export interface ReadLink {
  log: TenhouLog;
  seat: number | null;
}

export interface Receipt {
  receipt: string;
}

export interface Refusal {
  type: "error";
  code: "room_not_found" | "invalid_token" | "invalid_request" | "service_unavailable" | "internal_error" | "not_authorized" | "room_not_invitable" | "seat_taken" | "round_not_finished" | "hand_not_found" | "link_unrecognized" | "log_not_found" | "log_fetch_failed" | "log_fetch_busy" | "log_fetch_quota" | "log_fetch_resting" | "link_limit" | "log_unreadable" | "log_too_long" | "log_unsupported" | "review_mode_mismatch" | "log_no_red_fives" | "log_negative_scores" | "log_kuikae" | "log_outside_our_rules" | "log_missing_information" | "log_hand_not_rebuilt" | "log_ambiguous_record" | "review_not_found" | "review_queue_full" | "review_limit" | "review_failed" | "human_check_failed" | "tables_full" | "seat_limit" | "branch_unavailable" | "game_not_finished" | "report_limit" | "dispatch_not_found" | "evaluation_not_found";
  message: string;
  params: Record<string, string | number>;
}

export type ResultEntry = unknown[];

export interface Review {
  format: 4;
  names: string[];
  miai_seats: number[];
  seat: number;
  mode: BotMode;
  bot_name: string;
  east: boolean;
  events: MjaiEvent[];
  results: ResultEntry[];
  decisions: ReviewDecision[];
  tiles: ReviewTiles[];
  summary: ReviewSummary;
  place_points: number[];
  points_per_pt: number | null;
  branch?: ReviewBranch;
  edited?: EditedFrom;
}

export interface ReviewBranch {
  review: string;
  at: number;
  belief: string;
  sources: ("recorded" | "sampled" | "borrowed")[];
}

export interface ReviewDecision {
  at: number;
  played: number | null;
  matched: boolean | null;
  bad: boolean | null;
  options: ReviewOption[];
  speculative_discards: ReviewOption[];
}

export type ReviewMode = ThreePlayerMode | FourPlayerMode;

export interface ReviewOption {
  event: MjaiEvent;
  p: number;
  classes: number[];
  reward: number | null;
}

export type ReviewProgress = Queued | Running | Failed | Finished;

export interface ReviewRequest {
  log: Record<string, unknown>;
  seat: number;
  mode: ReviewMode;
}

export type ReviewStatus = Queued | Running | Failed | FinishedReview;

export interface ReviewSummary {
  decisions: number;
  matched: number;
  bad: number;
  agreement: number;
}

export interface ReviewTiles {
  at: number;
  tiles: HeldTile[];
}

export interface Riichi {
  riichi: number;
  discard: number;
}

export interface RoomAnswer_RoomMeta_ {
  ready: boolean;
  room: RoomMeta;
}

export interface RoomMessage_str_RoomMeta_ {
  type: "room";
  ready: false;
  your_seat: string;
  revision: number;
  submission: string;
  refusal: MoveRefusal | null;
  room: RoomMeta;
}

export interface RoomMeta {
  code: string;
  mode: RoomMode;
  east: boolean;
  single: boolean;
  seats: Record<string, SeatMeta>;
}

export type RoomMode = "1h-2b" | "1h-3b";

export interface Running {
  id: string;
  status: "running";
  ahead: number;
  elapsed: number;
  estimate: number;
}

export interface SeatMeta {
  kind: "human" | "bot";
  display_name: string;
}

export interface SeatRequest {
  player_token: string;
}

export interface SelectedEdit {
  revision: string;
  index: number;
  request: LocalEdit;
}

export interface SelectedReview {
  revision: string;
  index: number;
  request: LocalReview;
}

export interface SelectedRoom {
  revision: string;
  index: number;
  request: LocalRoom;
}

export interface StateMessage_str_RoomMeta_LiveView_NoMatch_ {
  type: "state";
  ready: true;
  your_seat: string;
  revision: number;
  submission: string;
  refusal: MoveRefusal | null;
  room: RoomMeta;
  view: LiveView;
  match: NoMatch;
}

export interface TableRequest {
  mode: RoomMode;
  east: boolean;
  single?: boolean;
  style: ReviewMode;
  display_name: string;
}

export type TenhouLog = Record<string, unknown>;

export type ThreePlayerMode = "first" | "balanced" | "avoid_third";

export type PageMessage = Hello | Ping | Action_LiveMove_;

export type ServerMessage = Pong | Refusal | MoveRefusal | OutdatedRefusal | RoomMessage_str_RoomMeta_ | StateMessage_str_RoomMeta_LiveView_NoMatch_;

export interface Paths {
  "GET /api/commands": {
    params: never;
    query: never;
    body: never;
    response: Record<string, unknown>;
    headers: { "x-miai-receipt": string };
    accepted: Receipt;
  };
  "POST /api/edits/check": {
    params: never;
    query: never;
    body: EditCheck;
    response: CheckedEdit;
    accepted: Receipt;
  };
  "POST /api/edits/review": {
    params: never;
    query: never;
    body: EditRequest;
    response: ReviewProgress;
  };
  "GET /api/human-check": {
    params: never;
    query: never;
    body: never;
    response: HumanCheck;
  };
  "POST /api/local/edits/review": {
    params: never;
    query: never;
    body: SelectedEdit;
    response: ReviewProgress;
  };
  "POST /api/local/reviews": {
    params: never;
    query: never;
    body: SelectedReview;
    response: ReviewProgress;
  };
  "POST /api/local/rooms": {
    params: never;
    query: never;
    body: SelectedRoom;
    response: OpenedTable;
    accepted: Receipt;
  };
  "POST /api/logs": {
    params: never;
    query: never;
    body: LinkRequest;
    response: ReadLink;
    accepted: Receipt;
  };
  "POST /api/page-problems": {
    params: never;
    query: never;
    body: PageProblem;
    response: PageProblemAnswer;
  };
  "POST /api/reviews": {
    params: never;
    query: never;
    body: ReviewRequest;
    response: ReviewProgress;
  };
  "GET /api/reviews/{id}": {
    params: { id: string };
    query: never;
    body: never;
    response: ReviewStatus;
  };
  "POST /api/reviews/{id}/simulate": {
    params: { id: string };
    query: never;
    body: BranchRequest;
    response: ReviewProgress;
  };
  "POST /api/reviews/{id}/take-over": {
    params: { id: string };
    query: never;
    body: BranchRequest;
    response: OpenedTable;
    accepted: Receipt;
  };
  "POST /api/rooms": {
    params: never;
    query: never;
    body: TableRequest;
    response: OpenedTable;
    accepted: Receipt;
  };
  "GET /api/rooms/{code}": {
    params: { code: string };
    query: never;
    body: never;
    response: RoomAnswer_RoomMeta_;
  };
  "POST /api/rooms/{code}/leave": {
    params: { code: string };
    query: never;
    body: SeatRequest;
    response: LeftTable;
    accepted: Receipt;
  };
  "POST /api/rooms/{code}/log": {
    params: { code: string };
    query: never;
    body: SeatRequest;
    response: KeptLog;
  };
  "POST /api/rooms/{code}/review": {
    params: { code: string };
    query: never;
    body: SeatRequest;
    response: ReviewProgress;
  };
}
