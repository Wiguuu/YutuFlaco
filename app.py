# YutuFlaco — © Wigu. Todos los derechos reservados.
import ctypes, importlib.machinery, itertools, json, logging, os, platform, queue, re, shutil, subprocess, sys, threading, time, urllib.parse, urllib.request
from collections import deque
from logging.handlers import RotatingFileHandler
import socket

# Siempre IPv4 primero: en algunos Windows/routers el IPv6 está roto y cada conexión se queda esperando
# hasta agotar el tiempo (el navegador lo esquiva solo; Python no).
_getaddrinfo = socket.getaddrinfo
socket.getaddrinfo = lambda *a, **k: [r for r in _getaddrinfo(*a, **k) if r[0] == socket.AF_INET] or _getaddrinfo(*a, **k)
from concurrent.futures import ThreadPoolExecutor
import webview

VERSION = "3.1.3"
REPO = "Wiguuu/YutuFlaco"  # releases de GitHub de donde se actualiza sola
EXE_RELEASE = "YutuFlaco.exe"

FROZEN = getattr(sys, "frozen", False)
BASE = os.path.dirname(sys.executable if FROZEN else os.path.abspath(__file__))
BIN = os.path.join(BASE, "bin")
os.environ["PATH"] = BIN + os.pathsep + os.environ["PATH"]  # yt-dlp encuentra ffmpeg y deno
YTDLP, MPV = os.path.join(BIN, "yt-dlp.exe"), os.path.join(BIN, "mpv.exe")
RECURSOS = getattr(sys, "_MEIPASS", BASE)
NO_WINDOW = subprocess.CREATE_NO_WINDOW
SUAVE = NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS  # las descargas no ponen lento el PC
PIPE_MPV = r"\\.\pipe\yutuflaco"
# Opciones de mpv desde la app (no desde mpv.conf) para que las mejoras lleguen con la actualización automática
# Certificados de Windows en vez de los propios de yt-dlp: con antivirus que revisan HTTPS (Avast, Kaspersky...)
# los de yt-dlp fallan y YouTube "no conecta", aunque el navegador ande bien.
MPV_OPC = ["--af=lavfi=[dynaudnorm=f=200:g=11]",  # volumen parejo: nada suena muy fuerte ni muy bajito
           "--ytdl-raw-options-append=compat-options=no-certifi", "--ytdl-raw-options-append=force-ipv4="]
MPV_VIDEO = ["--window-maximized=yes", "--save-position-on-quit=yes", "--hwdec=auto-safe"]  # ventana normal con su X; retoma donde quedó

_buf = ctypes.create_unicode_buffer(260)
ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, _buf)  # Escritorio real (aunque esté en OneDrive)
CARPETA = os.path.join(_buf.value, "YutuFlaco Descargas")
MUSICA, VIDEOS = os.path.join(CARPETA, "Música"), os.path.join(CARPETA, "Videos")
AUDIO_EXT = (".mp3", ".wav", ".m4a", ".opus", ".flac")


class _Mem(ctypes.Structure):
    _fields_ = [("len", ctypes.c_ulong), ("carga", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in
                                                                       ("total", "libre", "a", "b", "c", "d", "e")]


_m = _Mem(len=ctypes.sizeof(_Mem))
ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(_m))
# ponytail: heurística simple (RAM y núcleos); si un PC se traba, bajar a 720p aquí
PC_DEBIL = _m.total < 6 * 1024**3 or (os.cpu_count() or 1) <= 2
ALTO_MAX = 720 if PC_DEBIL else 1080

CARPETA_APP = os.path.join(os.environ["APPDATA"], "YutuFlaco")
DATOS = os.path.join(CARPETA_APP, "datos.json")
REGISTRO = os.path.join(CARPETA_APP, "registro.txt")  # errores, para poder arreglarlos a distancia

os.makedirs(CARPETA_APP, exist_ok=True)
logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                    handlers=[RotatingFileHandler(REGISTRO, maxBytes=1_000_000, backupCount=1, encoding="utf-8")])
log = logging.getLogger("yutuflaco")
log.setLevel(logging.INFO)
sys.excepthook = lambda t, v, tb: log.error("Error no controlado", exc_info=(t, v, tb))
threading.excepthook = lambda a: log.error("Error en hilo %s", a.thread.name if a.thread else "?",
                                           exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
try:
    datos = json.load(open(DATOS, encoding="utf-8"))
except Exception:
    datos = {}
for k, v in {"historial": [], "calidad": "compatible", "zoom": 1.0, "recientes": [], "formato": "mp3"}.items():
    datos.setdefault(k, v)


def guardar():
    os.makedirs(os.path.dirname(DATOS), exist_ok=True)
    json.dump(datos, open(DATOS, "w", encoding="utf-8"), ensure_ascii=False)


def limpio(nombre):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", nombre).strip(" .")[:60] or "Lista"


COMUN = ["--compat-options", "no-certifi", "--force-ipv4", "--no-playlist", "--newline", "--ffmpeg-location", BIN, "--replace-in-metadata", "uploader", r" - Topic$", ""]
# Volumen parejo entre canciones + ID3v2.3 (radios de auto antiguas no leen ID3v2.4)
AUDIO_PP = "ExtractAudio+ffmpeg_o:-af loudnorm=I=-14:TP=-1.5:LRA=11"
MUSICA_ARGS = ["-f", "ba", "-x", "--sponsorblock-remove", "music_offtopic"]  # quita la charla de los videoclips
FORMATOS = {
    # H.264 + AAC: se ve en cualquier TV, radio con pantalla y PC antiguo
    "compatible": ["-f", "bv*+ba/b", "-S", "vcodec:h264,res:1080,acodec:aac", "--merge-output-format", "mp4"],
    "maxima": ["-f", "bv*+ba/b", "-S", "res,vcodec:vp9", "--merge-output-format", "mp4"],
    "mp3": MUSICA_ARGS + ["--audio-format", "mp3", "--audio-quality", "320K", "--ppa", AUDIO_PP + " -id3v2_version 3",
                          "--embed-metadata", "--ppa", "Metadata+ffmpeg_o:-id3v2_version 3"],
    "wav": MUSICA_ARGS + ["--audio-format", "wav", "--ppa", AUDIO_PP],
}


def salida(tipo, lista, n):
    """Música ordenada por artista; listas y álbumes en su propia carpeta y numerados."""
    raiz = VIDEOS if tipo in ("compatible", "maxima") else MUSICA
    if lista:
        return ["-P", os.path.join(raiz, limpio(lista)), "-o", f"{n:02d} - %(title).80B.%(ext)s"]
    if raiz == MUSICA:
        return ["-P", raiz, "-o", "%(artist,uploader).50B/%(title).90B.%(ext)s"]
    return ["-P", raiz, "-o", "%(title).90B.%(ext)s"]


def ytdlp(args, flags=NO_WINDOW, **kw):
    return subprocess.Popen([YTDLP, *args], creationflags=flags, text=True, encoding="utf-8", errors="replace", **kw)


# Búsquedas dentro del programa con la librería de yt-dlp: no arranca un .exe por cada búsqueda (en PC antiguo
# eso son varios segundos). La librería es bin/yt-dlp.zip, que se actualiza sola; si falta, se usa la incluida.
LIB_YTDLP = os.path.join(BIN, "yt-dlp.zip")
if os.path.exists(LIB_YTDLP + ".new"):  # la versión nueva bajada la vez anterior se aplica antes de importarla
    os.replace(LIB_YTDLP + ".new", LIB_YTDLP)


class _YtdlpDelZip(importlib.machinery.PathFinder):
    @classmethod
    def find_spec(cls, nombre, path=None, target=None):
        if nombre.split(".")[0] == "yt_dlp":
            return super().find_spec(nombre, path or [LIB_YTDLP], target)


if os.path.exists(LIB_YTDLP):
    sys.meta_path.insert(0, _YtdlpDelZip)
try:
    import yt_dlp
except ImportError:
    yt_dlp = None


def ytjson(url, fin=None):
    if yt_dlp:
        try:
            with yt_dlp.YoutubeDL({"extract_flat": True, "quiet": True, "no_warnings": True, "playlistend": fin,
                                   "socket_timeout": 15, "compat_opts": {"no-certifi"},
                                   "source_address": "0.0.0.0"}) as y:
                return y.sanitize_info(y.extract_info(url, download=False)) or {}
        except Exception as e:
            log.warning("Búsqueda falló (%s): %s", url, e)
            return {}
    p = ytdlp(["--flat-playlist", "-J", *(["--playlist-end", str(fin)] if fin else []), url],
              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return json.loads(p.communicate()[0] or "{}")


def js(fn, *args):
    if webview.windows:
        webview.windows[0].evaluate_js(f"{fn}(...{json.dumps(args)})")


def tarjeta(e):
    if e.get("ie_key") == "YoutubeTab" or str(e.get("id", "")).startswith(("PL", "OLAK", "RD")):
        fotos = e.get("thumbnails") or [{}]
        return {"tipo": "lista", "url": "https://www.youtube.com/playlist?list=" + e["id"], "titulo": e.get("title") or "",
                "canal": e.get("channel") or e.get("uploader") or "", "foto": fotos[-1].get("url", "")}
    if len(str(e.get("id", ""))) != 11:
        return None  # canales y otras cosas
    return {"tipo": "video", "url": "https://www.youtube.com/watch?v=" + e["id"], "titulo": e.get("title") or "",
            "canal": e.get("channel") or e.get("uploader") or "", "canal_url": e.get("channel_url") or "",
            "duracion": e.get("duration"), "foto": f"https://i.ytimg.com/vi/{e['id']}/hqdefault.jpg"}


def tarjetas(info):
    return [t for t in map(tarjeta, info.get("entries") or ([info] if info.get("id") else [])) if t]


# ---------- descargas en cola, una a la vez ----------
cola = queue.Queue()


ids = itertools.count(1)


def trabajador():
    while True:
        d = cola.get()
        js("descarga", d["id"], 0)
        p = ytdlp(COMUN + FORMATOS[d["tipo"]] + salida(d["tipo"], d.get("lista"), d.get("n", 0)) + [d["url"]], SUAVE,
                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        ultimas = deque(maxlen=12)
        for linea in p.stdout:
            ultimas.append(linea.rstrip())
            if m := re.search(r"\[download\]\s+([\d.]+)%", linea):
                js("descarga", d["id"], float(m.group(1)))
            elif "[ExtractAudio]" in linea or "[Merger]" in linea:
                js("descarga", d["id"], 100, "Terminando…")
        ok = p.wait() == 0
        if not ok:
            log.error("Falló descarga %s (%s):\n%s", d["url"], d["tipo"], "\n".join(ultimas))
        js("descargaFin", d["id"], ok, cola.qsize())


threading.Thread(target=trabajador, daemon=True).start()


# ---------- archivos y pendrive ----------
def archivos():
    res = []
    for raiz, _, nombres in os.walk(CARPETA):
        for n in nombres:
            if n.endswith((".part", ".ytdl", ".temp", ".tmp")):
                continue
            ruta = os.path.join(raiz, n)
            rel = os.path.relpath(ruta, CARPETA)
            musica = n.lower().endswith(AUDIO_EXT)
            if not rel.startswith(("Música" + os.sep, "Videos" + os.sep)):
                rel = os.path.join("Música" if musica else "Videos", rel)
            partes = rel.split(os.sep)
            st = os.stat(ruta)
            res.append({"ruta": ruta, "rel": rel, "nombre": os.path.splitext(n)[0], "musica": musica,
                        "grupo": partes[1] if len(partes) > 2 else "", "bytes": st.st_size, "fecha": st.st_mtime})
    return sorted(res, key=lambda a: -a["fecha"])


def pendrives():
    k32, res = ctypes.windll.kernel32, []
    mask = k32.GetLogicalDrives()
    for i in range(26):
        letra = f"{chr(65 + i)}:\\"
        if mask >> i & 1 and k32.GetDriveTypeW(letra) == 2:  # 2 = extraíble
            nombre, fs = ctypes.create_unicode_buffer(261), ctypes.create_unicode_buffer(261)
            if k32.GetVolumeInformationW(letra, nombre, 261, None, None, None, fs, 261):
                res.append({"letra": letra, "nombre": nombre.value or "Pendrive", "fs": fs.value,
                            "libre": shutil.disk_usage(letra).free})
    return res


def plan_copia(letra, fs):
    """Solo lo que falta en el pendrive (por nombre y tamaño): lo ya copiado no se vuelve a copiar."""
    copiar, grandes = [], 0
    for a in archivos():
        dst = os.path.join(letra, a["rel"])
        if os.path.exists(dst) and os.path.getsize(dst) == a["bytes"]:
            continue
        if fs.upper() == "FAT32" and a["bytes"] >= 4 * 1024**3:
            grandes += 1  # FAT32 no acepta archivos de 4 GB o más
            continue
        copiar.append((a["ruta"], dst, a["bytes"]))
    return copiar, grandes


# ---------- actualización automática ----------
def version(v):
    return tuple(int(x) for x in re.findall(r"\d+", v))


def actualizar_app():
    """Primero la app (rápido): si se cierra pronto, igual alcanza a bajar la versión nueva."""
    exe = sys.executable
    try:
        os.remove(exe + ".old")
    except OSError:
        pass
    try:
        # /releases/latest redirige a /releases/tag/vX.Y.Z (sin el límite de 60 consultas/hora de la API)
        ultima = urllib.request.urlopen(f"https://github.com/{REPO}/releases/latest", timeout=15).geturl()
        if "/tag/" not in ultima or version(ultima.rsplit("/", 1)[1]) <= version(VERSION):
            return
        urllib.request.urlretrieve(f"https://github.com/{REPO}/releases/latest/download/{EXE_RELEASE}", exe + ".new")
        os.replace(exe, exe + ".old")  # Windows permite renombrar un .exe en uso
        os.replace(exe + ".new", exe)
        log.info("Actualizada de %s a %s; se usa al volver a abrir", VERSION, ultima.rsplit("/", 1)[1])
        js("aviso", "Hay una versión nueva de YutuFlaco. Se usará la próxima vez que lo abra. 🎉")
    except Exception as e:
        log.warning("No se pudo buscar actualización: %s", e)  # sin internet: se intenta la próxima vez


def actualizar_libreria():
    """Mantiene bin/yt-dlp.zip a la par de yt-dlp.exe; la nueva se aplica al volver a abrir."""
    p = ytdlp(["--version"], stdout=subprocess.PIPE)
    ver = p.communicate()[0].strip()
    if ver and (ver != datos.get("ytdlp_zip") or not os.path.exists(LIB_YTDLP)):
        try:
            urllib.request.urlretrieve("https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp", LIB_YTDLP + ".new")
            datos["ytdlp_zip"] = ver
            guardar()
        except Exception as e:
            log.warning("No se pudo bajar la librería de yt-dlp: %s", e)


def actualizar():
    if FROZEN:
        actualizar_app()
    ytdlp(["-U"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).wait()  # YouTube cambia seguido
    actualizar_libreria()
    subprocess.run([os.path.join(BIN, "deno.exe"), "upgrade"], creationflags=NO_WINDOW, capture_output=True)


# ---------- API que usa la pantalla ----------
class Api:
    musica = video = None
    pipe = PIPE_MPV
    cola_musica = []

    def inicio(self):
        return {k: datos[k] for k in ("historial", "calidad", "zoom", "recientes", "formato")} |             {"familia": datos.get("familia", {}), "version": VERSION, "debil": PC_DEBIL}

    def familia(self):
        """Favoritos y mensaje que la familia elige a distancia (familia.json en GitHub). Sin internet: lo último visto."""
        try:
            url = f"https://raw.githubusercontent.com/{REPO}/main/familia.json"
            datos["familia"] = json.loads(urllib.request.urlopen(url, timeout=8).read().decode("utf-8"))
            guardar()
        except Exception as e:
            log.warning("No se pudo leer familia.json: %s", e)
        return datos.get("familia", {})

    def sugerir(self, texto):
        try:
            url = "https://suggestqueries.google.com/complete/search?client=firefox&ds=yt&hl=es&q=" + urllib.parse.quote(texto)
            crudo = urllib.request.urlopen(url, timeout=4).read()
            try:
                return json.loads(crudo.decode("utf-8"))[1][:6]
            except UnicodeDecodeError:
                return json.loads(crudo.decode("latin-1"))[1][:6]
        except Exception:
            return []

    def buscar(self, texto, modo="videos"):
        texto = texto.strip()
        if texto.startswith("http"):
            info = ytjson(texto)
            return {"items": tarjetas(info), "lista": info.get("title") if info.get("entries") else None}
        datos["historial"] = [texto] + [h for h in datos["historial"] if h.lower() != texto.lower()][:7]
        guardar()
        if modo == "listas":
            info = ytjson("https://www.youtube.com/results?sp=EgIQAw%253D%253D&search_query="
                          + urllib.parse.quote_plus(texto), 20)
        else:
            info = ytjson("ytsearch20:" + texto)
        if not info:
            raise ConnectionError("sin respuesta de YouTube")  # la pantalla muestra "Intentar de nuevo"
        return {"items": tarjetas(info), "lista": None}

    def recomendaciones(self):
        """Una fila para el inicio: más de lo último que buscó."""
        h = datos["historial"][:1]
        return [{"titulo": f"Más de “{h[0]}”", "items": tarjetas(ytjson("ytsearch8:" + h[0]))[:8]}] if h else []

    def _recordar(self, item):
        """Lo que vio o escuchó aparece en el inicio para volver a ponerlo con un clic."""
        if item.get("url", "").startswith("http"):
            datos["recientes"] = [item] + [r for r in datos["recientes"] if r["url"] != item["url"]][:11]
            guardar()

    def ver(self, item):
        self.detener()
        self._recordar(item)
        if self.video and self.video.poll() is None:
            self.video.kill()
        self.video = subprocess.Popen([MPV, *MPV_OPC, *MPV_VIDEO, f"--ytdl-format=bv*[height<={ALTO_MAX}]+ba/b", item["url"]], creationflags=NO_WINDOW)

    def _sonar(self, items):
        """Reproduce una cola de canciones (solo audio). La pantalla consulta estado() cada segundo."""
        self.detener()
        self.cola_musica = list(items)
        self.pipe = PIPE_MPV + f"-{os.getpid()}-{next(ids)}"  # propio de esta reproducción: nunca se cruza con otro mpv
        self.musica = subprocess.Popen([MPV, *MPV_OPC, "--no-video", "--force-window=no", "--input-ipc-server=" + self.pipe,
                                        *[i["url"] for i in items]], creationflags=NO_WINDOW)
        return items

    def escuchar(self, item):
        """Suena al tiro y después siguen canciones parecidas (como YouTube), sin que la música se corte."""
        self._recordar(item)
        self._sonar([item])
        threading.Thread(target=self._parecidas, args=(self.musica, item), daemon=True).start()
        return [item]

    def _parecidas(self, proceso, item):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(item["url"]).query)
        if "v" not in q:
            return
        vid = q["v"][0]
        mas = [t for t in tarjetas(ytjson(f"https://www.youtube.com/watch?v={vid}&list=RD{vid}", 30))
               if t["tipo"] == "video" and t["url"] != item["url"]]
        if proceso is not self.musica:
            return  # ya eligió otra cosa
        for _ in range(40):  # esperar a que mpv esté listo para recibir órdenes
            if proceso is not self.musica or self._mpv("get_property", "idle-active"):
                break
            time.sleep(0.5)
        if proceso is not self.musica:
            return
        try:  # todo por una sola conexión: abrir el pipe muchas veces seguidas falla
            with open(self.pipe, "w") as f:
                for t in mas:
                    f.write(json.dumps({"command": ["loadfile", t["url"], "append"]}) + "\n")
            self.cola_musica += mas
        except OSError as e:
            log.warning("No se pudieron agregar canciones parecidas: %s", e)

    def escuchar_lista(self, items, desde=0):
        return self._sonar(items[desde:] + items[:desde])

    def cola(self):
        return self.cola_musica

    def estado(self):
        p = self.musica
        if not p or p.poll() is not None:
            return None
        props = ("playlist-pos", "time-pos", "duration", "pause", "volume", "playlist-count")
        r = {}
        try:
            with open(self.pipe, "r+b", buffering=0) as f:
                for i, prop in enumerate(props):
                    f.write(json.dumps({"command": ["get_property", prop], "request_id": i}).encode() + b"\n")
                for linea in f:  # mpv también manda eventos por aquí: se ignoran
                    ev = json.loads(linea)
                    if "request_id" in ev:
                        r[props[ev["request_id"]]] = ev.get("data")
                        if len(r) == len(props):
                            break
        except (OSError, ValueError):
            return {"cargando": True}
        return r

    def _mpv(self, *cmd):
        try:
            with open(self.pipe, "w") as f:
                f.write(json.dumps({"command": list(cmd)}) + "\n")
            return True
        except OSError:
            return False

    def pausa(self):
        self._mpv("cycle", "pause")

    def siguiente(self):
        self._mpv("playlist-next")

    def anterior(self):
        self._mpv("playlist-prev")

    def ir_a(self, n):
        self._mpv("set_property", "playlist-pos", n)

    def saltar(self, segundos):
        self._mpv("set_property", "time-pos", segundos)

    def volumen(self, cambio):
        self._mpv("add", "volume", cambio)

    def detener(self):
        if self.musica and self.musica.poll() is None:
            self.musica.kill()
        self.musica = None

    def descargar(self, item, tipo, lista=None, n=0):
        i = next(ids)
        cola.put({"id": i, "url": item["url"], "tipo": datos["calidad"] if tipo == "video" else tipo, "lista": lista, "n": n})
        return i

    def descargar_lista(self, items, tipo, lista):
        return [self.descargar(it, tipo, lista, n) for n, it in enumerate(items, 1)]

    def diagnostico(self):  # 5 toques en "© Wigu" abajo a la izquierda
        diagnostico(self)

    def error(self, texto):
        log.error("Pantalla: %s", texto)

    def ajuste(self, clave, valor):
        if clave in ("calidad", "zoom", "formato"):
            datos[clave] = valor
            guardar()

    def voz(self):
        """Abre el dictado de Windows (Win+H): escribe en la búsqueda lo que la persona dice."""
        k = ctypes.windll.user32.keybd_event
        k(0x5B, 0, 0, 0), k(0x48, 0, 0, 0), k(0x48, 0, 2, 0), k(0x5B, 0, 2, 0)

    def biblioteca(self):
        return archivos()

    def borrar(self, ruta):  # a la Papelera, por si fue un error
        if os.path.abspath(ruta).startswith(CARPETA):
            subprocess.run(["powershell", "-NoProfile", "-Command",
                            "Add-Type -AssemblyName Microsoft.VisualBasic; [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile("
                            "$args[0], 'OnlyErrorDialogs', 'SendToRecycleBin')", ruta], creationflags=NO_WINDOW)

    def carpeta(self):
        os.startfile(CARPETA)

    def pendrives(self):
        return pendrives()

    def copiar(self, letra):  # pywebview ya llama cada método en su propio hilo
        fs = next((d["fs"] for d in pendrives() if d["letra"] == letra), "")
        copiar, grandes = plan_copia(letra, fs)
        total = sum(c[2] for c in copiar)
        if total > shutil.disk_usage(letra).free:
            return js("copiaFin", False, "No cabe todo en el pendrive. Borre algo del pendrive o use uno más grande.")
        hecho = 0
        try:
            for i, (src, dst, _) in enumerate(copiar, 1):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with open(src, "rb") as a, open(dst + ".tmp", "wb") as b:
                    while trozo := a.read(4 * 1024 * 1024):
                        b.write(trozo)
                        hecho += len(trozo)
                        js("copia", hecho / max(total, 1) * 100, i, len(copiar))
                os.replace(dst + ".tmp", dst)
        except OSError:
            return js("copiaFin", False, "Se interrumpió la copia. ¿Sacó el pendrive? Conéctelo y vuelva a intentar.")
        # Expulsar con seguridad para que lo puedan sacar sin miedo
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        f"(New-Object -ComObject Shell.Application).Namespace(17).ParseName('{letra[:2]}').InvokeVerb('Eject')"],
                       creationflags=NO_WINDOW)
        msg = f"¡Listo! Se copiaron {len(copiar)} archivos. Ya puede sacar el pendrive." if copiar else \
            "El pendrive ya tenía todo. Ya puede sacarlo."
        if grandes:
            msg += f" ({grandes} video(s) muy grandes no caben en este tipo de pendrive.)"
        js("copiaFin", True, msg)


def diagnostico(api):
    """Revisa lo que suele faltar en Windows recortados (MiniOS, etc.) y deja todo en registro.txt."""
    import ssl, email.utils, datetime
    r = []

    def paso(nombre, f):
        t = time.time()
        try:
            r.append(f"OK    {nombre}: {f()} ({time.time() - t:.1f}s)")
        except Exception as e:
            r.append(f"FALLA {nombre}: {type(e).__name__}: {e} ({time.time() - t:.1f}s)")
        log.info("Diagnóstico paso: %s", r[-1])  # queda anotado aunque un paso siguiente se pegue

    def abrir(url, ctx=None):
        return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=15, context=ctx)

    def hora():
        servidor = email.utils.parsedate_to_datetime(abrir("https://github.com").headers["Date"])
        dif = abs((datetime.datetime.now(datetime.timezone.utc) - servidor).total_seconds())
        return f"diferencia {dif:.0f} s" + ("  <-- ¡LA HORA DEL PC ESTÁ MAL!" if dif > 300 else "")

    def certifi_ctx():
        import certifi
        return ssl.create_default_context(cafile=certifi.where())

    r.append(f"YutuFlaco {VERSION} | {platform.platform()} | RAM {_m.total / 1024**3:.1f} GB | {os.cpu_count()} núcleos")
    r.append(f"Librería yt-dlp: {getattr(yt_dlp, '__file__', 'no disponible')}")
    log.info("Diagnóstico empezó")

    def conectar(familia):
        import socket
        ip = socket.getaddrinfo("www.youtube.com", 443, familia, socket.SOCK_STREAM)[0][4]
        socket.create_connection(ip[:2], timeout=8).close()
        return ip[0]
    paso("YouTube por IPv4", lambda: conectar(__import__("socket").AF_INET))
    paso("YouTube por IPv6", lambda: conectar(__import__("socket").AF_INET6))
    paso("Hora del PC", hora)
    paso("GitHub (certificados de Windows)", lambda: abrir("https://github.com").status)
    paso("YouTube (certificados de Windows)", lambda: abrir("https://www.youtube.com").status)
    paso("YouTube (certificados propios)", lambda: abrir("https://www.youtube.com", certifi_ctx()).status)
    paso("Miniaturas de YouTube (certificados de Windows)", lambda: abrir("https://i.ytimg.com/vi/jNQXAC9IVRw/default.jpg").status)
    paso("Buscar dentro del programa", lambda: f"{len(api.buscar('cumbia chilena')['items'])} resultados")
    paso("yt-dlp.exe", lambda: subprocess.run([YTDLP, "--version"], capture_output=True, text=True, timeout=60,
                                              creationflags=NO_WINDOW).stdout.strip() or "no respondió")

    def buscar_exe():
        p = subprocess.run([YTDLP, "--compat-options", "no-certifi", "--flat-playlist", "--print", "title", "ytsearch2:cumbia chilena"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90, creationflags=NO_WINDOW)
        if p.returncode:
            raise RuntimeError(p.stderr.strip()[-400:])
        return p.stdout.strip().replace("\n", " | ")
    paso("Buscar con yt-dlp.exe", buscar_exe)
    paso("ffmpeg.exe", lambda: subprocess.run([os.path.join(BIN, "ffmpeg.exe"), "-version"], capture_output=True, text=True,
                                              timeout=30, creationflags=NO_WINDOW).stdout.split("\n")[0])
    paso("deno.exe", lambda: subprocess.run([os.path.join(BIN, "deno.exe"), "--version"], capture_output=True, text=True,
                                            timeout=30, creationflags=NO_WINDOW).stdout.split("\n")[0])
    log.info("DIAGNÓSTICO\n" + "\n".join(r))
    os.startfile(REGISTRO)  # se abre en el Bloc de notas para copiarlo


if __name__ == "__main__":
    log.info("Inicio YutuFlaco %s | %s | RAM %.1f GB | %s núcleos | PC débil: %s", VERSION, platform.platform(),
             _m.total / 1024**3, os.cpu_count(), PC_DEBIL)
    log.info("Librería yt-dlp: %s", getattr(yt_dlp, "__file__", "no disponible (usa yt-dlp.exe)"))
    for d in (MUSICA, VIDEOS):
        os.makedirs(d, exist_ok=True)
    # ponytail: cierra todo mpv.exe (no solo el nuestro); si la app se cayó, así no queda música sonando sin control
    subprocess.run(["taskkill", "/F", "/IM", "mpv.exe"], creationflags=NO_WINDOW, capture_output=True)
    api = Api()
    if "--prueba" in sys.argv:  # autodiagnóstico: YutuFlaco.exe --prueba → revisa todo y abre el resultado en el Bloc de notas
        diagnostico(api)
        sys.exit()
    webview.create_window("YutuFlaco", os.path.join(RECURSOS, "ui.html"), js_api=api, width=1280, height=860,
                          min_size=(900, 650), background_color="#0b1626", maximized=True)
    threading.Thread(target=actualizar, daemon=True).start()
    webview.start()
    api.detener()
