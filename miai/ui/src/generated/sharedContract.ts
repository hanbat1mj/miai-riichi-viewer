// Generated from miai/server/wire.py by miai/server/contract_ts.py; do not edit by hand.

export const FATAL_SOCKET_ERROR_CODES = ["room_not_found", "invalid_token", "page_outdated"] as const;
export const PLAYER_ERROR_CODES = ["room_not_found", "invalid_token", "invalid_request", "service_unavailable", "internal_error", "not_authorized", "room_not_invitable", "seat_taken", "round_not_finished", "hand_not_found", "link_unrecognized", "log_not_found", "log_fetch_failed", "log_fetch_busy", "log_fetch_quota", "log_fetch_resting", "link_limit", "log_unreadable", "log_too_long", "log_unsupported", "review_mode_mismatch", "log_no_red_fives", "log_negative_scores", "log_kuikae", "log_outside_our_rules", "log_missing_information", "log_hand_not_rebuilt", "log_ambiguous_record", "review_not_found", "review_queue_full", "review_limit", "review_failed", "human_check_failed", "tables_full", "seat_limit", "branch_unavailable", "game_not_finished", "report_limit", "dispatch_not_found", "evaluation_not_found", "move_stale", "not_your_turn", "move_illegal", "hand_over", "table_waiting", "game_not_started", "move_failed", "page_outdated"] as const;
export const STATS_RANGES = ["all", "30d", "7d"] as const;
export const STATS_VERSIONS = ["current", "all"] as const;

export interface ActionTraffic {
  scope: "queries_since_process_start";
  uptime_seconds: number;
  pending: number;
  players: LocalPlayers | SeatPlayers | PlayersUnknown;
  completed: number;
  invalid_infosets: number;
  failed: number;
  queue_rejections: number;
  cancelled: number;
  mean_response_seconds: number | null;
  latency: LatencySnapshot;
  last_24h: QueryDay;
}

export interface Activity {
  daily: DayCount[];
  hourly_7d: HourCount[];
  weekday_hour: number[][];
  session_lengths: SessionBand[];
}

export interface BotHands {
  resident: number;
  capacity: number;
  rebuilt: number;
}

export interface DayCount {
  date: string;
  hands: number;
  sessions: number;
}

export interface ErrorDetail {
  code: "room_not_found" | "invalid_token" | "invalid_request" | "service_unavailable" | "internal_error" | "not_authorized" | "room_not_invitable" | "seat_taken" | "round_not_finished" | "hand_not_found" | "link_unrecognized" | "log_not_found" | "log_fetch_failed" | "log_fetch_busy" | "log_fetch_quota" | "log_fetch_resting" | "link_limit" | "log_unreadable" | "log_too_long" | "log_unsupported" | "review_mode_mismatch" | "log_no_red_fives" | "log_negative_scores" | "log_kuikae" | "log_outside_our_rules" | "log_missing_information" | "log_hand_not_rebuilt" | "log_ambiguous_record" | "review_not_found" | "review_queue_full" | "review_limit" | "review_failed" | "human_check_failed" | "tables_full" | "seat_limit" | "branch_unavailable" | "game_not_finished" | "report_limit" | "dispatch_not_found" | "evaluation_not_found" | "move_stale" | "not_your_turn" | "move_illegal" | "hand_over" | "table_waiting" | "game_not_started" | "move_failed" | "page_outdated";
  message: string;
  params: Record<string, string | number>;
}

export interface ErrorEnvelope {
  detail: ErrorDetail;
}

export interface Hello {
  type: "hello";
  player_token: string;
  protocol: string;
}

export interface HourCount {
  hour: string;
  hands: number;
  sessions: number;
}

export interface LatencySnapshot {
  count: number;
  window: number;
  mean_ms: number | null;
  p50_ms: number | null;
  p90_ms: number | null;
  p99_ms: number | null;
  max_ms: number | null;
  per_minute_15m: number;
}

export interface LeftOut {
  hands: number;
  sessions: number;
}

export interface LocalPlayers {
  held: number;
  capacity: number;
}

export interface LogSummary {
  records: number;
  malformed_lines: number;
  last_record_ts: string | null;
  compute_ms: number;
}

export interface MatchLogSnapshot {
  configured: boolean;
  size_bytes: number | null;
  modified_at: string | null;
}

export interface MeanCi {
  mean: number | null;
  sem: number | null;
  ci95_low: number | null;
  ci95_high: number | null;
}

export interface ModeStats_Any_ {
  overview: Overview;
  performance: Performance;
  activity: Activity;
  game: unknown;
}

export interface ModeSummary {
  key: string;
  label: string;
  hands: number;
}

export interface MoveRefusal {
  type: "error";
  code: "move_stale" | "not_your_turn" | "move_illegal" | "hand_over" | "table_waiting" | "game_not_started" | "move_failed";
  message: string;
  params: Record<string, string | number>;
  decision_key: string;
  submission: string;
}

export interface OutcomeShares {
  miai_better: number | null;
  tie: number | null;
  miai_worse: number | null;
}

export interface OutdatedRefusal {
  type: "error";
  code: "page_outdated";
  message: string;
  params: Record<string, string | number>;
  protocol: string;
}

export interface Overview {
  hands: number;
  sessions: number;
  players: number;
  first_ts: string | null;
  last_ts: string | null;
  hands_last_24h: number;
  sessions_last_24h: number;
  hands_last_7d: number;
  sessions_last_7d: number;
  hands_per_session_mean: number | null;
  hands_per_session_median: number | null;
  single_hand_session_share: number | null;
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

export interface Performance {
  edge: MeanCi;
  edge_total: number;
  outcome_shares: OutcomeShares;
  player_win: PlayerWin;
  cumulative: SeriesPoint[];
  rolling: Rolling;
  edge_counts: [number, number][];
}

export interface Ping {
  type: "ping";
}

export interface PlayerWin {
  hands: number;
  rate: number | null;
  ci95_low: number | null;
  ci95_high: number | null;
}

export interface PlayersUnknown {
  error: "unavailable" | "malformed";
}

export interface Pong {
  type: "pong";
}

export interface QueryDay {
  calls: number | null;
  addresses: number | null;
  answered: number | null;
  followed: number | null;
  departed: number | null;
}

export interface Refusal {
  type: "error";
  code: "room_not_found" | "invalid_token" | "invalid_request" | "service_unavailable" | "internal_error" | "not_authorized" | "room_not_invitable" | "seat_taken" | "round_not_finished" | "hand_not_found" | "link_unrecognized" | "log_not_found" | "log_fetch_failed" | "log_fetch_busy" | "log_fetch_quota" | "log_fetch_resting" | "link_limit" | "log_unreadable" | "log_too_long" | "log_unsupported" | "review_mode_mismatch" | "log_no_red_fives" | "log_negative_scores" | "log_kuikae" | "log_outside_our_rules" | "log_missing_information" | "log_hand_not_rebuilt" | "log_ambiguous_record" | "review_not_found" | "review_queue_full" | "review_limit" | "review_failed" | "human_check_failed" | "tables_full" | "seat_limit" | "branch_unavailable" | "game_not_finished" | "report_limit" | "dispatch_not_found" | "evaluation_not_found";
  message: string;
  params: Record<string, string | number>;
}

export interface Rolling {
  window: number | null;
  points: SeriesPoint[];
}

export interface RoomsSnapshot {
  rooms_in_memory: number;
  rooms_by_mode: Record<string, number>;
  live_sessions: number;
  connected_sockets: number;
  pending_bot_tables: number;
}

export interface SeatPlayers {
  capacity: number;
  held: number;
  held_by_origin: SeatsByOrigin;
  external_capacity: number;
  caches: number;
  cached_by_origin: SeatsByOrigin;
}

export interface SeatsByOrigin {
  external: number;
  internal: number;
}

export interface SeriesPoint {
  hand: number;
  value: number;
}

export interface ServerSnapshot {
  started_at: string;
  uptime_seconds: number;
  memory_rss_mb: number | null;
  memory_peak_mb: number;
}

export interface SessionBand {
  label: string;
  sessions: number;
}

export interface StatsPayload_Any_ {
  generated_at: string;
  range: StatsRange;
  ranges: StatsRange[];
  version: StatsVersion;
  versions: StatsVersion[];
  unit: string;
  modes: ModeSummary[];
  by_mode: Record<string, ModeStats_Any_>;
  left_out: LeftOut;
  log: LogSummary;
  system: SystemSnapshot;
}

export type StatsRange = "all" | "30d" | "7d";

export type StatsVersion = "current" | "all";

export interface SystemSnapshot {
  server: ServerSnapshot;
  rooms: RoomsSnapshot;
  bot_decisions: LatencySnapshot;
  bot_hands: BotHands | null;
  action_api: ActionTraffic;
  match_log: MatchLogSnapshot;
}

export type SocketRefusal = Refusal | MoveRefusal | OutdatedRefusal;

export type StatsPayload = StatsPayload_Any_;
