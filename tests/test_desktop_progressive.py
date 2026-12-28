import json
import threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import pytest
from src.desktop import DesktopController

DATA={'/first.zip':b'PK\x03\x04first '+bytes(range(256))*300,
      '/last.zip':b'PK\x03\x04last '+bytes(range(255,-1,-1))*400}

@pytest.fixture
def slow_thread():
    waiting,release=threading.Event(),threading.Event()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def do_GET(self):
            base=f'http://127.0.0.1:{self.server.server_port}'
            if self.path.startswith('/threads/'):
                second=self.path.endswith('/page-2')
                if second:
                    waiting.set();assert release.wait(15)
                more='' if second else '<a class="pageNav-jump--next" href="/threads/qa/page-2">Next</a><a class="pageNav-jump--last" href="/threads/qa/page-2">2</a>'
                links=['first.zip','last.zip'] if second else ['first.zip']
                anchors=''.join(f'<a href="{base}/{name}">{name}</a>' for name in links)
                body=f'<h1 class="p-title-value">Progressive QA</h1>{more}<article class="message"><div class="message-body">{anchors}</div></article>'.encode();mime='text/html'
            else:body,mime=DATA[self.path],'application/zip'
            self.send_response(200);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    yield f'http://127.0.0.1:{server.server_port}/threads/qa',waiting,release
    release.set();server.shutdown()

def test_partial_catalog_is_visible_stable_and_cannot_download_until_complete(tmp_path,slow_thread):
    url,waiting,release=slow_thread;c=DesktopController(tmp_path/'state')
    c.analyze(dict(url=url,destination=str(tmp_path/'downloads'),all_pages=True,delay=0,retries=0,connections=1))
    assert waiting.wait(10)
    partial=c.catalog();generation=partial['generation'];revision=partial['revision']
    assert c.state=='scanning' and partial['complete'] is False and partial['total']==1
    assert partial['items'][0]['name']=='first.zip'
    assert not c.recovery.document.get('prepared')
    with pytest.raises(ValueError,match='parcial'):c.download()
    # Heartbeats do not reset identities or publish a new catalog revision.
    c._scan_update(c.prepared,False,dict(c.scan_stats,files=1))
    assert c.catalog()['revision']==revision and c.catalog()['generation']==generation
    release.set();c.worker.join(15)
    assert not c._busy() and c.state=='gallery' and not c.error
    final=c.catalog()
    assert final['complete'] and final['generation']==generation and final['revision']>revision
    assert [(x['id'],x['name']) for x in final['items']]==[(0,'first.zip'),(1,'last.zip')]
    assert len(c.recovery.document['prepared']['plan'])==2
    c.download();c.worker.join(15)
    assert c.state=='done' and not c.error
    for name,data in DATA.items():assert next((tmp_path/'downloads').rglob(name[1:])).read_bytes()==data

def test_cancelled_partial_requires_rescan_and_recovery_finds_last_file(tmp_path,slow_thread):
    url,waiting,release=slow_thread;c=DesktopController(tmp_path/'state')
    c.analyze(dict(url=url,destination=str(tmp_path/'downloads'),all_pages=True,delay=0,retries=0))
    assert waiting.wait(10) and c.catalog()['total']==1
    c.cancel_download();release.set();c.worker.join(15)
    assert c.state=='cancelled' and not c.catalog()['complete']
    with pytest.raises(ValueError,match='parcial'):c.download([0])
    document=c.recovery.pending()[0]
    assert not document.get('prepared')
    restarted=DesktopController(tmp_path/'state')
    restored=restarted.recover(Path(document['_path']).name)
    assert restored['scanning']
    restarted.worker.join(15)
    assert restarted.state=='gallery' and restarted.catalog()['complete']
    assert restarted.catalog()['total']==2
