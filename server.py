# Meri Awaaz - local server
# Text ko natural Indian awaaz (Microsoft Neural voices, free) me MP3 banata hai.
import asyncio, json, os, re, socket, threading, uuid, webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

import edge_tts

HERE = os.path.dirname(os.path.abspath(__file__))
ALLOWED_VOICES = {
    "hi-IN-SwaraNeural", "en-IN-NeerjaNeural", "en-IN-NeerjaExpressiveNeural",
    "hi-IN-MadhurNeural", "en-IN-PrabhatNeural",
}
JOBS = {}


def split_text(text, limit=1500):
    """Lambe text ko sentences ke hisaab se chhote tukdon me baantna."""
    text = re.sub(r"[ \t]+", " ", text).strip()
    sentences = re.findall(r"[^.!?।॥\n]+[.!?।॥]*|\n+", text)
    chunks, cur = [], ""
    for s in sentences:
        s = s.strip()
        if not s:
            continue
        while len(s) > limit:
            cut = s.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            if cur:
                chunks.append(cur); cur = ""
            chunks.append(s[:cut]); s = s[cut:].strip()
        if len(cur) + len(s) + 1 > limit:
            chunks.append(cur); cur = s
        else:
            cur = (cur + " " + s).strip()
    if cur:
        chunks.append(cur)
    return chunks


async def synth_chunk(chunk, voice, rate, pitch):
    for attempt in range(4):
        try:
            data = bytearray()
            com = edge_tts.Communicate(chunk, voice, rate=rate, pitch=pitch)
            async for part in com.stream():
                if part["type"] == "audio":
                    data += part["data"]
            if data:
                return bytes(data)
        except Exception as e:
            err = e
            await asyncio.sleep(1.5 * (attempt + 1))
    raise RuntimeError("Internet ya server problem, dobara try kariye.")


def run_job(job_id, text, voice, rate, pitch):
    job = JOBS[job_id]
    try:
        chunks = split_text(text, 1000)
        job["total"] = len(chunks)

        async def go():
            sem = asyncio.Semaphore(4)  # ek saath 4 hisse banao, taaki jaldi ho

            async def one(ch):
                async with sem:
                    data = await synth_chunk(ch, voice, rate, pitch)
                    job["done"] += 1
                    return data

            return await asyncio.gather(*(one(ch) for ch in chunks))

        parts = asyncio.run(go())
        job["audio"] = b"".join(parts)
        job["finished"] = True
    except Exception as e:
        job["error"] = str(e)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                return self.send(200, f.read(), "text/html; charset=utf-8")
        if u.path == "/api/status":
            job = JOBS.get(q.get("id", [""])[0])
            if not job:
                return self.send(404, {"error": "job nahi mila"})
            return self.send(200, {k: job[k] for k in ("done", "total", "finished", "error")})
        if u.path == "/api/audio":
            job = JOBS.get(q.get("id", [""])[0])
            if not job or not job.get("audio"):
                return self.send(404, {"error": "audio nahi mila"})
            extra = {}
            if q.get("dl"):
                name = re.sub(r"[^\w\- ]", "", q.get("name", ["meri-awaaz"])[0]) or "meri-awaaz"
                extra["Content-Disposition"] = f'attachment; filename="{name}.mp3"'
            return self.send(200, job["audio"], "audio/mpeg", extra)
        self.send(404, "Not found", "text/plain")

    def do_POST(self):
        if urlparse(self.path).path != "/api/start":
            return self.send(404, "Not found", "text/plain")
        n = int(self.headers.get("Content-Length", 0))
        try:
            data = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return self.send(400, {"error": "galat request"})
        text = (data.get("text") or "").strip()
        voice = data.get("voice") or "hi-IN-SwaraNeural"
        if not text:
            return self.send(400, {"error": "text khaali hai"})
        if voice not in ALLOWED_VOICES:
            voice = "hi-IN-SwaraNeural"
        rate = int(data.get("rate", 0)); pitch = int(data.get("pitch", 0))
        rate = f"{max(-50, min(100, rate)):+d}%"
        pitch = f"{max(-30, min(30, pitch)):+d}Hz"
        # purane jobs hata do taaki memory na bhare
        for k in list(JOBS)[:-5]:
            JOBS.pop(k, None)
        job_id = uuid.uuid4().hex
        JOBS[job_id] = {"done": 0, "total": 0, "finished": False, "error": None, "audio": None}
        threading.Thread(target=run_job, args=(job_id, text, voice, rate, pitch), daemon=True).start()
        self.send(200, {"id": job_id})


def free_port(start=8800):
    for p in range(start, start + 50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    return start


if __name__ == "__main__":
    if os.environ.get("PORT"):  # internet par (Hugging Face) chalte waqt
        print("Meri Awaaz online chal rahi hai, port", os.environ["PORT"], flush=True)
        ThreadingHTTPServer(("0.0.0.0", int(os.environ["PORT"])), Handler).serve_forever()
    port = free_port()
    url = f"http://127.0.0.1:{port}/"
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print("=" * 50)
    print("  Meri Awaaz chalu ho gayi hai!")
    print("  Browser me kholiye:", url)
    print("  Band karne ke liye ye kaali window band kar dijiye.")
    print("=" * 50)
    if "--no-browser" not in __import__("sys").argv:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    srv.serve_forever()
