"""`smartsnap notify --unit U` (hidden command, spec 5.6, E.13): tell the user that a unit failed.

systemd starts it through `OnFailure=smartsnap-notify@%n.service`. It must not depend on anything that
may itself be what failed: no preflight, no lock, and a configuration that cannot be read costs only the
desktop notification, not the message in the journal. `notify_user` is also what other commands use to
tell the person something (`send`: "safe to unplug").
"""
from __future__ import annotations

import argparse
import logging
import re
from typing import Optional

from .config import Config, load_config
from .context import Context
from .errors import EXIT_OK, Failure, SmartsnapError
from .parsers import parse_passwd

log = logging.getLogger("smartsnap")

_UNIT_RE = re.compile(r"^[A-Za-z0-9_.@:-]+$")
BODY_LINES = 6
BODY_CHARS = 600


def notify_user(ctx: Context, user_name: str, title: str, body: str, urgency: str = "normal") -> bool:
    """Best-effort desktop notification to `user_name`. True when it was handed to the user's session.

    Nothing here raises: no session, no `notify-send`, a refusal by the desktop are all logged and mean
    False (the message is in the journal anyway).
    """
    entry = parse_passwd(ctx.host.read_text("/etc/passwd") or "").get(user_name)
    if entry is None:
        log.warning("cannot notify: user %r is not in /etc/passwd", user_name)
        return False
    bus = "/run/user/%d/bus" % entry.uid
    if not ctx.host.exists(bus):
        log.info("no desktop session for %s (%s is missing): no notification", user_name, bus)
        return False
    cmd = ["runuser", "-u", user_name, "--", "env", "DBUS_SESSION_BUS_ADDRESS=unix:path=" + bus,
           "notify-send", "--app-name=smartsnap", "--urgency=" + urgency, "--", title, body]
    try:
        res = ctx.runner.run(cmd, check=False)
    except Failure as exc:  # runuser or notify-send is not installed
        log.warning("cannot notify: %s", exc)
        return False
    if res.returncode != 0:
        log.warning("the notification was refused (exit %d): %s", res.returncode, (res.stderr or "").strip()[:200])
        return False
    return True


def _config(ctx: Context) -> Optional[Config]:
    try:
        return ctx.cfg if ctx.cfg is not None else load_config(ctx.config_path)
    except SmartsnapError as exc:
        log.warning("the configuration cannot be read (%s): no desktop notification", exc)
        return None


def cmd_notify(ctx: Context, args: argparse.Namespace) -> int:
    unit = args.unit
    if not _UNIT_RE.match(unit):
        raise Failure("not a unit name: %r" % unit)
    res = ctx.runner.run(["journalctl", "-u", unit, "-n", "12", "--no-pager", "-o", "cat"], check=False)
    lines = res.stdout.strip().splitlines()[-BODY_LINES:] if res.returncode == 0 else []
    body = "\n".join(lines)[-BODY_CHARS:] or "(no log lines found; see: journalctl -u %s)" % unit
    title = "smartsnap: %s failed" % unit
    print(title)
    print(body)  # into the journal of the notify unit as well
    cfg = _config(ctx)
    if cfg is not None and cfg.user:
        notify_user(ctx, cfg.user, title, body, "critical")
    # Best effort: a failed notification must not make this unit fail in turn.
    return EXIT_OK
