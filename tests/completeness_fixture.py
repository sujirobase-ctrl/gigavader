"""Local, non-explicit corpus with an independently generated manifest."""
import hashlib
import io
import json
import math
import struct
import threading
import time
import wave
import zipfile
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import av
from PIL import Image, ImageDraw

PORT = 8877
BASE = f'http://127.0.0.1:{PORT}'
DATA = {}
for i in range(64):
    ext = 'jpg' if i < 16 or i >= 62 else 'png' if i < 32 else 'mp4' if i < 40 else 'wav' if i < 48 else 'zip'
    name = f'arquivo-{i:02d}.{ext}' if i < 62 else 'mesmo-nome.jpg'
    path = f'/media/{i:02d}/{name}'
    output = io.BytesIO()
    if ext in ('jpg', 'png'):
        image = Image.new('RGB', (480, 300), ((i*31)%256, (i*61)%256, (i*97)%256))
        ImageDraw.Draw(image).text((40, 140), f'BUIDL TESTE NAO EXPLICITO {i:02d}', fill='white')
        image.save(output, 'JPEG' if ext == 'jpg' else 'PNG')
        mime = 'image/jpeg' if ext == 'jpg' else 'image/png'
    elif ext == 'mp4':
        with av.open(output, 'w', format='mp4') as container:
            stream = container.add_stream('libx264', rate=8)
            stream.width, stream.height, stream.pix_fmt = 160, 90, 'yuv420p'
            for frame in range(16):
                picture = Image.new('RGB', (160,90), (i*5, frame*13, i))
                for packet in stream.encode(av.VideoFrame.from_image(picture)): container.mux(packet)
            for packet in stream.encode(): container.mux(packet)
        mime = 'video/mp4'
    elif ext == 'wav':
        # A non-musical constant test tone, used only to verify file transfer.
        with wave.open(output, 'wb') as audio:
            audio.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
            audio.writeframes(b''.join(struct.pack('<h', int(1000*math.sin(n*(i+1)*.01))) for n in range(4000)))
        mime = 'audio/wav'
    else:
        with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_STORED) as archive:
            entry = zipfile.ZipInfo(f'teste-{i}.txt', date_time=(2020,1,1,0,0,0))
            payload = (f'Arquivo sintetico {i}. Sem dados pessoais.\n'.encode()*100)
            if i == 61: payload = bytes(range(256))*49152  # 12 MiB: interruption/resume case.
            archive.writestr(entry, payload)
        mime = 'application/zip'
    DATA[path] = (output.getvalue(), mime)

MANIFEST = [{'path':p, 'name':p.rsplit('/',1)[1], 'size':len(d),
             'sha256':hashlib.sha256(d).hexdigest(), 'mime':m} for p,(d,m) in DATA.items()]
PATHS = list(DATA)
FAIL_PATH = PATHS[60]
REQUESTS = []
LOCK = threading.Lock()
FAULT = False

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_): pass
    def do_GET(self):
        global FAULT
        path = urlsplit(self.path).path
        with LOCK: REQUESTS.append(dict(path=path, range=self.headers.get('Range'), time=time.time()))
        code = 200
        if path == '/manifest.json':
            body, mime = json.dumps(dict(items=MANIFEST, pages=8, links=88, fail_path=FAIL_PATH)).encode(), 'application/json'
        elif path == '/stats.json':
            with LOCK: rows=list(REQUESTS)
            body,mime=json.dumps(rows).encode(),'application/json'
        elif path.startswith('/control/'):
            FAULT = path.endswith('/fail-on')
            body, mime = b'ok', 'text/plain'
            if path.endswith('/shutdown'):
                threading.Thread(target=self.server.shutdown,daemon=True).start()
        elif path.startswith('/threads/completeness/'):
            parts=path.strip('/').split('/')
            case=parts[2]
            page=int(parts[3][5:]) if len(parts)>3 else 1
            if not 1 <= page <= 8:
                code, body, mime = 404, b'not found', 'text/plain'
            else:
                unique=PATHS[(page-1)*8:page*8]
                links=unique+[PATHS[0],PATHS[31],PATHS[63]]
                anchors=''.join(f'<a href="{BASE}{p}">{p.rsplit("/",1)[1]}</a>' for p in links)
                numbered=''.join(f'<li class="pageNav-page"><a href="{BASE}/threads/completeness/{case}/page-{n}">{n}</a></li>' for n in range(1,9))
                more='' if page==8 else f'<a class="pageNav-jump--next" href="{BASE}/threads/completeness/{case}/page-{page+1}">Next</a>'
                last='' if page==8 else f'<a class="pageNav-jump--last" href="{BASE}/threads/completeness/{case}/page-8">8</a>'
                body=(f'<h1 class="p-title-value">BUIDL Completude {case}</h1><ul class="pageNav-main">{numbered}</ul>{last}{more}'
                      f'<article class="message" id="post-{page}"><div class="message-body">{anchors}</div></article>').encode()
                mime='text/html; charset=utf-8'
        elif path in DATA:
            body,mime=DATA[path]
            if FAULT and path==FAIL_PATH:
                code,body,mime=503,b'intentional test failure','text/plain'
        else:
            code,body,mime=404,b'not found','text/plain'
        if self.headers.get('Range') and code==200 and path in DATA:
            start,end=self.headers['Range'][6:].split('-')
            start=int(start);end=min(int(end) if end else len(body)-1,len(body)-1)
            total=len(body);body=body[start:end+1];code=206
            self.send_response(code)
            self.send_header('Content-Range',f'bytes {start}-{end}/{total}')
        else: self.send_response(code)
        self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(body)))
        self.send_header('Accept-Ranges','bytes');self.send_header('ETag','"buidl-completeness-v1"');self.end_headers()
        try:
            if path == PATHS[61]:
                for offset in range(0,len(body),32768):
                    self.wfile.write(body[offset:offset+32768]);self.wfile.flush();time.sleep(.006)
            else: self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError): pass

def serve(): return ThreadingHTTPServer(('127.0.0.1',PORT), Handler)

if __name__=='__main__':
    import argparse
    from pathlib import Path
    parser=argparse.ArgumentParser();parser.add_argument('--out',required=True);args=parser.parse_args()
    out=Path(args.out);out.mkdir(parents=True,exist_ok=True)
    (out/'manifest.json').write_text(json.dumps(dict(items=MANIFEST,pages=8,links=88),indent=2),encoding='utf-8')
    print('Local corpus ready: 64 files, 8 pages, 88 links',flush=True)
    try: serve().serve_forever()
    finally: (out/'requests.json').write_text(json.dumps(REQUESTS,indent=2),encoding='utf-8')
