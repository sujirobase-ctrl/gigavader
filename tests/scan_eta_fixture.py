"""64 independently hashed synthetic files distributed over 12 HTTP pages."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from completeness_fixture import DATA,MANIFEST,PATHS

PORT=8878
VISITS=[]
LOCK=threading.Lock()

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*_):pass
    def do_GET(self):
        path=urlsplit(self.path).path
        if path=='/manifest.json':
            body=json.dumps(dict(items=MANIFEST,pages=12,pages_by_case={'android-small':2,'android-large':22})).encode();mime='application/json'
        elif path=='/stats.json':
            with LOCK:body=json.dumps(VISITS).encode()
            mime='application/json'
        elif path=='/shutdown':
            body,mime=b'ok','text/plain';threading.Thread(target=self.server.shutdown,daemon=True).start()
        elif path.startswith('/threads/'):
            parts=path.strip('/').split('/');case=parts[1]
            pages=2 if case.endswith('small') else 22 if case.endswith('large') else 12
            page=int(parts[2][5:]) if len(parts)>2 else 1
            if not 1<=page<=pages:self.send_error(404);return
            with LOCK:VISITS.append(dict(case=case,page=page,time=time.time()))
            time.sleep(.65)
            window=''.join(f'<li class="pageNav-page"><a href="/threads/{case}/page-{n}">{n}</a></li>' for n in range(page,min(pages,page+6)+1))
            end=7 if case.endswith('growing') and page<4 else pages
            last=f'<a class="pageNav-jump--last" href="/threads/{case}/page-{end}">{end}</a>' if case.endswith('growing') or case.endswith(('small','large')) or page>=4 else ''
            more=f'<a class="pageNav-jump--next" href="/threads/{case}/page-{page+1}">Next</a>' if page<pages else ''
            items=PATHS[(page-1)*64//pages:page*64//pages]
            items=items+[PATHS[0],PATHS[63]]  # Repeated links do not become extra files.
            base=f'http://127.0.0.1:{PORT}'
            anchors=''.join(f'<a href="{("http://localhost:"+str(PORT)) if p in PATHS[40:62] else base}{p}">{p.rsplit("/",1)[1]}</a>' for p in items)
            body=(f'<h1 class="p-title-value">QA ETA {case}</h1><ul>{window}</ul>{last}{more}'
                  f'<article class="message" id="post-{page}"><div class="message-body">{anchors}</div></article>').encode()
            mime='text/html; charset=utf-8'
        elif path in DATA:body,mime=DATA[path]
        else:self.send_error(404);return
        range_header=self.headers.get('Range')
        if range_header and path in DATA:
            start,end=range_header[6:].split('-');start=int(start);end=min(int(end) if end else len(body)-1,len(body)-1)
            size=len(body);body=body[start:end+1];self.send_response(206);self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
        else:self.send_response(200)
        self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(body)));self.send_header('Accept-Ranges','bytes');self.send_header('ETag','"eta-qa-1"');self.end_headers()
        try:self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError):pass

if __name__=='__main__':
    import sys
    out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=True)
    (out/'manifest.json').write_text(json.dumps(dict(items=MANIFEST,pages=12),indent=2),encoding='utf-8')
    print('Local ETA corpus ready: 12 pages, 64 files, 88 links',flush=True)
    ThreadingHTTPServer(('127.0.0.1',PORT),Handler).serve_forever()
