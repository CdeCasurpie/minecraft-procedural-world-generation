# WorldLab · Minecraft Java 26.3

Visualizador interactivo y motor de generación en Python para explicar el Overworld por capas. La referencia es el [cliente oficial 26.3](referencias/mojang/26.3.version.json), no el `.jar` de SKlauncher. El programa no abre Minecraft, no pide credenciales y no modifica partidas.

![Vista del visor con predicción, captura y diferencia](renders/visor.png)

## Abrir el visor en esta máquina

```bash
cd /home/cesar/Documentos/Proyectos/MinecraftWorldGeneration
.venv/bin/worldlab serve --snapshot .build/java-reference --open
```

Abre **http://127.0.0.1:8765** si `xdg-open` no lanza el navegador. `Ctrl+C` detiene el servidor. `--port 0` elige un puerto libre. En otra máquina:

```bash
python -m venv .venv
.venv/bin/pip install -e .
.venv/bin/worldlab prepare
.venv/bin/worldlab serve --open
```

`prepare` lee los registros del cliente oficial instalado y guarda la tabla climática en `~/.cache/worldlab/`. Para ese comando, `verify` y `java-snapshot` hace falta **JDK 25+** en `PATH` y las bibliotecas locales de Minecraft. Si el juego está en otro sitio, usa `--jar` con el cliente y `--climate` para elegir la ubicación de la tabla. El visor, los renders y el motor Python no ejecutan Java. El modo Captura funciona sin JAR ni tabla.

### Explorar en 3D

Pulsa **Explorar en 3D** en el encabezado del atlas. Mantiene la semilla y abre en el chunk del punto inspeccionado (o del centro si no hay selección). Para partir de un punto concreto: **http://127.0.0.1:8765/3d?seed=42&x=-17&z=16**. Pulsa **Entrar al mundo**.

| Control | Acción |
|---|---|
| `WASD` o flechas · `C` | Moverse · correr |
| Ratón · rueda | Mirar · ajustar distancia en tercera persona |
| `Espacio` | Saltar; mientras vuelas, subir |
| `F` o doble `Espacio` | Activar/desactivar el vuelo |
| `Shift` | Descender en vuelo |
| `V` · `R` · `Esc` | Cambiar cámara · volver al inicio · liberar el ratón |

Si el navegador no captura el ratón, mantén pulsado y arrastra para mirar. La demo necesita WebGL 2; el atlas 2D sigue disponible sin él. La cápsula tiene colisiones con el volumen de bloques, no solo con un mapa de alturas. La misma paleta didáctica se usa en el corte y en 3D: piedra/pizarra profunda por profundidad y nieve, grava, arena o césped según altitud y bioma. Se van cargando chunks al desplazarte. La demo es **terreno predicho**, no un cliente de Minecraft ni un visor 3D de capturas.

![Cápsula en vuelo sobre terreno generado en WebGL](renders/visor-3d.png)

En esa misma vista pulsa **P** o el botón de modo para alternar entre **Viewport WebGL** y **Path tracer CPU** sin cambiar de posición. El segundo dibuja sombras, luz indirecta y agua con reflejo y refracción aproximados. Trabaja en baja resolución y mejora la imagen al detenerte. Puedes [abrir directamente en modo CPU](http://127.0.0.1:8765/3d?seed=42&x=-17&z=16&renderer=cpu), incluso si WebGL no está disponible. [Captura del path tracer](renders/pathtracer.png).

### Los tres modos

| Modo | Qué hace |
|---|---|
| **Generar** | Teselas al mover el mapa, cambiar de semilla o hacer zoom. Capa de altura, material, bioma, seis campos de clima, picos y valles, o densidad a una Y. Puedes alternar relieve sin cuevas, densidad final y materiales didácticos. |
| **Captura** | Muestra bloques, biomas y alturas guardados de una **copia** Anvil. Puede mostrar árboles, construcciones y ediciones porque lee lo que ya existe; no los vuelve a generar. |
| **Comparar** | Vistas sincronizadas y diferencia con signo, `Python − captura`. El inspector mide cuántas columnas coinciden dentro del chunk elegido. Es un diagnóstico visual, no una prueba de paridad entre distintas etapas. |

Arrastra o usa las flechas, acerca con la rueda o `+`, e inspecciona con clic o `Enter` sobre el mapa. El corte permite fijar **X o Z**, cambiar el rango de Y y alternar entre bloques y densidad. Las coordenadas, el chunk, el índice local y la región se muestran en el inspector. Los píxeles representan muestras separadas por el paso que indica la interfaz, no necesariamente bloques contiguos.

### Capturas reales: solo lectura

Con Minecraft cerrado, copia el mundo a otro directorio y abre **la copia**:

```bash
.venv/bin/worldlab serve --snapshot /ruta/a/copia-del-mundo --open
```

El lector admite Overworld Java 26.3 (`DataVersion=5023`), chunks `full`, `.mca` internos con zlib, paletas y los cuatro mapas de altura definitivos. Busca `dimensions/minecraft/overworld/region/` o `region/`. No interpreta entidades, POI, capas de luz, versiones antiguas, `.mcc` externos ni códecs alternativos. Los estados sin datos se distinguen del aire.

Para refrescar, crea una **nueva copia estable** y actualiza un enlace simbólico de confianza que hayas pasado a `--snapshot`; luego pulsa **Recargar captura**. Conserva las copias anteriores mientras el visor pueda usarlas. La recarga verifica las regiones modificadas antes de cambiar de revisión. No apunta a un mundo abierto ni muestra ediciones que estén solo en RAM.

Para repetir la prueba sin una partida:

```bash
.venv/bin/worldlab demo .build/demo-local
.venv/bin/worldlab java-snapshot --seed 42 --cx -1 --cz -1 --size 2 .build/java-local
.venv/bin/worldlab serve --snapshot .build/java-local
```

`demo` genera datos **sintéticos**. `java-snapshot` muestrea columnas base auténticas de 26.3, las guarda con el serializador de Minecraft y compara la lectura de Python con Java por SHA‑256. **No** son partidas jugables ni chunks que hayan pasado por todas las fases de generación.

## Etapas del código

| Módulo | Responsabilidad |
|---|---|
| [`worldlab/core.py`](worldlab/core.py) | Semillas I64, coordenadas negativas, grids, tipos de altura y estados de disponibilidad. |
| [`worldlab/reference.py`](worldlab/reference.py), [`java/`](worldlab/java/) | Verificar el JAR por SHA‑1, leer recursos locales y consultar funciones de Java de forma aislada. |
| [`worldgen/rng.py`](worldlab/worldgen/rng.py), [`noise.py`](worldlab/worldgen/noise.py) | Xoroshiro, flujos por nombre, gradientes, Perlin y octavas. |
| [`worldgen/density.py`](worldlab/worldgen/density.py), [`terrain.py`](worldlab/worldgen/terrain.py) | Operaciones, splines, referencias, interpolación de celdas 4×8×4, volumen y altura de densidad. |
| [`worldgen/biomes.py`](worldlab/worldgen/biomes.py), [`surface.py`](worldlab/worldgen/surface.py) | Clima en rejilla *quart*, selección por distancia a intervalos y paleta didáctica separada. |
| [`anvil/`](worldlab/anvil/) | NBT, empaquetado de paletas, regiones y adaptador de captura. |
| [`service.py`](worldlab/service.py), [`server.py`](worldlab/server.py), [`tiles.py`](worldlab/tiles.py), [`static/`](worldlab/static/) | Selección de fuente, servidor local, caché y visualizador. Solo la interfaz corre en JavaScript. |
| [`voxels.py`](worldlab/voxels.py), [`sandbox.mjs`](worldlab/static/sandbox.mjs), [`motion.mjs`](worldlab/static/motion.mjs) | Volúmenes generados en Python, malla local de bloques y controles/colisiones de la cápsula. |
| [`render.py`](worldlab/render.py), [`export.py`](worldlab/export.py), [`compare.py`](worldlab/compare.py) | PNG, teselas de datos independientes del motor y métricas con máscara. |

En Overworld normal 26.3, Python reimplementa el grafo de relieve, densidad y cuevas de ruido en un mundo nuevo sin adaptación a estructuras. El color del mapa y la capa de materiales **no** son `MaterialSystem` de Minecraft. La predicción no simula acuíferos locales, tallado por *carvers*, estructuras, decoración, vetas, actualización de mundos antiguos ni dimensiones adicionales. Para biomas, una coincidencia en rejilla *quart* no equivale al resultado de `BiomeManager` a nivel de bloque; los empates se resuelven por orden de tabla, no con el R-tree de Java.

## Verificar y exportar

```bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/worldlab verify --samples 160 --seed 0 --seed 42 --seed=-1 \
  --seed=-9223372036854775808 --seed=9223372036854775807
.venv/bin/worldlab point --x -17 --y 63 --z 16
.venv/bin/worldlab render --x -64 --z -1 --step 1 --layer slice_density \
  --width 128 --scale 3 .build/corte-local.png
.venv/bin/worldlab export --x -16 --z -16 --width 16 --height 16 --step 1 \
  --stage material --layer surface .build/tesela-local.json
```

- [Resultados de validación](reports/Validacion%20WorldLab.md) y [renders](renders/).
- [Pruebas y arquitectura de la demo 3D](docs/3D.md).
- [Guion técnico de YouTube](docs/VIDEO.md).
- [Contrato de exportación y ruta de port a Roblox](docs/ROBLOX.md).
- [Fuentes archivadas](referencias/documentacion/README.md), [notas del JAR](research_notes/Generaci%C3%B3n%20de%20mundos%20Minecraft/instalacion.md) y [Worldsmith](referencias/worldsmith/) como referencia externa. Su objetivo es 26.2; **no** es una dependencia del motor.

No publiques el JAR ni la caché de registros extraídos. Los colores y la interfaz no incorporan texturas de Mojang. Herramienta no afiliada a Mojang ni Microsoft.
