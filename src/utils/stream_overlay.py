"""
Stream overlay: the death counter as a web page for an OBS Browser Source.

OBS shows the page with a truly transparent background (no green screen), and
it keeps showing while the overlay window is hidden from the player's own
screen ("Hide From My Screen"). The page asks for the counts a few times a
second and plays the chosen effect when a death counts.

Only this PC can open it (it listens on 127.0.0.1), it serves nothing but the
counter, and it runs only while turned on. Pure standard library, like the
phone remote.
"""

from __future__ import annotations

import json
import socket
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PySide6.QtCore import QObject

from src.overlay.designs import png_bytes, render_png
from src.overlay.designs.drawing import picture_pixmap
from src.overlay.effects import splash
from src.overlay.look import OverlayLook
from src.ui.skulls import SKULL_BODY, skull_pixmap
from src.utils.logger import get_logger

logger = get_logger(__name__)

DEFAULT_PORT = 8766
_PORT_TRIES = 10
_IMAGE_TYPES = {".webp": "image/webp", ".png": "image/png"}  # else a JPEG

PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>DUDC Overlay</title>
<style>
  html, body { margin: 0; background: transparent; overflow: hidden; }
  #card { display: inline-block; box-sizing: border-box; padding: 12px 16px;
          font-family: "Segoe UI", sans-serif; line-height: 1.15; }
  .line { white-space: nowrap; }
  #card { position: relative; isolation: isolate; }
  /* The player's picture: Opacity fades it, not the text. */
  #image { position: absolute; inset: 0; z-index: -1; border-radius: inherit;
           background: center / cover no-repeat; }
  #count { display: flex; align-items: center; gap: 10px; font-weight: 800; }
  #skull { display: none; }
  /* When a death counts: the same as src/overlay/effects.py; the card stays still. */
  .pop { animation: pop var(--ms) ease-in-out; }
  @keyframes pop { 50% { transform: scale(.82); } }
  .shake { animation: shake var(--ms) linear; }
  @keyframes shake { 8% { transform: translateX(3%); } 25% { transform: translateX(-2.3%); }
                     42% { transform: translateX(1.7%); } 58% { transform: translateX(-1.2%); }
                     75% { transform: translateX(.7%); } 92% { transform: translateX(-.2%); } }
  .glow { animation: glow var(--ms) ease-in-out; }
  @keyframes glow { 50% { filter: brightness(1.6) drop-shadow(0 0 10px #ff5468); } }
  #blood { position: absolute; left: 50%; top: 50%; height: auto; opacity: 0;
           width: min(100%, 200vh); transform: translate(-50%, -50%); pointer-events: none; }
  .blood { animation: blood var(--ms) ease-out; }
  @keyframes blood { 0% { opacity: 1; transform: translate(-50%, -50%) scale(.5); }
                     25% { transform: translate(-50%, -50%) scale(1); } 50% { opacity: 1; }
                     100% { opacity: 0; transform: translate(-50%, -46%) scale(1); } }
  .hidden { display: none !important; }
  #frame { display: block; }
</style></head>
<body>
<div id="card">
  <div id="image" class="hidden"></div>
  <div id="content">
  <img id="frame" class="hidden" alt="">
  <div id="above"><div id="game" class="line"></div><div id="boss" class="line"></div></div>
  <div id="count" class="line"><img id="skull" alt=""><span id="text"></span></div>
  <div id="below"><div id="caption" class="line"></div><div id="stats" class="line"></div>
    <div id="own" class="line"></div></div>
  </div>
  <img id="blood" alt="">
</div>
<script>
let last = "", lastNumber = null, lastCounting = "", lastSkull = "", lastFrame = "", lastImage = "";
async function tick() {
  try {
    const response = await fetch("/state", {cache: "no-store"});
    const s = await response.json();
    const key = JSON.stringify(s);
    if (key !== last) { last = key; render(s); }
  } catch (e) { /* the app is closed: try again */ }
  setTimeout(tick, 250);
}
function show(id, on, text) {
  const el = document.getElementById(id);
  el.classList.toggle("hidden", !on);
  if (text !== undefined) el.textContent = text;
  return el;
}
function playEffect(s) {
  // A higher number of the same thing: a death. Another game or setting isn't.
  const died = lastNumber !== null && s.counting === lastCounting && s.number > lastNumber;
  lastNumber = s.number; lastCounting = s.counting;
  const blood = document.getElementById("blood");
  if (s.effect === "blood" && !blood.src) blood.src = "/blood.png";  // ready for the first one
  if (!died || s.effect === "none") return;
  const el = s.effect === "blood" ? blood : document.getElementById("content");
  el.className = ""; void el.offsetWidth;
  el.style.setProperty("--ms", s.effect_ms + "ms");
  el.className = s.effect;
}
function render(s) {
  const card = document.getElementById("card");
  const frame = document.getElementById("frame");
  card.classList.toggle("hidden", !s.active);
  if (!s.active) return;
  card.style.background = s.card || "transparent";
  card.style.boxShadow = s.border ? "inset 0 0 0 1px " + s.border : "none";
  const image = show("image", s.image);
  image.style.opacity = s.opacity;
  if (s.image !== lastImage) {
    lastImage = s.image;
    image.style.backgroundImage = s.image ? "url(/image?v=" + s.image + ")" : "none";
  }
  card.style.borderRadius = (s.radius || 0) + "px";
  card.style.padding = s.padding + "px " + Math.round(s.padding * (s.frame ? 1 : 1.2)) + "px";
  // A drawn design comes as one picture, the same as on the overlay window.
  frame.classList.toggle("hidden", !s.frame);
  if (s.frame) {
    for (const id of ["above", "count", "below"]) show(id, false);
    frame.style.opacity = s.art_opacity;
    frame.style.maxWidth = `calc(100vw - ${2 * s.padding}px)`;
    frame.style.maxHeight = `calc(100vh - ${2 * s.padding}px)`;
    if (s.frame !== lastFrame) { lastFrame = s.frame; frame.src = "/frame.png?v=" + s.frame; }
    playEffect(s);
    return;
  }
  for (const id of ["above", "count", "below"]) show(id, true);
  card.style.textAlign = s.align;
  card.style.fontFamily = s.font || "Segoe UI, sans-serif";
  // "outline": a solid black edge (8 directions); "true": a soft shadow.
  const edge = [[2,0],[-2,0],[0,2],[0,-2],[1.5,1.5],[-1.5,1.5],[1.5,-1.5],[-1.5,-1.5]]
    .map(([x, y]) => `${x}px ${y}px 0 #000`).join(", ");
  card.style.textShadow = s.shadow === "outline" ? edge
    : (s.shadow === true || s.shadow === "true") ? "0 0 6px rgba(0,0,0,.9), 0 0 2px #000"
    : "none";
  for (const line of s.lines) {
    const id = line.id, el = show(id, s.show[id] && s[id], s[id]);
    el.style.color = line.color; el.style.fontWeight = id === "game" ? 600 : 400;
    el.style.fontSize = line.px + "px";
    if (id === "caption") el.style.letterSpacing = "2px";
    document.getElementById(line.above ? "above" : "below").append(el);  // in this order
  }
  const count = document.getElementById("count");
  count.style.justifyContent = {left: "flex-start", center: "center", right: "flex-end"}[s.align];
  count.style.fontWeight = s.bold ? 800 : 500;
  count.style.letterSpacing = s.spacing + "px";
  document.getElementById("text").innerHTML = s.count_html;
  const skull = document.getElementById("skull");
  skull.style.display = s.show.skull ? "block" : "none";
  if (s.show.skull && s.skull !== lastSkull) {
    lastSkull = s.skull; skull.src = "/skull.png?v=" + s.skull;
  }
  skull.style.height = s.skull_px + "px";
  playEffect(s);
}
tick();
</script>
</body></html>
"""


class ExclusiveHTTPServer(ThreadingHTTPServer):
    """
    A server that refuses a port another program already uses. Python's
    default allows sharing it on Windows, and then the *other* program
    answers (e.g. a second copy of the app shows its counter in OBS).
    """

    allow_reuse_address = False

    def server_bind(self) -> None:
        exclusive = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)  # Windows only
        if exclusive is not None:
            self.socket.setsockopt(socket.SOL_SOCKET, exclusive, 1)
        super().server_bind()


class StreamOverlay(QObject):
    """
    Shows the overlay's look as a web page. :meth:`show` is all it takes: the
    pictures the page needs are made here, only when they change.
    """

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._server: ThreadingHTTPServer | None = None
        self._lock = threading.Lock()
        self._state: dict[str, object] = {"active": False}
        self._skull_png = b""
        self._frame_png = b""
        self._blood_png = b""
        self._frame_key = ""  # the design picture made last
        self._files: dict[str, Path] = {}  # served as they are, read when asked for

    @property
    def running(self) -> bool:
        return self._server is not None

    def url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}/" if self._server else ""

    def start(self, port: int = DEFAULT_PORT) -> None:
        """Serve on this PC only (tries the next ports if one is taken). Raises OSError."""
        if self._server is not None:
            return
        handler = _handler_for(self)
        last_error: OSError | None = None
        for candidate in range(port, port + _PORT_TRIES):
            try:
                self._server = ExclusiveHTTPServer(("127.0.0.1", candidate), handler)
                break
            except OSError as exc:
                last_error = exc
        if self._server is None:
            raise last_error or OSError("no free port")
        self._server.daemon_threads = True
        threading.Thread(
            target=self._server.serve_forever, name="StreamOverlay", daemon=True
        ).start()
        logger.info("Stream overlay serving on %s", self.url())

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
            logger.info("Stream overlay stopped")

    def show(self, look: OverlayLook, active: bool) -> None:
        """Show this look on the page, or nothing if not ``active``. Free while stopped."""
        if not self.running:
            return
        before, state = self.state(), look.stream_state(active)
        skull_png = frame_png = None
        if state["skull"] != before.get("skull"):
            own = picture_pixmap(look.design_style.picture("skull"), look.skull_px, 2.0)
            skull_png = png_bytes((own or skull_pixmap(
                look.number, look.skull_px, SKULL_BODY, look.text_color, 2.0)).toImage())
        if state["frame"] and state["frame"] != self._frame_key:
            self._frame_key = state["frame"]
            frame_png = render_png(
                look.design, look.count_style.word, look.number,
                skull=look.show_skull, style=look.design_style, lines=look.stream_lines(),
            )
        files = {}
        if state["image"]:
            files["/image"] = Path(look.bg_image)
        with self._lock:
            self._state, self._files = state, files
            self._skull_png = skull_png or self._skull_png
            self._frame_png = frame_png or self._frame_png

    def file(self, path: str) -> tuple[bytes, str]:
        """The picture file served at ``path`` and its type; no bytes if there's none."""
        with self._lock:
            file = self._files.get(path)
        try:
            body = file.read_bytes() if file else b""
        except OSError:
            body = b""
        return body, _IMAGE_TYPES.get(file.suffix.lower(), "image/jpeg") if file else ""

    def state(self) -> dict[str, object]:
        with self._lock:
            return dict(self._state)

    def frame_png(self) -> bytes:
        with self._lock:
            return self._frame_png

    def blood_png(self) -> bytes:
        with self._lock:  # drawn once, when the page first asks for it
            self._blood_png = self._blood_png or png_bytes(splash())
            return self._blood_png

    def skull_png(self) -> bytes:
        with self._lock:
            return self._skull_png


def _handler_for(overlay: StreamOverlay) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "DUDC"
        timeout = 5

        def log_message(self, *_args) -> None:  # noqa: D102 - keep the app log clean
            pass

        def _send(self, body: bytes, content_type: str) -> None:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _from_this_pc(self) -> bool:
            """Only OBS on this PC: a web page renamed to 127.0.0.1 (DNS rebinding) is refused."""
            host = self.headers.get("Host", "")
            port = self.server.server_address[1]
            return host in ("", f"127.0.0.1:{port}", f"localhost:{port}")

        def do_GET(self) -> None:  # noqa: N802 - http.server API
            path = self.path.split("?", 1)[0]
            if not self._from_this_pc():
                self.send_error(HTTPStatus.FORBIDDEN)
            elif path == "/":
                self._send(PAGE.encode("utf-8"), "text/html; charset=utf-8")
            elif path == "/state":
                self._send(json.dumps(overlay.state()).encode("utf-8"), "application/json")
            elif path == "/skull.png" and overlay.skull_png():
                self._send(overlay.skull_png(), "image/png")
            elif path == "/blood.png":
                self._send(overlay.blood_png(), "image/png")
            elif path == "/frame.png" and overlay.frame_png():
                self._send(overlay.frame_png(), "image/png")
            else:
                body, content_type = overlay.file(path)
                if body:
                    self._send(body, content_type)
                else:
                    self.send_error(HTTPStatus.NOT_FOUND)

    return Handler
