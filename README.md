# YutuFlaco

Ver, escuchar y guardar videos y música de YouTube, sin anuncios. Pensado para personas mayores: letra grande, pocos botones y todo dentro de la app.

**Descargar:** [YutuFlaco-Instalador.exe](https://github.com/Wiguuu/YutuFlaco/releases/latest/download/YutuFlaco-Instalador.exe) (Windows 10 / 11). Una vez instalado, se actualiza solo.

- Buscar con sugerencias, ideas por tema, por voz (Win+H) y canales favoritos
- Ver videos (mpv) y escuchar música, modo radio y listas completas
- Guardar video (H.264 para TV y pendrive, o máxima calidad), MP3 320 kbps con volumen parejo, o WAV
- Música ordenada por artista y álbumes numerados en su carpeta
- Copiar al pendrive con un botón: solo lo nuevo, y lo expulsa al terminar

## Para desarrollar

`bin/` (no está en el repo) lleva: `yt-dlp.exe`, `deno.exe`, `ffmpeg.exe`, `ffprobe.exe`, `mpv.exe`, `vulkan-1.dll` y `bin/portable_config/` (incluida).
Publicar una versión: subir `VERSION` en `app.py` y ejecutar `.\publicar.ps1`.

Herramientas de terceros que se distribuyen con sus propias licencias: [yt-dlp](https://github.com/yt-dlp/yt-dlp) (Unlicense), [FFmpeg](https://ffmpeg.org) (GPL), [mpv](https://mpv.io) (GPL), [Deno](https://deno.com) (MIT).

---

© 2026 **Wigu**. Todos los derechos reservados. El nombre YutuFlaco y el logo de Wigu no pueden usarse sin permiso.
YutuFlaco no está afiliado a YouTube ni a Google.
