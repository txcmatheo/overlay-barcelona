# Overlay Calendario FC Barcelona

Overlay para OBS que muestra automáticamente el partido del Barça (en vivo,
el próximo o el último jugado) en LaLiga, Champions League, Copa del Rey y
Supercopa de España. El diseño del bloque de competición (color, logo y
textura) cambia solo según en qué torneo esté jugando el equipo.

## Fuente de datos

- ESPN, endpoints públicos (no oficiales) de fútbol — sin API key.
- Se consultan las 4 competiciones (`esp.1`, `uefa.champions`,
  `esp.copa_del_rey`, `esp.super_cup`) y se combinan en un solo calendario.

El overlay prueba las fuentes en este orden, igual que el overlay del
Mundial, y usa la primera que responda:

1. `bridge.py` corriendo en tu máquina (`http://localhost:8001`)
2. `bridge.py` desplegado en Render (`BRIDGE_URL` en el HTML)
3. Fetch directo del navegador a ESPN
4. Proxies CORS públicos, como último recurso

## Correr localmente

```powershell
python bridge.py
```

Luego revisá:

- `http://localhost:8001/health`
- `http://localhost:8001/match`

Abrí `barca-overlay.html`. El overlay sondea el bridge local cada 15
segundos. Dejá la ventana de PowerShell abierta; cerrala con `Ctrl+C`.

## Desplegar en Render

1. Subí esta carpeta a un repo (GitHub/GitLab).
2. En Render, "New → Blueprint" y apuntá a `render.yaml`. No hace falta
   ninguna variable de entorno secreta.
3. Copiá la URL que te da Render (algo como
   `https://overlay-barca-bridge.onrender.com`) y pegala en
   `barca-overlay.html`, en la constante `BRIDGE_URL`.

## Escudos de los rivales (opcional, recomendado)

Por defecto los escudos de los equipos se cargan en vivo desde ESPN. Como
los rivales del Barça cambian cada semana, no vienen pre-descargados —
pero podés bajarlos vos con:

```powershell
python fetch_crests.py
```

Esto lee el calendario real de las 4 competiciones y guarda cada escudo
que aparece en `assets/crests/`, más un `assets/crests-manifest.js` que el
overlay usa automáticamente. Si un rival nuevo aparece más adelante en la
temporada (por ejemplo, un cruce de Champions que recién se define), el
overlay sigue funcionando: mientras no lo hayas vuelto a correr, usa el
link en vivo de ESPN para ese equipo puntual.

Convine correrlo cada tanto (por ejemplo, antes de cada jornada) con:

```powershell
python fetch_crests.py --force   # vuelve a bajar todo, por si algún club cambió de escudo
```

## Usar en OBS

Agregá `barca-overlay.html` como **Browser Source**. El fondo es
transparente, así que se puede superponer directamente sobre la señal.

## Archivos

| Archivo                  | Qué hace                                                     |
|----------------------------|----------------------------------------------------------------|
| `barca-overlay.html`       | El overlay en sí (HTML/CSS/JS, sin dependencias)               |
| `bridge.py`                | Proxy CORS + normalizador de datos de ESPN                     |
| `fetch_crests.py`          | Descarga local de escudos (opcional, mejora la confiabilidad)  |
| `assets/crests/`           | Escudos descargados (se genera al correr `fetch_crests.py`)    |
| `assets/crests-manifest.js`| Mapa equipo → escudo local (lo genera `fetch_crests.py`)       |
| `render.yaml`              | Config de despliegue en Render                                 |
| `requirements.txt`         | Sin dependencias externas (solo librería estándar)              |
