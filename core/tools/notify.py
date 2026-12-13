"""Notification stub, used by the future Deadline & Clock Supervisor.

Reminders are logged to the project timeline (and stdout). Swap in email / Slack / Teams by
implementing `_deliver`. Agents may REMIND only; nothing here files or submits anything.
"""
from __future__ import annotations

from core.tools.context import append_event


def _deliver(channel: str, to: str, subject: str, body: str) -> None:
    print(f"[notify:{channel}] to={to} subject={subject}\n{body}")


def send_reminder(project_id: str, to: str, subject: str, body: str, *, channel: str = "log",
                  run_id: str | None = None, ref_id: str | None = None) -> str:
    _deliver(channel, to, subject, body)
    return append_event(project_id, "reminder_sent", subject, f"to={to} via {channel}\n{body}",
                        source_agent="deadline-supervisor", pipeline="deadline_supervisor",
                        run_id=run_id, ref_id=ref_id)
