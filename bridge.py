"""Free CORS bridge para el overlay de partidos por equipo (Barça / Real Madrid).

A diferencia de bridge_champions.py (que sigue a un GRUPO de "grandes" de
Europa pero SOLO en la UEFA Champions League), este bridge sigue a UN
equipo puntual (barca o real_madrid) mirando TODAS sus competiciones
configuradas: LaLiga, Copa del Rey, Supercopa de España y, si corresponde,
Champions League.

Se usa con overlay-partidos.html vía:
    GET /match?team=barca
    GET /match?team=real_madrid
    GET /events?id=<matchId>&slug=<competitionSlug>

Fuente: ESPN, endpoints públicos (no oficiales) de fútbol — sin API key.
"""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("PORT", 8001))
ESPN_BASE = "https://site.api.espn.com/apis/site/v2/sports/soccer"
AR_TZ = timezone(timedelta(hours=-3))
CACHE_SECONDS = 8
_cache = {}

# ── Metadata de cada competición (colores usados por el overlay) ──
COMPETITIONS = {
    "esp.1": {
        "key": "laliga", "name": "LaLiga",
        "primary": "#e2001a", "secondary": "#0a0a0a", "accent": "#ffcc00",
    },
    "uefa.champions": {
        "key": "ucl", "name": "UEFA Champions League",
        "primary": "#0e1a4b", "secondary": "#00308f", "accent": "#8fd3ff",
    },
    "esp.copa_del_rey": {
        "key": "copa", "name": "Copa del Rey",
        "primary": "#7a0019", "secondary": "#2b0009", "accent": "#d4af37",
    },
    "esp.super_cup": {
        "key": "supercopa", "name": "Supercopa de España",
        "primary": "#111111", "secondary": "#3a3a3a", "accent": "#d4a017",
    },
}

# ── Equipos que sigue este bridge, y en qué competiciones ──
# (mismo criterio que TEAMS en overlay-partidos.html; si agregás/sacás una
# competición, actualizá los dos lados.)
TEAMS = {
    "barca": {
        "id": 83, "name": "FC Barcelona",
        "competitions": ["esp.1", "uefa.champions", "esp.copa_del_rey", "esp.super_cup"],
    },
    "real_madrid": {
        "id": 86, "name": "Real Madrid",
        "competitions": ["esp.1", "esp.copa_del_rey", "esp.super_cup"],
    },
}


class SourceError(RuntimeError):
    pass


def log(message):
    print(f"[{datetime.now(AR_TZ).strftime('%H:%M:%S')}] {message}", flush=True)


def get_json(url, cache_key=None, ttl=CACHE_SECONDS):
    now = time.time()
    cached = _cache.get(cache_key) if cache_key else None
    if cached and now - cached[0] < ttl:
        return cached[1]
    request = urllib.request.Request(url, headers={
        "Accept": "application/json", "User-Agent": "Mozilla/5.0 overlay-barcelona/1.0"
    })
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.loads(response.read())
    except (urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError) as exc:
        if cached:
            return cached[1]
        raise SourceError(str(exc)) from exc
    if cache_key:
        _cache[cache_key] = (now, payload)
    return payload


def espn_state(status):
    return ((status or {}).get("type") or {}).get("state", "pre")  # pre | in | post


def espn_halftime(status):
    return ((status or {}).get("type") or {}).get("name", "").upper() == "STATUS_HALFTIME"


def extract_score(raw):
    if raw is None:
        return None
    if isinstance(raw, dict):
        return raw.get("displayValue") or raw.get("value")
    return raw


_team_logo_cache = {}


def fetch_team_logo(team_id, slug):
    if not team_id:
        return None
    cache_key = (team_id, slug)
    if cache_key in _team_logo_cache:
        return _team_logo_cache[cache_key]
    href = None
    try:
        url = f"{ESPN_BASE}/{slug}/teams/{team_id}"
        data = get_json(url, f"teaminfo-{slug}-{team_id}")
        team = data.get("team") or {}
        href = team.get("logo") or (team.get("logos") or [{}])[0].get("href")
    except SourceError:
        href = None
    _team_logo_cache[cache_key] = href
    return href


def normalize_event(event, slug):
    meta = COMPETITIONS.get(slug, {"key": slug, "name": slug, "primary": "#111111",
                                    "secondary": "#333333", "accent": "#cccccc"})
    competition = (event.get("competitions") or [{}])[0]
    competitors = competition.get("competitors") or []
    home = next((c for c in competitors if c.get("homeAway") == "home"), competitors[0] if competitors else {})
    away = next((c for c in competitors if c.get("homeAway") == "away"), competitors[1] if len(competitors) > 1 else {})
    status = competition.get("status") or {}

    def side(c):
        team = c.get("team") or {}
        team_id = team.get("id")
        logo = team.get("logo") or (team.get("logos") or [{}])[0].get("href")
        if not logo:
            logo = fetch_team_logo(team_id, slug)
        return {
            "id": team_id,
            "name": team.get("displayName") or team.get("name") or "TBD",
            "abbr": team.get("abbreviation") or (team.get("shortDisplayName") or "")[:4],
            "logo": logo,
            "score": extract_score(c.get("score")),
            "color": team.get("color"),
        }

    return {
        "id": str(event.get("id")),
        "date": event.get("date"),
        "status": espn_state(status),
        "clock": status.get("displayClock"),
        "halftime": espn_halftime(status),
        "roundName": (competition.get("notes") or [{}])[0].get("headline")
                     if competition.get("notes") else None,
        "competitionSlug": slug,
        "competitionKey": meta["key"],
        "competitionName": meta["name"],
        "theme": {"primary": meta["primary"], "secondary": meta["secondary"], "accent": meta["accent"]},
        "home": side(home),
        "away": side(away),
    }


def fetch_competition(slug, team_id):
    """Calendario de un equipo en UNA competición puntual."""
    url = f"{ESPN_BASE}/{slug}/teams/{team_id}/schedule?fixture=true"
    data = get_json(url, f"schedule-{slug}-{team_id}")
    events = data.get("events") or []
    return [normalize_event(ev, slug) for ev in events]


def all_team_matches(team_key):
    """Combina el calendario de un equipo en TODAS sus competiciones configuradas."""
    if team_key not in TEAMS:
        raise SourceError(f"equipo desconocido: {team_key}")
    team = TEAMS[team_key]
    matches = {}
    errors = []
    for slug in team["competitions"]:
        try:
            for m in fetch_competition(slug, team["id"]):
                matches[m["id"]] = m  # dedupe por id de partido
        except SourceError as exc:
            errors.append(f"{slug}: {exc}")
            log(f"⚠️  [{team_key}] {slug} falló: {exc}")
    return list(matches.values()), errors


def espn_key_events(match_id, slug):
    cache_key = f"events-{slug}-{match_id}"
    cached = _cache.get(cache_key)
    now = time.time()
    if cached and now - cached[0] < CACHE_SECONDS:
        return cached[1]
    url = f"{ESPN_BASE}/{slug}/summary?event={match_id}"
    try:
        data = get_json(url)
    except SourceError:
        return cached[1] if cached else []
    raw = data.get("keyEvents") or []
    events = []
    for i, ev in enumerate(raw):
        type_text = ((ev.get("type") or {}).get("text") or ev.get("text") or "").lower()
        if "own goal" in type_text:
            kind = "goal-own"
        elif "goal kick" in type_text:
            continue
        elif "goal" in type_text or "penalty - scored" in type_text:
            kind = "goal"
        elif "yellow card" in type_text:
            kind = "yellow"
        elif "red card" in type_text:
            kind = "red"
        else:
            continue
        athletes = ev.get("athletesInvolved") or []
        is_goal = kind in ("goal", "goal-own")
        clock = ev.get("clock") or {}
        events.append({
            "id": str(ev.get("id") or f"{match_id}-{i}"),
            "type": kind,
            "teamId": (ev.get("team") or {}).get("id"),
            "player": athletes[0].get("displayName") if athletes else None,
            "assist": (athletes[1].get("displayName") if is_goal and len(athletes) > 1 else None),
            "minute": clock.get("displayValue") or clock.get("value"),
        })
    _cache[cache_key] = (now, events)
    return events


class Handler(BaseHTTPRequestHandler):
    def do_OPTIONS(self):
        self.send_response(204); self.cors(); self.end_headers()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        try:
            if path == "/match":
                team_key = (qs.get("team") or [None])[0]
                if not team_key:
                    self.send_json({"error": "falta el parámetro team (barca | real_madrid)"}, 400)
                    return
                if team_key not in TEAMS:
                    self.send_json({"error": f"equipo desconocido: {team_key}"}, 400)
                    return
                matches, errors = all_team_matches(team_key)
                self.send_json({
                    "matches": matches, "team": team_key,
                    "_debug": {"count": len(matches), "errors": errors},
                })
            elif path == "/events":
                match_id = (qs.get("id") or [None])[0]
                slug = (qs.get("slug") or [None])[0]
                if not match_id or not slug:
                    self.send_json({"error": "faltan los parámetros id y slug"}, 400)
                else:
                    self.send_json({"events": espn_key_events(match_id, slug)})
            elif path in ("/", "/health"):
                self.send_json({"status": "ok", "provider": "espn", "free": True,
                                 "teams": list(TEAMS.keys()), "tokenRequired": False,
                                 "endpoints": ["/match?team=", "/events?id=&slug="]})
            else:
                self.send_json({"error": "Not found"}, 404)
        except Exception as exc:
            log(f"Request failed: {exc}"); self.send_json({"error": str(exc)}, 502)

    def cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def send_json(self, value, status=200):
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status); self.cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)

    def log_message(self, *_args):
        pass


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    log(f"Bridge de partidos (Barça/Real Madrid) corriendo en el puerto {PORT} (fuente: ESPN)")
    server.serve_forever()
