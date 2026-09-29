# Overlay Champions League — Grandes de Europa

Overlay para OBS, **separado** del de FC Barcelona / Real Madrid, que no
sigue a un equipo puntual: muestra **cualquier partido de UEFA Champions
League** en el que juegue alguno de los "grandes" de las 5 grandes ligas
(en vivo, el próximo o el último jugado). Si hay varios en simultáneo
(típico martes/miércoles de Champions), rota entre ellos.

## Equipos incluidos

Editables en `BIG_CLUBS`, tanto en `bridge.py` como en
`overlay-champions.html` (si cambiás la lista, cambiala en los dos
lados para que el fallback sin bridge también coincida):

| Liga | Equipos |
|---|---|
| LaLiga | Real Madrid, Barcelona, Atlético Madrid |
| Premier League | Manchester City, Manchester United, Liverpool, Arsenal, Chelsea, Tottenham |
| Bundesliga | Bayern Múnich, Borussia Dortmund, Bayer Leverkusen, RB Leipzig |
| Serie A | Juventus, Inter, Milan, Napoli |
| Ligue 1 | Paris Saint-Germain, Marsella, Mónaco |

No están hardcodeados por ID de ESPN: el bridge busca esos nombres en el
plantel de cada liga y resuelve los IDs solo, así que si en algún
momento agregás o sacás un equipo de la lista, no hace falta ir a buscar
ningún ID a mano.

## Fuente de datos

- ESPN, endpoints públicos (no oficiales) de fútbol — sin API key.
- El bridge le pregunta a ESPN el calendario de Champions de cada uno de
  esos equipos y los combina en una sola lista **sin duplicados** (si
  dos "grandes" se cruzan entre sí, el partido aparece una sola vez).

El overlay prueba las fuentes en este orden, y usa la primera que
responda:

1. `bridge.py` corriendo en tu máquina (`http://localhost:8002`)
2. `bridge.py` desplegado en Render (`BRIDGE_URL` en el HTML)
3. Fetch directo del navegador a ESPN
4. Proxies CORS públicos, como último recurso

## Correr localmente

```powershell
python bridge.py
```

Corre en el puerto **8002** (distinto al 8001 del overlay del Barça),
así podés tener los dos bridges abiertos al mismo tiempo si usás ambos
overlays juntos. Revisá:

- `http://localhost:8002/health`
- `http://localhost:8002/match`

Abrí `overlay-champions.html`. El overlay sondea el bridge local cada
15 segundos. Dejá la ventana de PowerShell abierta; cerrala con
`Ctrl+C`.

## Desplegar en Render

1. Subí esta carpeta a un repo (GitHub/GitLab) — puede ser el mismo
   repo del overlay del Barça, en otra carpeta, o uno aparte.
2. En Render, "New → Blueprint" y apuntá a `render.yaml`. No hace falta
   ninguna variable de entorno secreta.
3. Copiá la URL que te da Render (algo como
   `https://overlay-champions-bridge.onrender.com`) y pegala en
   `overlay-champions.html`, en la constante `BRIDGE_URL`.

## Usar en OBS

Agregá `overlay-champions.html` como **Browser Source** (fondo
transparente). Es un proyecto totalmente aparte del de Barça/Real
Madrid — podés tenerlo como una fuente más en la misma escena, o en una
escena distinta.

Los diseños de `overlay-partidos.html` y `overlay-champions.html` usan
`assets/broadcast-scoreboards.css`. Para conservar la apariencia en OBS,
mantené ese archivo y las imágenes de `assets/` junto a los HTML.
`preview-competiciones.html` muestra los cuatro marcadores con datos de ejemplo.

## Referencias visuales

- [LaLiga y Champions League 2026/27](https://www.footyheadlines.com/5646924529/official-26-27-tv-scoreboard-of-top-european-competitions.html): comparación de marcadores emitidos en septiembre de 2026.
- [Supercopa de España 2026](https://www.dailymotion.com/video/x9xklfy): captura de la final FC Barcelona–Real Madrid.
- [Copa del Rey 2025/26](https://a.espncdn.com/media/motion/2026/0205/ss_20260205_153716630_3359575/ss_20260205_153716630_3359575.jpg): captura del Betis–Atlético de febrero de 2026.

## Archivos

| Archivo                       | Qué hace                                                       |
|--------------------------------|------------------------------------------------------------------|
| `overlay-champions.html`       | El overlay en sí (HTML/CSS/JS, sin dependencias)                |
| `overlay-partidos.html`        | Marcadores de LaLiga, Champions, Supercopa y Copa               |
| `preview-competiciones.html`   | Vista previa local de los cuatro diseños por competición       |
| `assets/broadcast-scoreboards.css` | Estilos visuales compartidos por ambos overlays y la vista previa |
| `bridge.py`                    | Resuelve los "grandes" por nombre + proxy CORS + normalizador   |
| `render.yaml`                  | Config de despliegue en Render                                  |
| `requirements.txt`             | Sin dependencias externas (solo librería estándar)               |
| `assets/logochampions.png`     | Logo de la Champions usado en el tablero                        |
