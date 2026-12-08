# Guion técnico: cómo genera mundos Minecraft

**Objetivo:** que el espectador pueda explicar qué decide cada etapa y reproducir un subconjunto verificable. Abre con los tres mapas de WorldLab y un corte. Presenta [la charla de Henrik Kniberg](https://www.youtube.com/watch?v=ob3VwY4JyzE) como explicación histórica del cambio de 1.18; este experimento usa **Java 26.3**.

## 1. Una semilla no es una imagen

Empieza con semilla `42`, punto `(-17, 63, 16)`, luego cambia a `-1` y vuelve a `42`. Abre el inspector y activa la cuadrícula. Un bloque pertenece a un chunk de 16×16; `floor(-17/16)=-2` y el índice local es `15`, no `-1`. La semilla, la versión, la dimensión y el preset deben coincidir para reproducir la generación. `rng.py` enseña cómo mantener aritmética de 64 bits y crear flujos por nombre sin depender del orden en que se recorren los chunks.

## 2. De gradientes a campos continuos

En `noise.py`, sigue esta secuencia: enteros de una rejilla → gradientes → productos punto → mezcla suave → suma ponderada de octavas. Dos capas con frecuencias diferentes producen detalle a distintas escalas. Activa **Continentalidad**, luego **Erosión** y **Picos y valles**. No son texturas ni una receta directa de bloques; los valores alimentan funciones como las splines del relieve.

## 3. La densidad tiene tres ejes

Selecciona `Z=-1` y el corte en **Densidad**, con semilla `42`. Cambia **Relieve sin cuevas → Densidad final**. El color marca el signo: `d > 0` indica sólido antes de otras reglas. Un mismo `(X,Z)` puede cruzar la frontera más de una vez, por eso un mapa de alturas no puede describir una cueva o un arco. Explica `density.py`: nodos, referencias, splines y una rejilla de interpolación de `4×8×4` bloques en el preset normal. Cambiar la resolución horizontal del visor no cambia la semilla ni el campo, solo qué puntos se muestran.

## 4. Bioma, material y fluido son decisiones distintas

Vuelve a la capa **Bioma**. Compara Y `64` con Y `-32`. Señala las seis entradas cuantizadas y la selección por distancia a intervalos de clima. Las celdas guardadas son de `4×4×4`, incluso si otros sistemas consultan una frontera ajustada a nivel de bloque. Cambia a **Materiales didácticos** y muestra `surface.py`. No equivale a las reglas vanilla. Distingue:

- Cuevas de ruido: aparecen en el propio campo.
- Acuíferos: deciden fluidos y barreras en la geometría de Java. El visor Python solo coloca una lámina de agua exterior como aproximación.
- *Carvers*: hacen recortes después de la superficie dentro de `TERRAIN` en 26.3. No son equivalentes a bajar la altura de una columna.

## 5. Cómo se llena un chunk real

Esta secuencia resume el orden del motor en **26.3**, no el orden de los botones del visor:

`EMPTY → STRUCTURE_STARTS → STRUCTURE_REFERENCES → BIOMES → TERRAIN → FEATURES → INITIALIZE_LIGHT → LIGHT → SPAWN → FULL`

Una estructura puede influir en el terreno antes de que se coloquen sus piezas. Al acabar `TERRAIN` se inicializan las alturas definitivas; decoración posterior puede modificar los bloques y las alturas. La generación de vecindad es relevante para estructuras, features y empalmes con un mundo antiguo. Aquí conviene mostrar una captura, no afirmar que nuestras reglas ya regeneran esos bloques.

## 6. Comprobar, no solo parecerse

En **Comparar**, usa la captura de referencia Java y el punto `(-1, 64, -1)`. Mide el chunk. Distingue tres experimentos:

1. Python contra **densidad Java**, misma etapa: alturas y signo comparables.
2. Lector Python contra **regiones escritas y releídas por Java**: mismo archivo, comprobar su decodificación.
3. Predicción contra **mundo guardado**: aparecen diferencias por acuíferos, decoración, ediciones o configuración. No exigirle al modelo base que copie esos cambios.

Para mostrar una diferencia deliberada y clara, compara contra la demo **sintética** creada con `worldlab demo --edited …`. Etiquétala así en pantalla. Cierra enlazando a [`README.md`](../README.md), al informe de validación y al formato de exportación.

## Referencias para los cortes del video

- Kniberg: [etapas 6:11](https://youtu.be/ob3VwY4JyzE?t=371), [multinoise 21:44](https://youtu.be/ob3VwY4JyzE?t=1304), [ruido 3D 25:42](https://youtu.be/ob3VwY4JyzE?t=1542), [cuevas 30:04](https://youtu.be/ob3VwY4JyzE?t=1804), [biomas 33:20](https://youtu.be/ob3VwY4JyzE?t=2000).
- [MinecraftDocs: World Generation](https://minecraftdocs.dev/systems/worldgen/) y [Minecraft Wiki: World generation](https://minecraft.wiki/w/World_generation).
- Copias y procedencia en [`referencias/documentacion`](../referencias/documentacion/).
