import json
import threading
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from src.coverage import Coverage
from src.desktop import DesktopController
from src.downloaders import ThreadDownloader, ThreadOptions
from src.downloaders import thread_downloader as module
from src.http_client import HttpClient
from src.resolvers import ResolvedMedia


class Manager:
    def __init__(self, coverage): self.coverage = coverage
    def update_log(self, **kwargs): pass
    def update_summary(self, *args, **kwargs): pass
    def add_overall_task(self, *args, **kwargs): pass
    def add_task(self, *args, **kwargs): return 0
    def update_task(self, *args, **kwargs): pass


@pytest.fixture
def corpus(monkeypatch):
    gets = Counter()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_): pass
        def do_GET(self):
            gets[self.path] += 1
            if self.path.startswith('/threads/'):
                page = int(self.path.rsplit('/page-', 1)[1]) if '/page-' in self.path else 1
                if '/fail' in self.path and page == 2:
                    self.send_error(503); return
                base = f'http://127.0.0.1:{self.server.server_port}'
                names = {1:['ok.zip','unused.png'],2:['ok.zip','bad.jpg','filtered.gif','empty.jpg'],3:['last.png']}[page]
                links = ''.join(f'<a href="{base}/{n}">{n}</a>' for n in names)
                if page == 2: links += '<a href="https://example.invalid/unclassified">Other reference</a>'
                prefix = '/threads/fail' if '/fail' in self.path else '/threads/qa'
                more = f'<a rel="next" href="{prefix}/page-{page+1}">Next</a>' if page < 3 else ''
                body = (f'<h1 class="p-title-value">Coverage QA</h1>{more}<article class="message" data-content="post-{page}">'
                    f'<a href="/posts/{page}/">#{page}</a><div class="message-body">{links}</div></article>').encode()
                mime = 'text/html'
            elif self.path == '/bad.jpg':
                self.send_error(404); return
            else: body, mime = b'non explicit synthetic payload', 'application/octet-stream'
            self.send_response(200); self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    original = module.resolve
    monkeypatch.setattr(module, 'resolve', lambda url, client, passwords=None:
        [] if url.endswith('/empty.jpg') else original(url, client, passwords=passwords))
    yield f'http://127.0.0.1:{server.server_port}', gets
    server.shutdown(); server.server_close()


def test_pages_posts_links_and_actual_requests_are_distinct(tmp_path, corpus):
    base, gets = corpus
    coverage = Coverage(tmp_path/'coverage.json'); manager = Manager(coverage)
    options = ThreadOptions(download_path=str(tmp_path/'downloads'), all_pages=True,
                            ignore=['gif'], max_retries=0)
    with HttpClient(timeout=3, max_retries=1) as client:
        scanner = ThreadDownloader(client, manager, options)
        prepared = scanner.prepare_thread(base+'/threads/qa')
        report = coverage.report(2)
        assert report['scan'] == 'complete' and len(report['pages']) == 3
        assert [p['posts'] for p in report['pages']] == [1,1,1]
        assert report['total_files'] == 5 and report['unresolved'] == 1 and report['other'] == 1
        assert report['attempted'] == 0 and 'post-2' in report['text']
        keys = {m.state_key for m,_ in prepared.plan if m.filename != 'unused.png'}
        assert ThreadDownloader(client, manager, options).download_prepared(prepared, keys)
        report = coverage.report(2)
        assert report['attempted'] == 3
        assert report['counts'] == dict(completed=2,not_selected=1,failed=1,filtered=1)
        assert gets['/ok.zip'] == gets['/bad.jpg'] == gets['/last.png'] == 1
        assert gets['/unused.png'] == gets['/filtered.gif'] == gets['/empty.jpg'] == 0
        assert 'HTTP 404' in report['text'] and 'Solicitações GET: 1' in report['text']
        assert ThreadDownloader(client, manager, options).download_prepared(prepared, keys)
        assert gets['/ok.zip'] == gets['/last.png'] == 1 and gets['/bad.jpg'] == 2
        assert coverage.report()['counts']['existing'] == 2
        # A restart preserves evidence, but a different recovered queue cannot inherit it.
        restored = Coverage(tmp_path/'coverage.json')
        assert restored.report(2)['attempted'] == 3
        assert 'Solicitações GET: 2' in restored.report(2)['text']
        media = ResolvedMedia(base+'/other.png', 'other.png')
        from dataclasses import replace
        restored.attach_catalog(replace(prepared, plan=[(media,tmp_path)]))
        assert restored.report()['attempted'] == 0 and restored.report()['scan'] == 'incomplete'


def test_failed_page_is_not_covered_and_pending_url_survives_restart(tmp_path, corpus):
    base,_ = corpus
    coverage = Coverage(tmp_path/'coverage.json')
    with HttpClient(timeout=3,max_retries=1) as client:
        scanner = ThreadDownloader(client,Manager(coverage),ThreadOptions(all_pages=True,download_path=str(tmp_path)))
        with pytest.raises(RuntimeError,match='concluída'):
            scanner.prepare_thread(base+'/threads/fail')
    report = Coverage(tmp_path/'coverage.json').report(2)
    assert report['scan'] == 'incomplete'
    assert [(p['number'],p['status']) for p in report['pages']] == [(1,'read'),(2,'failed_page')]
    assert '/page-2' in report['summary'] and report['attempted'] == 0


def test_desktop_verified_cache_is_not_a_network_attempt(tmp_path,corpus):
    base,gets = corpus
    controller = DesktopController(tmp_path/'state')
    controller.analyze(dict(url=base+'/threads/qa',destination=str(tmp_path/'downloads'),all_pages=True,retries=0))
    controller.worker.join(15)
    selected = [i for i,row in controller.rows.items() if row['name'] == 'ok.zip']
    controller.download(selected); controller.worker.join(15)
    assert controller.coverage_report()['attempted'] == 1
    controller.download(selected); controller.worker.join(15)
    report = controller.coverage_report(1)
    assert report['counts']['existing'] == 1 and gets['/ok.zip'] == 1
    assert 'Já existente e verificado' in report['text']


def test_cancelled_scan_and_download_never_claim_attempts(tmp_path, corpus):
    base,gets = corpus
    coverage = Coverage(tmp_path/'coverage.json'); stop = threading.Event(); stop.set()
    with HttpClient(timeout=3,max_retries=1) as client:
        scanner = ThreadDownloader(client,Manager(coverage),ThreadOptions(all_pages=True,cancel_event=stop))
        assert scanner.prepare_thread(base+'/threads/qa') is None
    assert coverage.report()['scan'] == 'interrupted' and coverage.report()['attempted'] == 0
    assert not gets
    coverage.data['files']['file'] = dict(name='x',status='queued',gets=0,first='',last='',message='')
    coverage.finish_download(True)
    assert Coverage(tmp_path/'coverage.json').report()['counts']['interrupted'] == 1


def test_large_page_details_are_bounded_and_paginated():
    coverage = Coverage()
    from types import SimpleNamespace
    post = SimpleNamespace(page_number=1,post_id='p1',label='post-1')
    matches = [SimpleNamespace(url=f'https://example.invalid/{i}.jpg') for i in range(500)]
    coverage.post(post,matches,[])
    first = coverage.report(1); second = coverage.report(1,200)
    assert first['more'] and len(first['text'].splitlines()) <= 201
    assert second['offset'] == 200 and first['text'] != second['text']
    copied = coverage.copy_text(1)
    assert first['summary'] in copied and 'post-1' in copied
    assert '/499.jpg' in copied and '/499.jpg' not in first['text']


def test_recovered_other_thread_cannot_inherit_attempt_evidence(tmp_path):
    from types import SimpleNamespace
    coverage = Coverage()
    media = ResolvedMedia('https://example.invalid/shared.jpg','shared.jpg')
    prepared = SimpleNamespace(plan=[(media,tmp_path)])
    coverage.reset('https://example.invalid/thread-a','All pages')
    post = SimpleNamespace(page_number=1,post_id='p',label='post-1')
    coverage.post(post,[SimpleNamespace(url=media.url)],[])
    coverage.resolved(post,media.url,[media]); coverage.request(media.state_key)
    coverage.attach_catalog(prepared,'https://example.invalid/thread-b')
    assert coverage.report()['attempted'] == 0
    assert coverage.report()['scan'] == 'incomplete'
    assert 'thread-b' in coverage.report()['summary']


def test_selected_download_cancelled_before_start_is_explicit(tmp_path):
    from src.downloaders.thread_downloader import PreparedThread
    media = ResolvedMedia('https://example.invalid/a.jpg','a.jpg')
    prepared = PreparedThread('QA',tmp_path,[(media,tmp_path)],1)
    coverage = Coverage(); stop = threading.Event(); stop.set()
    with HttpClient() as client:
        downloader = ThreadDownloader(client,Manager(coverage),ThreadOptions(cancel_event=stop))
        assert downloader.download_prepared(prepared)
    assert coverage.report()['counts'] == {'interrupted':1}
    assert coverage.report()['attempted'] == 0
