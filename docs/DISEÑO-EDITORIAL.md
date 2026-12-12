# Diseño editorial de WorldLab

**Autoría del proyecto:** CdeCasurpie (César Aarón Perales Rosales). WorldLab es un proyecto personal independiente; las páginas de UTEC se usaron únicamente como referencias de diseño.

## Observación comparada

La comparación se basa en las copias locales entregadas, su HTML y sus hojas de estilo. No se evaluó el funcionamiento de los documentos y vídeos externos.

| Referencia | Decisión editorial observada | Aplicación a WorldLab |
|---|---|---|
| *MISI Locomotion Lab* | Portada en dos columnas, Georgia, papel claro y reglas finas. La retícula editorial separa el rótulo de sección de una columna de lectura de hasta 64 caracteres. La demo está precedida por un enunciado que dice qué observar. | Separar portada y lectura; usar una columna de texto acotada; introducir los controles de la demo con una tarea breve en vez de convertirlos en la presentación del proyecto. |
| *Meowdeling Barranco* | Alterna una portada visual, bloques de lectura en papel claro y un visor inmersivo. Secciones numeradas, un comparador con pie de figura y referencias separadas del manuscrito. | Numerar las secciones, dar pie a los diagramas y separar el espacio de la demostración del argumento técnico. No reproducir el logotipo, la afiliación, el manuscrito ni la paleta negra de la tesis. |
| Maqueta proporcionada | Portada blanca, navegación arriba a la derecha, título en tres líneas, firma breve, mosaico verde a la izquierda e icono a la derecha. | La maqueta manda sobre las otras referencias en la portada. Se usa el icono proporcionado, `#7ac22a` y la firma «César Perales»; los créditos conservan el nombre completo y el alias. |

## Arquitectura de la página

- **`/` — Proyecto.** Portada → resumen → demo → explicación. Seis capítulos desplegables siguen una consulta de la semilla 42 e incluyen figuras, comandos y resultados de validación.
- **`/atlas` — Atlas 2D.** Es el visor inicial de la sección Demo. El selector y la leyenda de la capa activa acompañan al mapa. Distingue la predicción, la captura y la comparación.
- **`/3d` — Explorador.** Se carga al seleccionarlo en el mismo recuadro. Usa controles flotantes y captura optativa del ratón. Ambos visores pueden abrirse en pestañas propias y ocupan todo su espacio disponible sin desplazar la página. El trazador CPU puede usar memoria compartida cuando el navegador la permite, también en el visor incrustado.

El navegador carga el atlas y las figuras de forma diferida. La animación de la portada respeta la preferencia de movimiento reducido. Las figuras técnicas se regeneran mediante [`tools/build_figures.py`](../tools/build_figures.py); los esquemas de etapas se construyen en HTML.

## Edición pública

GitHub Pages sirve la misma interfaz. Las consultas de mapas, puntos, cortes y volúmenes se procesan en un worker de Pyodide en vez de enviarse a un servidor. El worker descarga el JAR oficial desde Mojang y verifica su SHA‑1 antes de leer los parámetros de terreno. La vista de captura usa una región sintética generada en memoria; el atlas web clasifica biomas con una regla didáctica explícita. El motor y el oráculo Java locales conservan la tabla de biomas original y el acceso a copias Anvil.
