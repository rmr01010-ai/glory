"""Guild glory farming loop: per-account cooldowns, daily caps, restart-safe."""
import logging
import random
import signal
import threading
import time

import app as web
import config as C
import ff_guild
import ff_match
import keepalive
import store
from ff_client import GameError, TokenExpired
from ff_login_http import login

log = logging.getLogger("bot")

stop = threading.Event()
sessions: dict = {}
next_at: dict = {}
lock = threading.Lock()
_started = False
_start_lock = threading.Lock()

LOGIN_TRIES = 3
MAX_IDLE_SLEEP = 60


# ---------- session handling ----------

def set_session(uid: str, s):
    with lock:
        if s is None:
            sessions.pop(uid, None)
        else:
            sessions[uid] = s


def get_session(uid: str):
    with lock:
        return sessions.get(uid)


def cool(uid: str, lo: int = None, hi: int = None):
    lo = C.GAP_MIN if lo is None else lo
    hi = C.GAP_MAX if hi is None else hi
    with lock:
        next_at[uid] = time.time() + random.uniform(lo, hi)


def relogin(uid: str) -> bool:
    for i in range(LOGIN_TRIES):
        if stop.is_set():
            return False
        try:
            s = login(uid, store.password(uid))
        except Exception as e:
            store.event(uid, "login", str(e))
            log.warning("login fail uid=%s try=%d err=%s", uid, i + 1, e)
            stop.wait(3 * (i + 1))
            continue
        set_session(uid, s)
        store.event(uid, "login", "ok")
        log.info("login ok uid=%s", uid)
        return True
    store.mark_failed(uid, 15, "login failed")
    return False


def prepare(uid: str) -> bool:
    """Ensure a live session that is inside the target guild."""
    gid = store.guild_id()
    if not gid:
        return False
    if store.is_failed(uid):
        return False
    for _ in range(2):
        if get_session(uid) is None and not relogin(uid):
            return False
        try:
            ff_guild.join(get_session(uid), gid)
            return True
        except TokenExpired:
            set_session(uid, None)
            store.event(uid, "guild", "token expired")
        except GameError as e:
            msg = str(e)
            store.event(uid, "guild", msg)
            log.warning("guild join uid=%s err=%s", uid, msg)
            if "FULL" in msg:
                store.mark_failed(uid, 10, "guild full")
            return False
        except Exception as e:
            store.event(uid, "guild", repr(e))
            log.warning("guild join crash uid=%s err=%r", uid, e)
            return False
    return False


# ---------- scheduling ----------

def available() -> list:
    now = time.time()
    out = []
    cap = store.daily_cap()
    with lock:
        waiting = dict(next_at)
    for acc in store.accounts():
        uid = acc["uid"]
        if store.is_failed(uid):
            continue
        if store.glory(uid) >= cap:
            continue
        if waiting.get(uid, 0) > now:
            continue
        out.append(uid)
    random.shuffle(out)
    return out


# ---------- match ----------

def run_match(a: str, b: str) -> bool:
    if not prepare(a) or not prepare(b):
        cool(a, 30, 60)
        cool(b, 30, 60)
        return False

    try:
        room = ff_match.create_room(get_session(a))
        ff_match.join_room(get_session(b), room)
        ff_match.start(get_session(a), room)
    except TokenExpired:
        set_session(a, None)
        set_session(b, None)
        cool(a, 20, 40)
        cool(b, 20, 40)
        log.info("token expired in match %s + %s", a, b)
        return False
    except GameError as e:
        store.event(a, "match", str(e))
        log.warning("match fail %s + %s err=%s", a, b, e)
        cool(a, 60, 120)
        cool(b, 60, 120)
        return False
    except Exception as e:
        store.event(a, "match", repr(e))
        log.warning("match crash %s + %s err=%r", a, b, e)
        cool(a, 60, 120)
        cool(b, 60, 120)
        return False

    store.event(a, "match", "with " + b)
    hold = max(120, C.MATCH_HOLD + random.randint(-45, 45))
    log.info("match started %s + %s hold=%ss", a, b, hold)

    if stop.wait(hold):
        return True

    for uid in (a, b):
        store.add_glory(uid, C.GLORY_PER_MATCH)
        cool(uid)
    store.event(a, "glory", "+%d" % C.GLORY_PER_MATCH)
    return True


def round_once() -> bool:
    if not store.guild_id():
        return False
    pool = available()
    if len(pool) < 2:
        return False
    return run_match(pool[0], pool[1])


# ---------- lifecycle ----------

def boot():
    store.init()
    accs = store.accounts()
    gid = store.guild_id()
    log.info(
        "boot guild=%s region=%s accounts=%d cap=%d db=%s",
        gid, store.region(), len(accs), store.daily_cap(), C.DB_PATH,
    )
    if not gid:
        log.info("waiting for GUILD_ID from web dashboard")
    if not accs:
        log.info("waiting for accounts from web dashboard")
        return
    if not gid:
        return
    for acc in accs:
        if stop.is_set():
            return
        uid = acc["uid"]
        if store.glory(uid) < store.daily_cap() and not store.is_failed(uid):
            relogin(uid)


def _loop():
    log.info("loop up")
    idle = 0
    while not stop.is_set():
        try:
            if round_once():
                idle = 0
                continue
            idle += 1
            stop.wait(min(MAX_IDLE_SLEEP, 10 * idle))
        except Exception:
            log.exception("round failed")
            stop.wait(30)


def start_background():
    """Safe entrypoint for Gunicorn WSGI workers."""
    global _started
    with _start_lock:
        if _started:
            return
        _started = True
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    boot()
    keepalive.start()
    threading.Thread(target=_loop, daemon=True).start()


def _shutdown(*_):
    log.info("shutdown signal")
    stop.set()


def main():
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, _shutdown)
        except Exception:
            pass
    start_background()
    threading.Thread(target=web.serve, daemon=True).start()
    while not stop.is_set():
        stop.wait(1)
    log.info("stopped")


if __name__ == "__main__":
    main()
