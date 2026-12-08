# Henrik Kniberg — Reinventing Minecraft world generation

- [Grabación oficial de Jfokus](https://www.youtube.com/watch?v=ob3VwY4JyzE) · 49:41. Ponente: Henrik Kniberg (Mojang). La descripción indica que se grabó en Estocolmo el 3 de mayo de 2022; publicación en YouTube: 8 de mayo de 2022. [Metadatos del vídeo](https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v=ob3VwY4JyzE&format=json).
- Contexto: rediseño del terreno y de los biomas de **Caves & Cliffs Part II (Java 1.18)**; no es documentación del motor Java 26.3. [Minecraft Wiki, cambios de 1.18](https://minecraft.wiki/w/Java_Edition_1.18?oldid=3880947#World_generation_2).
- Guía de visionado basada en los capítulos del vídeo, no una transcripción:
  - [6:11 — Etapas de generación del chunk](https://www.youtube.com/watch?v=ob3VwY4JyzE&t=371s): punto de partida para distinguir fases de generación de los estados concretos de una versión.
  - [13:00 — Perlin](https://www.youtube.com/watch?v=ob3VwY4JyzE&t=780s) y [17:23 — Ruido multioctava](https://www.youtube.com/watch?v=ob3VwY4JyzE&t=1043s): variación espacial continua y combinación de escalas. [Corroboración: Wiki, Randomness](https://minecraft.wiki/w/World_generation?oldid=3919909#Randomness).
  - [18:53 — Forma del terreno](https://www.youtube.com/watch?v=ob3VwY4JyzE&t=1133s) y [21:44 — Multinoise](https://www.youtube.com/watch?v=ob3VwY4JyzE&t=1304s): campos como continentalidad y erosión dan control sobre el relieve; las splines convierten esas señales en parámetros de forma. [Wiki, Splines](https://minecraft.wiki/w/World_generation?oldid=3919909#Splines).
  - [25:42 — Ruido 3D](https://www.youtube.com/watch?v=ob3VwY4JyzE&t=1542s) y [30:04 — Cuevas](https://www.youtube.com/watch?v=ob3VwY4JyzE&t=1804s): la densidad volumétrica permite voladizos y huecos a distintas alturas de una misma columna. [Wiki, 3D noise](https://minecraft.wiki/w/World_generation?oldid=3919909#3D_noise).
  - [33:20 — Sistema de biomas](https://www.youtube.com/watch?v=ob3VwY4JyzE&t=2000s) y [35:34 — Configuración](https://www.youtube.com/watch?v=ob3VwY4JyzE&t=2134s): selección de biomas por parámetros ambientales, no por un mapa plano que fija por sí solo el perfil del relieve. [Wiki, cambios de 1.18](https://minecraft.wiki/w/Java_Edition_1.18?oldid=3880947#World_generation_2).
- [Minecraft terrain generation in a nutshell](https://www.youtube.com/watch?v=CSa5O6knuwI) es otro vídeo del propio Kniberg; no debe confundirse con la charla de Jfokus.

No se descargó el vídeo ni se verificó una transcripción íntegra o un juego oficial de diapositivas.
