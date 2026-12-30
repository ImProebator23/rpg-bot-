"""«Бункер»: то, что меняется каждую секунду, — живёт в памяти сервера.

Положения игроков и сигналы голосовой связи не пишутся в базу. Игрок один раз
получает пропуск (после обычной проверки входа) и дальше обращается с ним.
Сервер — один процесс, поэтому общей памяти достаточно.
"""

import math
import secrets
import threading
import time

import bunker_world
from stories import StoryError

TICKET_LIFE = 3600
SEEN = 8              # секунд без вестей — игрока не показываем
MAIL_LIMIT = 60
SIGNAL_SIZE = 16000

_lock = threading.Lock()
_tickets = {}         # пропуск → {code, uid, at}
_rooms = {}           # код стола → {version, info, seats, mail}


def fail(code, message, status=400):
    raise StoryError(code, message, status)


def _room(code):
    return _rooms.setdefault(code, {"version": 0, "info": None, "seats": {}, "mail": {}})


def publish(code, version, game):
    """Новое состояние партии: кто где сидит и кто снаружи."""

    world = game.get("world")
    info = {
        "uids": [p["uid"] for p in game["players"]],
        "names": [p["name"] for p in game["players"]],
        "out": [bool(p.get("out")) or bool(world and i in world["away"])
                for i, p in enumerate(game["players"])],
        "gear": list(world["gear"]) if world else [],
        "playing": bool(world) and game["phase"] != "lobby",
    }

    with _lock:
        room = _room(code)

        if version >= room["version"]:
            room.update(version=version, info=info)


def forget(code):
    with _lock:
        _rooms.pop(code, None)

        for ticket in [t for t, v in _tickets.items() if v["code"] == code]:
            del _tickets[ticket]


def issue(code, uid):
    """Пропуск для быстрых обращений."""

    now = time.monotonic()
    ticket = secrets.token_urlsafe(24)

    with _lock:
        for old in [t for t, v in _tickets.items()
                    if now - v["at"] > TICKET_LIFE or v["uid"] == uid]:
            del _tickets[old]

        _tickets[ticket] = {"code": code, "uid": uid, "at": now}

    return ticket


def _number(value, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        fail("BAD_POSITION", "Некорректное положение.")

    return max(low, min(high, float(value)))


def tick(ticket, position=None, voice=False, signals=()):
    """Сообщить своё положение и получить чужие."""

    now = time.monotonic()

    with _lock:
        holder = _tickets.get(ticket) if isinstance(ticket, str) else None
        room = _rooms.get(holder["code"]) if holder else None

        if not room or not room["info"] or holder["uid"] not in room["info"]["uids"]:
            fail("BAD_TICKET", "Нужно переподключиться к столу.", 404)

        holder["at"] = now
        info = room["info"]
        you = info["uids"].index(holder["uid"])
        me = room["seats"].setdefault(holder["uid"], {"x": 3.0, "y": 7.5, "yaw": 0.0})
        me.update(at=now, voice=voice is True)

        if isinstance(position, dict):
            me.update(
                x=_number(position.get("x"), -1, bunker_world.MAP["width"] + 1),
                y=_number(position.get("y"), -1, bunker_world.SURFACE[1]),
                yaw=_number(position.get("yaw"), -7, 7),
            )

        for signal in (signals or [])[:MAIL_LIMIT]:
            target, payload = (signal.get("to"), signal.get("data")) if isinstance(signal, dict) else (None, None)

            if (not isinstance(target, int) or isinstance(target, bool)
                    or not 0 <= target < len(info["uids"]) or not info["uids"][target]
                    or target == you or not isinstance(payload, str) or len(payload) > SIGNAL_SIZE):
                continue

            box = room["mail"].setdefault(info["uids"][target], [])
            box.append({"from": you, "data": payload})
            del box[:-MAIL_LIMIT]

        players = []

        for seat, uid in enumerate(info["uids"]):
            if seat == you:
                continue

            if uid is None:
                if not info["playing"]:
                    continue

                x, y, yaw = bunker_world.bot_position(
                    holder["code"], seat, time.time(), info["out"][seat])
                players.append({"seat": seat, "x": round(x, 2), "y": round(y, 2), "yaw": round(yaw, 2),
                                "bot": True, "out": info["out"][seat], "gear": False, "voice": False})
                continue

            other = room["seats"].get(uid)

            if other and now - other["at"] < SEEN:
                players.append({"seat": seat, "x": other["x"], "y": other["y"], "yaw": other["yaw"],
                                "bot": False, "out": info["out"][seat], "gear": seat in info["gear"],
                                "voice": other["voice"]})

        return {
            "version": room["version"], "you": you, "players": players,
            "signals": room["mail"].pop(holder["uid"], []),
        }
