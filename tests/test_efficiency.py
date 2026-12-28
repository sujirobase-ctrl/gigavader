import threading
import time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import pytest
import re
from src.downloaders.thread_downloader import ThreadDownloader,ThreadOptions
from src.downloaders import thread_downloader as module
from src.http_client import HttpClient
from src.resolvers import ResolvedMedia

class Manager:
    def update_log(self,**kwargs):pass
    def update_summary(self,*args,**kwargs):pass
    def add_overall_task(self,*args,**kwargs):pass
    def add_task(self,*args,**kwargs):return 0
    def update_task(self,*args,**kwargs):pass

@pytest.fixture
def server():
    visited=[];second=threading.Event();heads=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def do_HEAD(self):
            heads.append(self.path);self.send_response(200);self.send_header('Content-Length','9');self.end_headers()
        def do_GET(self):
            if self.path.startswith('/threads/'):
                fail='/fail' in self.path
                page=1 if '/page-' not in self.path else int(self.path.rsplit('/page-',1)[1])
                visited.append(page)
                if page==2:
                    second.set()
                    if fail:self.send_error(500);return
                    assert 'stage=one' in (self.headers.get('Cookie') or '')
                if page>=3:assert 'stage=two' in (self.headers.get('Cookie') or '')
                prefix='/threads/fail' if fail else '/threads/qa'
                more=f'<a class="pageNav-jump--next" href="{prefix}/page-{page+1}">Next</a>' if page<6 else ''
                links=''.join(f'<a href="http://example.invalid/{page}-{n}.jpg">File</a>' for n in range(3))
                body=f'<h1 class="p-title-value">Pipeline QA</h1>{more}<article class="message"><div class="message-body">{links}</div></article>'.encode();mime='text/html'
                self.send_response(200)
                self.send_header('Set-Cookie','stage=one; Path=/' if page==1 else 'stage=two; Path=/')
            else:
                body,mime=b'test-jpeg','image/jpeg';self.send_response(200)
            self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    http=ThreadingHTTPServer(('127.0.0.1',0),Handler);threading.Thread(target=http.serve_forever,daemon=True).start()
    yield f'http://127.0.0.1:{http.server_port}',visited,second,heads
    http.shutdown();http.server_close()

def test_next_page_overlaps_resolution_cookies_survive_and_sessions_are_reused(tmp_path,server,monkeypatch):
    base,visited,second,_=server;created=[];closed=[]
    with HttpClient(timeout=3,max_retries=1) as client:
        original=client.fork
        def fork():
            clone=original();created.append(clone);close=clone.close
            def tracked_close():closed.append(clone);close()
            clone.close=tracked_close
            return clone
        monkeypatch.setattr(client,'fork',fork)
        def resolver(url,worker,passwords=None):
            if url.endswith('/1-0.jpg'):assert second.wait(2),'Next page must load while the first resolver is active'
            return [ResolvedMedia(url,url.rsplit('/',1)[1])]
        monkeypatch.setattr(module,'resolve',resolver)
        prepared=ThreadDownloader(client,Manager(),ThreadOptions(download_path=str(tmp_path),all_pages=True)).prepare_thread(base+'/threads/qa')
        assert len(prepared.plan)==18 and visited==list(range(1,7))
        assert len(created)<=9 and len(created)==len(closed)
        assert len(set(id(c) for c in closed))==len(closed)

def test_failed_prefetched_page_cannot_be_reported_as_complete(tmp_path,server):
    base,visited,_,_=server;events=[]
    with HttpClient(timeout=3,max_retries=1) as client:
        engine=ThreadDownloader(client,Manager(),ThreadOptions(download_path=str(tmp_path),all_pages=True),on_prepared=lambda p,complete,s:events.append((len(p.plan),complete)))
        with pytest.raises(RuntimeError,match='não foi concluída'):engine.prepare_thread(base+'/threads/fail')
    assert any(count>0 for count,_ in events)
    assert not any(complete for _,complete in events)
    assert visited==[1,2]

def test_still_image_skips_head_without_changing_file_bytes(tmp_path,server):
    base,_,_,heads=server
    with HttpClient(timeout=3,max_retries=1) as client:
        engine=ThreadDownloader(client,Manager(),ThreadOptions(download_path=str(tmp_path),connections=2,max_retries=0))
        from src.downloaders import PreparedThread
        assert not engine.download_prepared(PreparedThread('Image',tmp_path,[(ResolvedMedia(base+'/photo.jpg','photo.jpg'),tmp_path)],1))
    assert not heads and next(tmp_path.rglob('photo.jpg')).read_bytes()==b'test-jpeg'

@pytest.mark.parametrize('suffix',['lu','lv','bi','cm','at','by','cx','sx'])
def test_original_script_323_bunkr_domains_already_match_existing_rules(suffix):
    import src.resolvers as resolvers
    from src.parsers import parse_hosts
    url=f'https://bunkr.{suffix}/f/test-file'
    assert any(match.url==url and match.name.lower().startswith('bunkr') for match in parse_hosts(f'<a href="{url}">File</a>'))
    resolver=next(handler for pattern,handler in resolvers.RESOLVERS if re.search(pattern,url,re.I))
    assert resolver is resolvers._queue_bunkr
