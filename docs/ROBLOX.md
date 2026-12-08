# Exportación y port a Roblox/Luau

El primer paso no necesita portar ruido, NBT ni Java. Exporta una tesela de altura, bioma o material desde Python con `worldlab export`. Los datos usan IDs de bloque/bioma, no texturas.

## `worldlab-tile/1`

- `origin: [x,z]` es la coordenada de la primera muestra. `size: [ancho,alto]` y `step` definen la rejilla. La fila cambia con Z, la columna con X y **X avanza primero**. En Luau, convierte `x/z` a `x/z` locales y usa Y como vertical.
- `source` distingue predicción y captura. `version`, `dimension`, `stage`, `layer` y `y` describen la salida. `seed` es **texto decimal** si la fuente es predicción; no lo conviertas directamente a `number` en Luau.
- `palette` es una lista de nombres para bioma y material. En altura es `null`. Para altura, `heightmap` identifica el predicado y el entero es la primera Y libre, no la Y del último bloque.
- `runs` sigue el orden de filas. Cada registro es `[longitud, estado, valor]`: para una paleta, `valor` es un índice **desde 0** (`+1` al indexar una tabla Luau); para altura, es el entero directamente. Si el estado no es `0`, el valor puede ser `null` y debe ignorarse. Los estados son `0=presente`, `1=ausente`, `2=incompleto`, `3=no soportado`, `4=corrupto`, `5=no disponible`.
- La suma de las longitudes debe ser `ancho × alto`. Valida longitudes, tamaños, estado e índice antes de dibujar. No rellenes muestras ausentes como aire ni como Y=0.

## Ruta recomendada

1. **Primero, consumir teselas generadas fuera de Roblox.** Haz un mapa 2D o mallas por tesela y un catálogo propio de materiales. No crees una `Part` por bloque.
2. **Medir** en el dispositivo objetivo: bytes y memoria por tesela, tiempo de construcción, latencia de cambio de cámara. Usa niveles de detalle, presupuestos de memoria y cancelación de resultados obsoletos.
3. Si luego necesitas regenerar **desde la semilla**, porta primero `rng.py`: overflow, rotaciones, sumas con acarreo y multiplicación de 64 bits mediante dos palabras de 32. Comprueba los mismos vectores de prueba en Java, Python y Luau, incluyendo negativos y los máximos de I64.
4. Porta Perlin y el grafo de densidad en módulos separados. Revalida redondeos cerca de cero y bordes negativos. Si el resultado discrepa, mide antes de optimizar. `math.noise` y `Random.new` no son sustitutos del algoritmo de Java.
5. Solo después integra un renderer 3D o trabajo paralelo con `Actor`, si el perfil de rendimiento lo justifica. Conserva la ruta de teselas precalculadas como alternativa.

Este proyecto exporta mapas 2D (por capa); **no** exporta todavía mallas, volúmenes en un formato Roblox ni un juego en Roblox Studio.
