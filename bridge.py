"""Free CORS bridge for the FC Barcelona / Real Madrid calendar overlays.

Source: ESPN's public (unofficial) soccer endpoints — no API key required.
Un solo bridge sirve a los dos overlays: qué equipo se pide se elige con
el query param ?team=barca|real_madrid (default: barca, para no romper
al overlay del Barça que ya está desplegado). Cada equipo trae sus
propias competiciones (Real Madrid no incluye Champions League, a
pedido) y se combinan en un solo calendario normalizado, así el
front-end no necesita saber de qué fuente/competición vino cada partido.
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

# slug ESPN -> metadatos del torneo (colores/nombre usados por el front-end).
# Compartido entre equipos: el diseño de cada bloque de competición es el
# mismo tema visual sin importar a quién le toque jugarlo.
COMPETITIONS = {
    "esp.1":            {"key": "laliga",    "name": "LaLiga",
                          "primary": "#e2001a", "secondary": "#0a0a0a", "accent": "#ffcc00"},
    "uefa.champions":    {"key": "ucl",       "name": "UEFA Champions League",
                          "primary": "#0e1a4b", "secondary": "#00308f", "accent": "#8fd3ff"},
    "esp.copa_del_rey":  {"key": "copa",      "name": "Copa del Rey",
                          "primary": "#7a0019", "secondary": "#2b0009", "accent": "#d4af37"},
    "esp.super_cup":     {"key": "supercopa", "name": "Supercopa de España",
                          "primary": "#111111", "secondary": "#3a3a3a", "accent": "#d4a017"},
}

# equipo -> id ESPN + qué competiciones se le siguen. Real Madrid queda
# sin Champions League a pedido (el resto de las competiciones son las
# mismas 3 que ya usaba el overlay del Barça).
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
DEFAULT_TEAM = "barca"


class SourceError(RuntimeError):
    pass


def log(message):
    print(f"[{datetime.now(AR_TZ).strftime('%H:%M:%S')}] {message}", flush=True)


def get_json(url, cache_key=None):
    now = time.time()
    cached = _cache.get(cache_key) if cache_key else None
    if cached and now - cached[0] < CACHE_SECONDS:
        return cached[1]
    request = urllib.request.Request(url, headers={
        "Accept": "application/json", "User-Agent": "Mozilla/5.0 overlay-barca/1.0"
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


_team_logo_cache = {}  # team_id -> href | None (escudos casi nunca cambian, se cachea para siempre)


def fetch_team_logo(team_id, slug):
    """Fallback: el endpoint de calendario a veces no trae el escudo del rival.
    Se le pregunta puntualmente a ESPN por ese equipo y se cachea en memoria,
    así el bridge lo resuelve solo, sin depender de ningún script local."""
    if not team_id:
        return None
    if team_id in _team_logo_cache:
        return _team_logo_cache[team_id]
    href = None
    try:
        url = f"{ESPN_BASE}/{slug}/teams/{team_id}"
        data = get_json(url, f"teaminfo-{team_id}")
        team = data.get("team") or {}
        href = team.get("logo") or (team.get("logos") or [{}])[0].get("href")
    except SourceError:
        href = None
    _team_logo_cache[team_id] = href
    return href


def extract_score(raw):
    """ESPN a veces manda el score como número/string simple, y otras veces
    como un objeto tipo {"value": 1, "displayValue": "1"}. Esto normaliza
    ambos casos a un string/None simple, para que el front-end nunca reciba
    un objeto (y termine mostrando "[object Object]" en el marcador)."""
    if raw is None:
        return None
    if isinstance(raw, dict):
        return raw.get("displayValue") or raw.get("value")
    return raw


def normalize_event(event, slug):
    meta = COMPETITIONS[slug]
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
    url = f"{ESPN_BASE}/{slug}/teams/{team_id}/schedule?fixture=true"
    data = get_json(url, f"schedule-{slug}-{team_id}")
    events = data.get("events") or []
    return [normalize_event(ev, slug) for ev in events]


def fetch_competition_logo(slug):
    cache_key = f"logo-{slug}"
    cached = _cache.get(cache_key)
    if cached and time.time() - cached[0] < 3600:
        return cached[1]
    try:
        url = f"{ESPN_BASE}/{slug}/scoreboard"
        data = get_json(url, f"scoreboard-{slug}")
        href = (data.get("leagues") or [{}])[0].get("logos", [{}])[0].get("href")
        _cache[cache_key] = (time.time(), href)
        return href
    except SourceError:
        return None


def espn_key_events(slug, match_id):
    """Trae goles/tarjetas del partido puntual vía el endpoint de resumen
    de ESPN (el de calendario no las incluye). Se cachea poco tiempo,
    igual que el resto de los datos en vivo."""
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
        # Misma clasificación que el JS del overlay (goal / goal-own /
        # yellow / red), para que da igual qué fuente responda.
        if "own goal" in type_text:
            kind = "goal-own"
        elif "goal kick" in type_text:
            continue  # no es un gol
        elif "goal" in type_text or "penalty - scored" in type_text:
            kind = "goal"
        elif "yellow card" in type_text:
            kind = "yellow"
        elif "red card" in type_text:
            kind = "red"
        else:
            continue  # solo nos interesan goles/tarjetas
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


def all_matches(team_key):
    team = TEAMS[team_key]
    matches = []
    errors = []
    for slug in team["competitions"]:
        try:
            matches.extend(fetch_competition(slug, team["id"]))
        except SourceError as exc:
            errors.append(f"{slug}: {exc}")
            log(f"⚠️  {team_key}/{slug} falló: {exc}")
    return matches, errors


class Handler(BaseHTTPRequestHandler):
    def do_OPTIONS(self):
        self.send_response(204); self.cors(); self.end_headers()

    def team_from_query(self, qs):
        team_key = (qs.get("team") or [DEFAULT_TEAM])[0]
        return team_key if team_key in TEAMS else None

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        try:
            if path == "/match":
                team_key = self.team_from_query(qs)
                if not team_key:
                    self.send_json({"error": f"team inválido, usar uno de: {list(TEAMS)}"}, 400)
                    return
                matches, errors = all_matches(team_key)
                self.send_json({"team": TEAMS[team_key]["name"], "teamId": TEAMS[team_key]["id"],
                                 "matches": matches, "_debug": {"count": len(matches), "errors": errors}})
            elif path == "/logos":
                logos = {slug: fetch_competition_logo(slug) for slug in COMPETITIONS}
                self.send_json({"logos": logos})
            elif path == "/events":
                match_id = (qs.get("id") or [None])[0]
                slug = (qs.get("slug") or [None])[0]
                if not match_id or slug not in COMPETITIONS:
                    self.send_json({"error": "faltan parámetros id/slug válidos"}, 400)
                else:
                    self.send_json({"events": espn_key_events(slug, match_id)})
            elif path in ("/", "/health"):
                team_key = self.team_from_query(qs)
                if not team_key:
                    self.send_json({"error": f"team inválido, usar uno de: {list(TEAMS)}"}, 400)
                    return
                matches, errors = all_matches(team_key)
                self.send_json({"status": "ok", "provider": "espn", "free": True,
                                 "team": TEAMS[team_key]["name"], "count": len(matches), "tokenRequired": False,
                                 "teams": list(TEAMS),
                                 "endpoints": ["/match?team=barca|real_madrid", "/logos", "/events?id=&slug="]})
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
    log(f"Bridge corriendo en el puerto {PORT} (fuente: ESPN) — equipos: {', '.join(TEAMS)}")
    server.serve_forever()
