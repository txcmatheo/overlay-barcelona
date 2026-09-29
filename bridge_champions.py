"""Free CORS bridge for the "Champions League — grandes de Europa" overlay.

Source: ESPN's public (unofficial) soccer endpoints — no API key required.
A diferencia de bridge.py de overlay-barca (que sigue a UN equipo puntual
en varias competiciones), este bridge sigue a un GRUPO de equipos grandes
de las 5 grandes ligas (LaLiga, Premier League, Bundesliga, Serie A,
Ligue 1) pero SOLO en la UEFA Champions League, y devuelve todos sus
partidos combinados (sin duplicados) para que el overlay muestre
cualquier cruce relevante — no uno fijo.

Los equipos no están hardcodeados por ID: se resuelven por nombre contra
la lista de equipos de cada liga en ESPN (resolve_big_teams), así que si
ESPN cambia un ID no rompe nada. El resultado se cachea unas horas.
"""

import json
import os
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("PORT", 8002))
ESPN_BASE = "https://site.api.espn.com/apis/site/v2/sports/soccer"
AR_TZ = timezone(timedelta(hours=-3))
CACHE_SECONDS = 8
TEAMS_CACHE_SECONDS = 6 * 3600  # los planteles/nombres casi no cambian
_cache = {}

UCL_SLUG = "uefa.champions"
UCL_META = {"key": "ucl", "name": "UEFA Champions League",
            "primary": "#0e1a4b", "secondary": "#00308f", "accent": "#8fd3ff"}

# ── "Grandes" de cada una de las 5 grandes ligas ──
# Editá esta lista a gusto: alcanza con que el nombre aparezca (parcial,
# sin tildes) en el displayName que usa ESPN para ese equipo. Podés sacar
# o agregar equipos según a quién le quieras seguir la pista.
BIG_CLUBS = {
    "esp.1": ["Real Madrid", "Barcelona", "Atletico Madrid"],
    "eng.1": ["Manchester City", "Manchester United", "Liverpool", "Arsenal", "Chelsea", "Tottenham"],
    "ger.1": ["Bayern Munich", "Borussia Dortmund", "Bayer Leverkusen", "RB Leipzig"],
    "ita.1": ["Juventus", "Inter Milan", "AC Milan", "Napoli"],
    "fra.1": ["Paris Saint-Germain", "Marseille", "Monaco"],
}

_big_teams_cache = None  # (timestamp, {team_id: {id, name, abbr, league}})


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
        "Accept": "application/json", "User-Agent": "Mozilla/5.0 overlay-champions/1.0"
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


def norm(text):
    """Sin tildes/mayúsculas, para comparar nombres sin depender de cómo
    los escriba ESPN exactamente (ej. 'Bayern München' vs 'Bayern Munich')."""
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")
    return text.lower().strip()


def resolve_big_teams(force=False):
    """Resuelve BIG_CLUBS (nombres) a IDs reales de ESPN, consultando el
    plantel de cada una de las 5 ligas. Se cachea varias horas."""
    global _big_teams_cache
    now = time.time()
    if not force and _big_teams_cache and now - _big_teams_cache[0] < TEAMS_CACHE_SECONDS:
        return _big_teams_cache[1]

    registry = {}
    for league_slug, names in BIG_CLUBS.items():
        try:
            data = get_json(f"{ESPN_BASE}/{league_slug}/teams?limit=40",
                             f"teams-{league_slug}", ttl=TEAMS_CACHE_SECONDS)
        except SourceError as exc:
            log(f"⚠️  no pude traer el plantel de {league_slug}: {exc}")
            # si falla pero había una versión vieja cacheada, seguimos con esa
            if _big_teams_cache:
                registry.update({k: v for k, v in _big_teams_cache[1].items() if v["league"] == league_slug})
            continue
        teams = (((data.get("sports") or [{}])[0].get("leagues") or [{}])[0].get("teams") or [])
        for entry in teams:
            team = entry.get("team") or {}
            tid = team.get("id")
            display = team.get("displayName") or team.get("name") or ""
            nd = norm(display)
            for candidate in names:
                nc = norm(candidate)
                if nc and (nc in nd or nd in nc):
                    registry[str(tid)] = {
                        "id": tid, "name": display,
                        "abbr": team.get("abbreviation") or (team.get("shortDisplayName") or "")[:4],
                        "logo": team.get("logo") or (team.get("logos") or [{}])[0].get("href"),
                        "league": league_slug,
                    }
                    break

    _big_teams_cache = (now, registry)
    faltantes = sum(len(v) for v in BIG_CLUBS.values()) - len(registry)
    log(f"🏆 equipos grandes resueltos: {len(registry)} "
        f"({', '.join(sorted(t['name'] for t in registry.values()))})"
        + (f" — ⚠️ {faltantes} nombre(s) de BIG_CLUBS no matchearon ningún equipo" if faltantes > 0 else ""))
    return registry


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


def fetch_team_logo(team_id):
    if not team_id:
        return None
    if team_id in _team_logo_cache:
        return _team_logo_cache[team_id]
    href = None
    try:
        url = f"{ESPN_BASE}/{UCL_SLUG}/teams/{team_id}"
        data = get_json(url, f"teaminfo-{team_id}")
        team = data.get("team") or {}
        href = team.get("logo") or (team.get("logos") or [{}])[0].get("href")
    except SourceError:
        href = None
    _team_logo_cache[team_id] = href
    return href


def normalize_event(event):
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
            logo = fetch_team_logo(team_id)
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
        "competitionSlug": UCL_SLUG,
        "competitionKey": UCL_META["key"],
        "competitionName": UCL_META["name"],
        "theme": {"primary": UCL_META["primary"], "secondary": UCL_META["secondary"], "accent": UCL_META["accent"]},
        "home": side(home),
        "away": side(away),
    }


def fetch_team_matches(team_id):
    url = f"{ESPN_BASE}/{UCL_SLUG}/teams/{team_id}/schedule?fixture=true"
    data = get_json(url, f"schedule-{team_id}")
    events = data.get("events") or []
    return [normalize_event(ev) for ev in events]


def all_big_matches():
    registry = resolve_big_teams()
    matches = {}
    errors = []
    for tid in registry:
        try:
            for m in fetch_team_matches(tid):
                matches[m["id"]] = m  # dedupe: si dos "grandes" se cruzan, el partido aparece una sola vez
        except SourceError as exc:
            errors.append(f"{registry[tid]['name']}: {exc}")
            log(f"⚠️  {registry[tid]['name']} falló: {exc}")
    return list(matches.values()), errors, registry


def fetch_competition_logo():
    cache_key = "logo-ucl"
    cached = _cache.get(cache_key)
    if cached and time.time() - cached[0] < 3600:
        return cached[1]
    try:
        url = f"{ESPN_BASE}/{UCL_SLUG}/scoreboard"
        data = get_json(url, f"scoreboard-{UCL_SLUG}")
        href = (data.get("leagues") or [{}])[0].get("logos", [{}])[0].get("href")
        _cache[cache_key] = (time.time(), href)
        return href
    except SourceError:
        return None


def espn_key_events(match_id):
    cache_key = f"events-{match_id}"
    cached = _cache.get(cache_key)
    now = time.time()
    if cached and now - cached[0] < CACHE_SECONDS:
        return cached[1]
    url = f"{ESPN_BASE}/{UCL_SLUG}/summary?event={match_id}"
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
                matches, errors, registry = all_big_matches()
                self.send_json({
                    "matches": matches,
                    "teams": [t["name"] for t in registry.values()],
                    "_debug": {"count": len(matches), "teams": len(registry), "errors": errors},
                })
            elif path == "/logos":
                self.send_json({"logos": {"ucl": fetch_competition_logo()}})
            elif path == "/events":
                match_id = (qs.get("id") or [None])[0]
                if not match_id:
                    self.send_json({"error": "falta el parámetro id"}, 400)
                else:
                    self.send_json({"events": espn_key_events(match_id)})
            elif path in ("/", "/health"):
                matches, errors, registry = all_big_matches()
                self.send_json({"status": "ok", "provider": "espn", "free": True,
                                 "count": len(matches), "teams": len(registry), "tokenRequired": False,
                                 "endpoints": ["/match", "/logos", "/events?id="]})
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
    resolve_big_teams()  # resuelve los IDs al arrancar para que el primer /match ya sea rápido
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    log(f"Bridge de Champions corriendo en el puerto {PORT} (fuente: ESPN)")
    server.serve_forever()
