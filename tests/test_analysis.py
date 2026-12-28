from types import SimpleNamespace
import threading
import time

from src.downloaders.thread_downloader import ThreadDownloader, ThreadOptions
from src.downloaders import thread_downloader as module
from src.resolvers import ResolvedMedia
from src.parsers import ParsedPost

def test_pagination_window_is_not_the_end_and_later_total_can_grow(tmp_path):
    class Pages:
        def __init__(self): self.pages=[]
        def get(self,url):
            page=1 if '/page-' not in url else int(url.rsplit('/page-',1)[1]);self.pages.append(page)
            window=''.join(f'<li class="pageNav-page"><a href="/threads/qa/page-{n}">{n}</a></li>' for n in range(page,min(12,page+6)+1))
            more=f'<a class="pageNav-jump--next" href="/threads/qa/page-{page+1}">Next</a>' if page<12 else ''
            last='<a class="pageNav-jump--last" href="/threads/qa/page-12">12</a>' if page>=4 and page<12 else ''
            return SimpleNamespace(status_code=200,text=f'<h1 class="p-title-value">Twelve pages</h1><ul>{window}</ul>{more}{last}<article class="message" id="post-{page}"><div class="message-body"><a href="https://example.com/{page}.jpg">File</a></div></article>')
    client=Pages();events=[]
    downloader=ThreadDownloader(client,Manager(),ThreadOptions(download_path=str(tmp_path),all_pages=True),
        on_prepared=lambda p,complete,stats:events.append((complete,dict(stats))))
    result=downloader.prepare_thread('https://forum.example/threads/qa')
    assert client.pages==list(range(1,13)) and len(result.plan)==12
    assert all(s['pages_total']==0 for complete,s in events if not complete and s['page']<4)
    assert all(s['pages_total']==12 for complete,s in events if not complete and 4<=s['page']<=12)
    assert events[-1][1]['links_done']==events[-1][1]['links_total']==12
    assert events[-1][1]['pages_done']==12

def test_confirmed_total_updates_instead_of_freezing_on_first_page(tmp_path):
    class Pages:
        def __init__(self): self.pages=[]
        def get(self,url):
            page=1 if '/page-' not in url else int(url.rsplit('/page-',1)[1]);self.pages.append(page)
            end=7 if page<3 else 12
            more=f'<a class="pageNav-jump--next" href="/threads/qa/page-{page+1}">Next</a>' if page<12 else ''
            last=f'<a class="pageNav-jump--last" href="/threads/qa/page-{end}">{end}</a>'
            return SimpleNamespace(status_code=200,text=f'<h1 class="p-title-value">Growing total</h1>{last}{more}<article class="message"><div class="message-body"><a href="https://example.com/{page}.jpg">File</a></div></article>')
    events=[];client=Pages()
    downloader=ThreadDownloader(client,Manager(),ThreadOptions(download_path=str(tmp_path),all_pages=True),
        on_prepared=lambda p,complete,s:events.append(dict(s)))
    assert len(downloader.prepare_thread('https://forum.example/threads/qa').plan)==12
    assert any(s['pages_total']==7 for s in events)
    assert all(s['pages_total']==12 for s in events if s['page']>=3)


class Manager:
    def update_log(self, **kwargs):
        pass


class Client:
    def __init__(self, clones=None):
        self.clones = clones if clones is not None else []
        self.closed = False

    def fork(self):
        clone = Client(self.clones)
        self.clones.append(clone)
        return clone

    def close(self):
        self.closed = True


def scan(tmp_path, **kwargs):
    return ThreadDownloader(Client(), Manager(), ThreadOptions(download_path=str(tmp_path)), **kwargs)


def test_reuse_passwords_and_independent_media(tmp_path, monkeypatch):
    calls = []
    def resolve(url, client, passwords):
        calls.append((url, tuple(passwords)))
        return [ResolvedMedia(url + ".jpg", "one.jpg", headers={"X-Test": "original"})]
    monkeypatch.setattr(module, "resolve", resolve)
    downloader = scan(tmp_path)
    match = SimpleNamespace(url="https://example.com/file")
    jobs = [(match, ["a"], 1), (match, ["a"], 2), (match, ["b"], 3)]
    output = list(downloader._resolve_jobs(jobs))
    output[0][2][0].headers["X-Test"] = "modified"
    output[0][2][0].post_label = "first"
    assert output[1][2][0].headers == {"X-Test": "original"}
    assert output[1][2][0].post_label == ""
    assert len(calls) == 2 and downloader.scan_stats["reused"] == 1
    assert all(client.closed for client in downloader.client.clones)


def test_continuous_workers_run_while_first_link_waits(tmp_path, monkeypatch):
    release, later = threading.Event(), threading.Event()
    def resolve(url, client, passwords):
        if url == "0":
            assert later.wait(3), "Later work should start while first request waits"
        elif url == "7":
            later.set()
        return [ResolvedMedia(url, url)]
    monkeypatch.setattr(module, "resolve", resolve)
    downloader = scan(tmp_path)
    matches = [SimpleNamespace(url=str(i)) for i in range(20)]
    assert [m.url for m, _ in downloader._resolve_matches(matches, [])] == [str(i) for i in range(20)]


def test_cancelled_queue_does_not_submit_entire_catalog(tmp_path, monkeypatch):
    cancel = threading.Event()
    generated = []
    def jobs():
        for i in range(10000):
            generated.append(i)
            yield SimpleNamespace(url=str(i)), [], None
    def resolve(url, client, passwords):
        cancel.set()
        return []
    monkeypatch.setattr(module, "resolve", resolve)
    downloader = scan(tmp_path)
    downloader.options.cancel_event = cancel
    list(downloader._resolve_jobs(jobs()))
    assert len(generated) <= 16
    assert all(client.closed for client in downloader.client.clones)


def test_partial_catalog_matches_final_prefix_without_writing_media(tmp_path, monkeypatch):
    publications = []
    downloader = scan(tmp_path, on_prepared=lambda p, complete, stats:
                      publications.append((p, complete, stats)))
    posts = [ParsedPost(str(i), str(i), 1, "",
                        f'<a href="https://example.com/{i}.jpg">Image</a>') for i in range(40)]
    monkeypatch.setattr(downloader, "_collect_pages", lambda url: ("Preview", posts))
    prepared = downloader.prepare_thread("https://example.com/threads/qa")
    assert len(prepared.plan) == 40
    assert publications[0][1] is False and publications[-1][1] is True
    assert publications[0][0].plan == prepared.plan[:len(publications[0][0].plan)]
    assert not list(tmp_path.iterdir())


def test_failed_resolution_is_retried_in_later_occurrence(tmp_path, monkeypatch):
    calls = []
    def resolve(url, client, passwords):
        calls.append(url)
        return [] if len(calls) == 1 else [ResolvedMedia(url, url)]
    monkeypatch.setattr(module, "resolve", resolve)
    downloader = scan(tmp_path)
    item = SimpleNamespace(url="one")
    def jobs():
        yield item, [], None
        # Consume enough work to revisit the failure after its result.
        for i in range(16):
            yield SimpleNamespace(url=f"gap-{i}"), [], None
        yield item, [], None
    results = list(downloader._resolve_jobs(jobs()))
    assert not results[0][2] and results[-1][2]
    assert calls.count("one") == 2

def test_inflight_empty_result_is_not_reused_as_success(tmp_path, monkeypatch):
    calls = []
    def resolve(url, client, passwords):
        calls.append(url)
        return [] if len(calls) == 1 else [ResolvedMedia(url, url)]
    monkeypatch.setattr(module, "resolve", resolve)
    downloader = scan(tmp_path)
    match = SimpleNamespace(url="same")
    output = list(downloader._resolve_jobs([(match, [], 1), (match, [], 2)]))
    assert output[0][2] == [] and output[1][2]
    assert len(calls) == 2

def test_last_page_number_reads_xenforo_pagination():
    from bs4 import BeautifulSoup
    from src.parsers import ThreadParser

    html = ('<a class="pageNav-jump pageNav-jump--last" href="/threads/x/page-12">12</a>'
            '<ul class="pageNav-main"><li class="pageNav-page"><a href="/threads/x/page-1">1</a></li>'
            '<li class="pageNav-page"><a href="/threads/x/page-2">2</a></li></ul>')
    assert ThreadParser(BeautifulSoup(html, "html.parser"), "https://forum.example/threads/x/page-2").last_page_number() == 12
    numbered = '<ul class="pageNav-main"><li class="pageNav-page"><a href="/threads/x/page-1">1</a></li><li class="pageNav-page"><a href="/threads/x/page-7">7</a></li></ul>'
    assert ThreadParser(BeautifulSoup(numbered, "html.parser"), "https://forum.example/threads/x").last_page_number() == 7
    single = ThreadParser(BeautifulSoup('<h1 class="p-title-value">One page</h1>', "html.parser"), "https://forum.example/threads/x")
    assert single.last_page_number() == 1
    bare_next = ('<div class="pageNav"><a class="pageNav-jump--next" href="/threads/x/page-2">Next</a>'
                 '<a class="pageNav-jump--prev" href="/threads/x/page-1">Prev</a></div>')
    assert ThreadParser(BeautifulSoup(bare_next, "html.parser"), "https://forum.example/threads/x").last_page_number() == 1
    query = '<a class="pageNav-jump--last" href="/threads/x?page=25">25</a>'
    assert ThreadParser(BeautifulSoup(query, "html.parser"), "https://forum.example/threads/x?page=3").last_page_number() == 25


def test_scan_progress_reports_pages_until_the_last(tmp_path):
    class Pages:
        def __init__(self):
            self.pages = []

        def get(self, url):
            page = 1 if url.endswith("/threads/qa") else int(url.rsplit("page-", 1)[1])
            self.pages.append(page)
            nav = ('<ul class="pageNav-main">' + "".join(
                f'<li class="pageNav-page"><a href="/threads/qa/page-{n}">{n}</a></li>' for n in (1, 2, 3, 4)) + '</ul>')
            more = '' if page == 4 else f'<a class="pageNav-jump--next" href="/threads/qa/page-{page + 1}">Next</a>'
            last = '' if page == 4 else '<a class="pageNav-jump pageNav-jump--last" href="/threads/qa/page-4">4</a>'
            return SimpleNamespace(status_code=200, text=(
                '<h1 class="p-title-value">Four pages</h1>' + nav + last + more +
                f'<article class="message"><div class="message-body"><a href="https://example.com/{page}.jpg">A</a></div></article>'))

    events = []
    client = Pages()
    downloader = ThreadDownloader(client, Manager(), ThreadOptions(download_path=str(tmp_path), all_pages=True),
                                  on_prepared=lambda p, complete, stats: events.append((complete, dict(stats))))
    prepared = downloader.prepare_thread("https://forum.example/threads/qa")
    assert client.pages == [1, 2, 3, 4]
    assert len(prepared.plan) == 4 and prepared.post_count == 4
    partial = [stats for complete, stats in events if not complete and stats.get("pages_total")]
    assert partial and all(stats["pages_total"] == 4 and stats["page_last"] == 4 for stats in partial)
    assert any(stats["page"] == 1 and stats["pages"] == 1 and stats["files"] == 1 for stats in partial)
    assert max(stats["pages"] for complete, stats in events if complete) == 4
    complete_stats = events[-1][1]
    assert events[-1][0] is True and complete_stats["pages"] == complete_stats["pages_total"] == 4
    assert complete_stats["page"] == complete_stats["page_last"] == 4 and complete_stats["files"] == 4


def test_page_limit_defines_the_end_before_the_last_thread_page(tmp_path):
    class Pages:
        def __init__(self):
            self.pages = []

        def get(self, url):
            page = 1 if url.endswith("/threads/qa") else int(url.rsplit("page-", 1)[1])
            self.pages.append(page)
            last = '<a class="pageNav-jump pageNav-jump--last" href="/threads/qa/page-9">9</a>'
            more = f'<a class="pageNav-jump--next" href="/threads/qa/page-{page + 1}">Next</a>'
            return SimpleNamespace(status_code=200, text=(
                '<h1 class="p-title-value">Limited</h1>' + last + more +
                f'<article class="message"><div class="message-body"><a href="https://example.com/{page}.jpg">A</a></div></article>'))

    events = []
    client = Pages()
    downloader = ThreadDownloader(client, Manager(), ThreadOptions(
        download_path=str(tmp_path), all_pages=False, max_pages=2),
        on_prepared=lambda p, complete, stats: events.append((complete, dict(stats))))
    prepared = downloader.prepare_thread("https://forum.example/threads/qa")
    assert client.pages == [1, 2] and len(prepared.plan) == 2
    assert any(stats["pages_total"] == 2 and stats["page_last"] == 2 for complete, stats in events)
    assert events[-1][1]["pages"] == events[-1][1]["pages_total"] == 2


def test_scan_without_last_page_marker_stays_open_until_it_ends(tmp_path):
    class Pages:
        def __init__(self):
            self.pages = []

        def get(self, url):
            page = 1 if url.endswith("/threads/qa") else int(url.rsplit("page-", 1)[1])
            self.pages.append(page)
            more = f'<a class="pageNav-jump--next" href="/threads/qa/page-{page + 1}">Next</a>' if page < 3 else ""
            return SimpleNamespace(status_code=200, text=(
                '<h1 class="p-title-value">Open end</h1>' + more +
                f'<article class="message"><div class="message-body"><a href="https://example.com/{page}.jpg">A</a></div></article>'))

    events = []
    client = Pages()
    downloader = ThreadDownloader(client, Manager(), ThreadOptions(download_path=str(tmp_path), all_pages=True),
                                  on_prepared=lambda p, complete, stats: events.append((complete, dict(stats))))
    prepared = downloader.prepare_thread("https://forum.example/threads/qa")
    assert client.pages == [1, 2, 3] and len(prepared.plan) == 3
    during = [stats for complete, stats in events if not complete]
    assert during and sorted({stats["page"] for stats in during}) == [1, 2, 3]
    assert all(stats["pages_total"] == 0 and stats["page_last"] == 0 for stats in during if stats["pages"] < 3)
    assert all(stats["pages_total"] == 3 for stats in during if stats["pages"] == 3)
    final = events[-1]
    assert final[0] is True and final[1]["pages_total"] == 3
    assert final[1]["page"] == final[1]["page_last"] == final[1]["pages"] == 3


def test_first_page_publishes_before_fetching_next_page(tmp_path):
    events = []
    class Pages:
        def get(self, url):
            events.append(url)
            second = url.endswith("page-2")
            links = ('<a href="https://example.com/a.jpg">A</a>' +
                     ('<a href="https://example.com/b.jpg">B</a>' if second else ''))
            more = '' if second else '<a class="pageNav-jump--next" href="/threads/qa/page-2">Next</a>'
            return SimpleNamespace(status_code=200, text='<h1 class="p-title-value">Pages</h1>' +
                                   '<article class="message"><div class="message-body">' +
                                   links + '</div></article>' + more)
    downloader = ThreadDownloader(Pages(), Manager(), ThreadOptions(
        download_path=str(tmp_path), all_pages=True),
        on_prepared=lambda p, complete, stats: events.append(len(p.plan)))
    prepared = downloader.prepare_thread("https://forum.example/threads/qa")
    assert events.index(1) < events.index("https://forum.example/threads/qa/page-2")
    assert [media.filename for media, _ in prepared.plan] == ["a.jpg", "b.jpg"]
    assert prepared.post_count == 2 and downloader.scan_stats["reused"] == 1
