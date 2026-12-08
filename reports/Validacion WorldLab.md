# Validación de WorldLab · Minecraft Java 26.3

## Qué se comparó

El cliente 26.3 instalado tiene SHA‑1 `e877b6a07acd633fb3bb475002175cec036e7b87`, cotejado con [Mojang](../referencias/mojang/26.3.version.json). Se usó Overworld normal, terreno nuevo, sin empalme con chunks antiguos ni influencia de estructuras. El ayudante Java carga registros y llama a funciones de cálculo y serialización. **No** arranca el juego ni un servidor de Minecraft.

### Generador Python contra funciones de Java

| Métrica | Resultado |
|---|---:|
| Semillas | `0`, `42`, `-1`, mínimo y máximo de I64 |
| Puntos y columnas del corpus | 850 (170 por semilla) |
| Salidas iniciales del RNG | 15/15 exactas |
| Signo de la densidad | 850/850 exactos |
| Primera Y sobre densidad positiva | 850/850 exactas |
| Campos de clima cuantizados | 5 100/5 100 exactos |
| Identificadores de bioma *quart* | 850/850 exactos |
| Error absoluto máximo de densidad del corpus | ≈ `1.19e-7` |
| Altura frente a `getBaseColumn`, **etapa distinta** | 848/850 exactas; error máximo 67 bloques |

La última fila no prueba una deficiencia en el lector: el terreno puramente por signo de densidad no usa el acuífero que Java aplica en esas columnas. Tampoco se cotejaron bloques de la decoración, superficie vanilla, estructuras o chunks heredados. La medida de biomas no garantiza todos los empates o todos los bordes fuera de este corpus.

El informe completo de coordenadas, tolerancias y resultados está en [`.build/oracle-26.3.json`](../.build/oracle-26.3.json). Para volver a generarlo:

```bash
.venv/bin/worldlab verify --samples 160 --seed 0 --seed 42 --seed=-1 \
  --seed=-9223372036854775808 --seed=9223372036854775807
```

### Capturas y visualizador

- Java generó cuatro chunks de **columnas base** en regiones negativas y positivas. Escribió con `SerializableChunkData` y `RegionFile`, reabrió la salida y calculó un SHA‑256 por chunk del contenido decodificado. Python coincidió en los cuatro hashes: 393 216 estados de bloque, 6 144 celdas *quart* de bioma y 4 096 valores de altura del conjunto observado. Esto verifica la lectura de esa muestra, no 393 216 bloques regenerados en Python.
- En ese recorte concreto alrededor de `(0,0)`, semilla 42, también coincidieron las 1 024 alturas `OCEAN_FLOOR` de Python con la captura base. Esto no contradice los dos desvíos en coordenadas de otras semillas del corpus más amplio.
- Las pruebas sintéticas cubren límites, propiedades de bloque, listas NBT heterogéneas, empaquetado que no cruza un `long`, versiones/códecs no compatibles, corrupción, errores transitorios y conservación de la revisión anterior. Una segunda revisión independiente detectó dos problemas en el lector y la caché que quedaron corregidos y cubiertos por regresiones.
- Chromium se ejecutó **sin `DISPLAY` ni `WAYLAND_DISPLAY`** en Arch/Hyprland. Se comprobó el mapa cargado, desplazamiento por teclado, zoom, coordenadas negativas, semilla extrema, corte, bioma, actualización de captura y diferencia en un chunk. [Captura del visor](../renders/visor.png).
- La exportación RLE se verificó para capas categóricas, origen negativo, semilla decimal y estados ausentes. El proyecto no necesita Roblox Studio para estas pruebas.

```bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/worldlab java-snapshot --cx -1 --cz -1 --size 2 .build/java-verificacion
env -u DISPLAY -u WAYLAND_DISPLAY .venv/bin/python tests/browser_e2e.py \
  --snapshot .build/java-verificacion --screenshot .build/visor-verificacion.png
```

La última prueba necesita el extra `.[test]` y Chromium de Playwright, o `--executable /ruta/a/chromium`. No usa el perfil de navegador del usuario ni escribe en sus partidas.

## Rendimiento en este equipo

Arch Linux, Intel i7‑1165G7, Python 3.14.8 y NumPy 2.5.5. Son mediciones locales, no presupuestos garantizados:

| Operación | Resultado |
|---|---:|
| Primera tesela HTTP de proceso frío | 493 ms (una medición) |
| Tesela sin caché / ya en caché | p95 de 231 ms / 0.91 ms (12 por caso) |
| Mapa denso de 128×128 columnas, todas las Y | 2.48–2.77 s (dos ventanas) |
| RSS máximo durante ese banco de pruebas | 180 MiB |
| Primera tesela pintada en Chromium | 1.95 s (una ejecución integral) |

Agrupar columnas densas redujo el tiempo mediano del mapa de 128×128 de 5.49 a 2.62 s. El objetivo tentativo de 2 s para ese mapa exacto **no** se alcanzó, por lo que el visor muestra teselas gruesas primero y refina el resto sin bloquear la navegación. Los perfiles antes y después están en [`.build/performance.json`](../.build/performance.json) y [`.build/performance-final.json`](../.build/performance-final.json). Para repetir: `.venv/bin/python tools/benchmark.py --tiles 12`.

## Renders

- [Altura](../renders/relieve.png)
- [Biomas](../renders/biomas.png)
- [Corte de densidad](../renders/corte-densidad.png)
- [Diferencias con la muestra Java](../renders/diferencias.png) (rayado fuera de la cobertura)
