"""Descarga local de escudos (crests) para el overlay del Barça.

Recorre el calendario real de las 4 competiciones (usando las mismas
funciones que ya usa bridge.py) y baja el escudo de cada equipo que
aparece — incluido el propio Barça — a assets/crests/<team_id>.<ext>.

También genera assets/crests-manifest.js, un mapa {team_id: ruta_local}
que el overlay carga con <script src="..."> (evita problemas de CORS/
fetch al abrir el HTML como archivo local, que sí ocurren con fetch()
a un .json local en algunos navegadores).

Uso:
    python fetch_crests.py            # baja solo lo que falte
    python fetch_crests.py --force    # vuelve a bajar todo

Requiere estar en la misma carpeta que bridge.py.
"""

import json
import mimetypes
import os
import sys
import urllib.error
import urllib.request

import bridge  # reutiliza COMPETITIONS, TEAM_ID y fetch_competition()

ASSETS_DIR = os.path.join(os.path.dirname(__file__), "assets", "crests")
MANIFEST_PATH = os.path.join(os.path.dirname(__file__), "assets", "crests-manifest.js")


def log(msg):
    print(msg, flush=True)


def collect_teams():
    """Recorre las 4 competiciones y junta todos los equipos únicos (id -> datos)."""
    teams = {}
    for slug in bridge.COMPETITIONS:
        try:
            events = bridge.fetch_competition(slug)
        except bridge.SourceError as exc:
            log(f"⚠️  {slug} falló, se omite: {exc}")
            continue
        for ev in events:
            for side in (ev["home"], ev["away"]):
                tid = side.get("id")
                if tid and side.get("logo") and tid not in teams:
                    teams[tid] = side
    return teams


def download(url, dest_path):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 overlay-barca/1.0"})
    with urllib.request.urlopen(request, timeout=15) as response:
        content_type = response.headers.get("Content-Type", "image/png")
        ext = mimetypes.guess_extension(content_type.split(";")[0].strip()) or ".png"
        if ext == ".jpe":
            ext = ".jpg"
        data = response.read()
    final_path = f"{dest_path}{ext}"
    with open(final_path, "wb") as f:
        f.write(data)
    return final_path


def main():
    force = "--force" in sys.argv
    os.makedirs(ASSETS_DIR, exist_ok=True)

    log("📅 Leyendo calendario real del Barça (LaLiga, Champions, Copa del Rey, Supercopa)...")
    teams = collect_teams()
    if not teams:
        log("❌ No se pudo leer ningún equipo. Revisá tu conexión e intentá de nuevo.")
        return

    log(f"🔎 {len(teams)} equipos encontrados en el calendario actual.")
    manifest = {}
    # si ya existe un manifest, lo mantenemos como base (por si algún equipo
    # de este run falla la descarga pero ya lo teníamos de una corrida anterior)
    if os.path.exists(MANIFEST_PATH) and not force:
        try:
            with open(MANIFEST_PATH, encoding="utf-8") as f:
                existing = f.read().split("=", 1)[1].strip().rstrip(";")
                manifest = json.loads(existing)
        except Exception:
            manifest = {}

    for tid, side in teams.items():
        existing_files = [f for f in os.listdir(ASSETS_DIR) if f.startswith(f"{tid}.")]
        if existing_files and not force:
            manifest[tid] = f"assets/crests/{existing_files[0]}"
            continue
        try:
            path = download(side["logo"], os.path.join(ASSETS_DIR, str(tid)))
            rel = os.path.relpath(path, os.path.dirname(__file__)).replace(os.sep, "/")
            manifest[tid] = rel
            log(f"  ✅ {side.get('name', tid)} → {rel}")
        except (urllib.error.URLError, urllib.error.HTTPError) as exc:
            log(f"  ⚠️  {side.get('name', tid)} falló: {exc}")

    with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
        f.write("// Generado por fetch_crests.py — no editar a mano\n")
        f.write("window.TEAM_CRESTS = " + json.dumps(manifest, ensure_ascii=False, indent=2) + ";\n")

    log(f"\n📦 Listo: {len(manifest)} escudos en assets/crests/, manifest en {MANIFEST_PATH}")
    log("   Corré este script de nuevo cada tanto (por ej. antes de cada jornada) para sumar rivales nuevos.")


if __name__ == "__main__":
    main()
