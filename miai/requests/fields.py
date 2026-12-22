# SPDX-License-Identifier: CPAL-1.0
#
# The contents of this file are subject to the Common Public Attribution License Version
# 1.0 (the “License”); you may not use this file except in compliance with the License.
# You may obtain a copy of the License at https://opensource.org/license/CPAL-1.0. The
# License is based on the Mozilla Public License Version 1.1 but Sections 14 and 15 have
# been added to cover use of software over a computer network and provide for limited
# attribution for the Original Developer. In addition, Exhibit A has been modified to be
# consistent with Exhibit B.
# Software distributed under the License is distributed on an “AS IS” basis, WITHOUT
# WARRANTY OF ANY KIND, either express or implied. See the License for the specific
# language governing rights and limitations under the License.
# The Original Code is Miai Riichi Viewer.
# The Initial Developer of the Original Code is nanomena.
# All portions of the code written by nanomena are Copyright (c) 2026 nanomena. All Rights
# Reserved.
"""The job classes and fault categories used by the desktop workers."""

JOB_EVENTS = frozenset({"queued", "started", "finished", "transferred", "failed", "expired", "watchdog", "redelivered"})
JOB_FUNCTIONS = {
    "seat": ("bots", "api"), "table": ("tables",), "table_seat": ("tables", "api"),
    "review": ("analysis",), "edit": ("analysis",), "simulate": ("analysis",), "table_review": ("tables",),
    "fetch_tenhou": ("tenhou",), "fetch_majsoul": ("majsoul",),
}
FUNCTIONS = {"riichi": ("analysis", "tenhou", "majsoul", "tables", "api", "bots")}
FAULT_FUNCTIONS = {
    "action_follow_failed": "api", "action_calls_failed": "api",
    "majsoul_log_refused": "majsoul", "log_fetch_failed": "tenhou",
    "tenhou_log_refused": "tenhou", "table_log_refused": "tables", "table_rebuild_failed": "tables",
    "table_stopped": "tables", "tables_sweep_failed": "tables", "reviews_sweep_failed": "analysis",
    "review_failed": "analysis", "review_ownership_failed": "analysis", "local_seat_failed": "bots",
    "table_seat_failed": "tables", "gateway_failed": "analysis", "table_message_failed": "tables",
    "table_move_failed": "tables", "broker_message_invalid": "queue", "broker_job_missing": "queue",
    "broker_job_log_failed": "queue", "page_problem": "page", "page_failed": "page",
}


def fault_function(service: str, kind: str) -> str:
    return FAULT_FUNCTIONS[kind]


def record_functions(record: dict) -> tuple[str, ...]:
    return JOB_FUNCTIONS[record["class"]]
