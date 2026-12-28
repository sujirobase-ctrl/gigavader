"""Orchestrate a whole thread: parse pages, resolve hosts, download everything."""

from __future__ import annotations

import re
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from dataclasses import dataclass, field, replace
from pathlib import Path
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from src.coverage import Coverage
from src.config import FailReason, SkipReason, TaskResult, download_root
from src.error_summary import summarize_error
from src.file_utils import load_state, matches_any, sanitize_name, save_state, record_state
from src.parsers import ParsedPost, ThreadParser, parse_hosts
from src.resolvers import ResolvedMedia, ResolverAccessError, refresh_media, resolve

from .media_downloader import TRANSIENT_HTTP_STATUSES, DownloadOutcome, MediaDownloader
from .rate_limiter import RateLimiter

LOGIN_WALL_MARKERS = (
    "you must be logged in",
    "log in or register",
    "please log in to view",
    "you do not have permission",
    "register to view",
    "sign up to view",
)


def looks_like_login_wall(soup) -> bool:  # noqa: ANN001
    """Heuristic: did the forum serve a login/permission page instead of posts?

    Only consulted when a page yielded zero posts, so it needs to separate a
    real login wall from an ordinary empty page. Deliberately conservative:
    matching is limited to the page body text and a visible login form, and
    the markers are full phrases — a thread merely *titled* something like
    "Members Only" must not trip it.
    """
    if soup.select_one("form[action*='login/login'], form.js-loginForm"):
        return True

    body = soup.select_one(".p-body-main, .p-body, body") or soup
    text = body.get_text(" ", strip=True).lower()[:4000]
    return any(marker in text for marker in LOGIN_WALL_MARKERS)


@dataclass
class ThreadOptions:
    """Runtime options for a thread download."""

    custom_path: str | None = None
    download_path: str | None = None
    max_pages: int = 1
    all_pages: bool = False
    post_ids: list[str] = field(default_factory=list)
    ignore: list[str] = field(default_factory=list)
    include: list[str] = field(default_factory=list)
    workers: int = 3
    max_retries: int = 5
    delay: float = 0.0
    connections: int = 1
    rate_limit: float | None = None
    dry_run: bool = False
    separate_posts: bool = False
    flat: bool = False
    clean_part: bool = False
    cancel_event: threading.Event | None = None
    pause_event: threading.Event | None = None


@dataclass
class PreparedThread:
    """Resolved queue; preparing it writes neither media nor download state."""

    title: str
    root: Path
    plan: list[tuple[ResolvedMedia, Path]]
    post_count: int


class _ResolverWorkers:
    """Keep worker-owned sessions warm for one complete scan."""
    def __init__(self, owner):
        self.owner = owner
        self.workers = 8 if hasattr(owner.client, 'fork') else 1
        self.executor = ThreadPoolExecutor(max_workers=self.workers, thread_name_prefix='buidl-scan')
        self.local = threading.local()
        self.clients = []
        self.lock = threading.Lock()

    def resolve(self, match, passwords):
        if not self.owner._wait_until_runnable():
            return []
        if not hasattr(self.local, 'client'):
            self.local.client = self.owner.client.fork() if self.workers > 1 else self.owner.client
            if self.local.client is not self.owner.client:
                with self.lock:
                    self.clients.append(self.local.client)
        with self.lock:
            self.owner.scan_stats['active_queries'] = self.owner.scan_stats.get('active_queries',0) + 1
        try:
            return resolve(match.url, self.local.client, passwords=passwords)
        finally:
            with self.lock:
                self.owner.scan_stats['active_queries'] -= 1
                self.owner.scan_stats['queries_done'] = self.owner.scan_stats.get('queries_done',0) + 1
                self.owner.scan_stats['activity_at'] = time.monotonic()

    def close(self):
        self.executor.shutdown(wait=True, cancel_futures=True)
        for client in self.clients:
            client.close()


class ThreadDownloader:
    """Walk a forum thread and download every media item it references."""

    def __init__(
        self,
        client,  # noqa: ANN001 - HttpClient
        live_manager,  # noqa: ANN001 - LiveManager
        options: ThreadOptions,
        *,
        reuse_bunkr: bool = False,
        on_prepared=None,
    ) -> None:
        self.coverage = vars(live_manager).get('coverage') or Coverage()
        self.on_prepared = on_prepared
        self.scan_stats = {}
        self.client = client
        self.live_manager = live_manager
        self.options = options
        self.reuse_bunkr = reuse_bunkr
        self.rate_limiter = RateLimiter(options.rate_limit)
        self.downloader = MediaDownloader(
            client,
            live_manager,
            max_retries=options.max_retries,
            dry_run=options.dry_run,
            num_connections=options.connections,
            rate_limiter=self.rate_limiter,
            cancel_event=options.cancel_event,
            reuse_bunkr=reuse_bunkr,
        )

        self.downloader.coverage = self.coverage
        self.downloader.coverage_keys = {}

    def download_thread(self, url: str) -> bool:
        """Download a whole thread. Returns True when something failed."""
        prepared = self.prepare_thread(url)
        return True if prepared is None else self.download_prepared(prepared)

    def prepare_thread(self, url: str) -> PreparedThread | None:
        """Collect requested pages and resolve links without downloading."""
        self.coverage.reset(url, 'Todas as páginas a partir do link' if self.options.all_pages else f'Limite de {max(self.options.max_pages, 1)} página(s) a partir do link')
        self._resolver_workers = _ResolverWorkers(self)
        try:
            result = self._prepare_thread(url)
            self.coverage.finish_scan('complete' if result is not None else 'interrupted' if self._cancelled() else 'incomplete')
            return result
        except Exception:
            self.coverage.finish_scan('interrupted' if self._cancelled() else 'incomplete')
            raise
        finally:
            self._resolver_workers.close()
            self._resolver_workers = None

    def _prepare_thread(self, url: str) -> PreparedThread | None:
        self.thread_url = url
        self.scan_stats = dict(links=0, queries=0, reused=0, pages=0, files=0,
                               page=0, page_last=0, pages_total=0, pages_done=0,
                               links_total=0, links_done=0, page_links_total=0, page_links_done=0,
                               started_at=time.monotonic(), activity_at=time.monotonic())
        self._scan_cache = {}
        self._scan_seen = set()
        self._scan_plan = []
        self._scan_warning = dict(posts=0, posts_with_links=0, unresolved_hosts=0)
        self._streamed_pages = False
        self._scan_title = ''
        self._scan_posts = 0
        self._scan_last_update = 0.0
        self._scan_page_total_set = False
        self._scan_start_page = 1
        self._scan_last_page_no = 0
        self._on_page = self._prepare_page
        try:
            pages = self._collect_pages(url)
        finally:
            self._on_page = None
        if self._cancelled():
            self._log_cancelled()
            return None
        if not pages:
            self.live_manager.update_log(
                event="Empty thread", details=f"No posts parsed from {url}",
            )
            return None
        title, posts = pages
        self._scan_title, self._scan_posts = title, len(posts)
        root = self._download_root() / sanitize_name(title)
        media_plan = self._scan_plan if self._streamed_pages else self._build_plan(posts, root)
        self._warn_if_session_looks_stale(planned=len(media_plan), **self._scan_warning)
        if self._cancelled():
            self._log_cancelled()
            return None
        self.live_manager.update_log(
            event="Thread parsed",
            details=f"{title} — {len(posts)} posts, {len(media_plan)} files",
        )
        prepared = PreparedThread(title, root, media_plan, len(posts))
        if self.on_prepared:
            self.on_prepared(prepared, True, dict(self.scan_stats))
        return prepared

    def _prepare_page(self, title, posts):
        self._streamed_pages = True
        self._scan_title = title
        self._scan_posts += len(posts)
        root = self._download_root() / sanitize_name(title)
        self._build_plan(posts, root)
        self.scan_stats['pages_done'] = self.scan_stats.get('pages_done',0) + 1
        self._publish_scan(root, force=True)

    def _publish_scan(self, root, force=False):
        if not self.on_prepared:
            return
        now = time.monotonic()
        if not force and now - self._scan_last_update < 0.35:
            return
        if not force:
            self._scan_last_update = now
        plan = self._scan_plan
        self.scan_stats['files'] = len(plan)
        self.on_prepared(PreparedThread(self._scan_title, root, list(plan), self._scan_posts),
                         False, dict(self.scan_stats))

    def download_prepared(
        self, prepared: PreparedThread, selected_keys: set[str] | None = None,
    ) -> bool:
        """Download this queue. None means all; an empty set means none."""
        self.coverage.attach_catalog(prepared)
        known_keys = {media.state_key for media, _ in prepared.plan}
        if selected_keys is not None and not selected_keys <= known_keys:
            raise ValueError("A seleção não pertence à thread analisada.")
        media_plan = [
            (media, folder) for media, folder in prepared.plan
            if selected_keys is None or media.state_key in selected_keys
        ]
        self.coverage.select({m.state_key for m, _ in media_plan})
        if self._cancelled():
            self.coverage.finish_download(True)
            return True
        if not media_plan:
            self.live_manager.update_log(
                event="Nothing to download",
                details=f"Nenhum arquivo selecionado em {prepared.title}",
            )
            return False
        self.live_manager.add_overall_task(prepared.title, num_tasks=len(media_plan))
        state = load_state(prepared.root)
        if self.reuse_bunkr and not self.options.dry_run:
            for record in state.values():
                file_id = record.get("bunkr_file_id") if isinstance(record, dict) else None
                if isinstance(file_id, str) and self._cached_file_is_complete(record, prepared.root):
                    self.downloader.remember_bunkr(file_id, prepared.root / record["path"], record["size"])
        try:
            had_failure = self._run_downloads(media_plan, state, prepared.root)
        finally:
            self.coverage.finish_download(self._cancelled())
        if self._cancelled():
            self._log_cancelled()
        self._report_leftover_parts(prepared.root)
        return had_failure or self._cancelled()

    def _cancelled(self) -> bool:
        event = self.options.cancel_event
        return bool(event and event.is_set())

    def _download_root(self) -> Path:
        """Return the selected GUI root or the normal CLI download root."""
        if self.options.download_path:
            return Path(self.options.download_path)
        return download_root(self.options.custom_path)

    def _wait_until_runnable(self) -> bool:
        """Wait while paused and stop promptly when cancellation is requested."""
        pause_event = self.options.pause_event
        while pause_event is not None and not pause_event.is_set():
            if self._cancelled():
                return False
            pause_event.wait(0.2)
        return not self._cancelled()

    def _log_cancelled(self) -> None:
        self.live_manager.update_log(
            event="Cancelled",
            details="The operation was cancelled by the user.",
        )

    def _report_leftover_parts(self, root: Path) -> None:
        """Warn about (and optionally delete) orphaned .part temp files.

        A .part is an incomplete download interrupted by a network error. They
        are intentionally kept so the next run can resume from the bytes
        already written, but the user should be told they exist — previously
        they silently littered the output folder and looked like a filtering
        bug. With ``--clean-part`` they are removed at the end of the run.
        """
        if self.options.dry_run:
            return
        parts = [p for p in root.rglob("*.part") if p.is_file()]
        if not parts:
            return

        total_bytes = sum(p.stat().st_size for p in parts)
        size_mb = total_bytes / (1024 * 1024)
        if self.options.clean_part:
            removed = 0
            for part in parts:
                try:
                    part.unlink()
                    removed += 1
                except OSError:
                    pass
            self.live_manager.update_log(
                event="Cleaned .part",
                details=(
                    f"Removed {removed}/{len(parts)} incomplete temp file(s) "
                    f"({size_mb:.1f} MB). Re-run without --clean-part to keep "
                    "them for resume."
                ),
            )
        else:
            self.live_manager.update_log(
                event="Incomplete files left",
                details=(
                    f"{len(parts)} file(s) ({size_mb:.1f} MB) are incomplete "
                    ".part downloads interrupted by a network error. They are "
                    "kept for resume on the next run; add --clean-part to delete "
                    "them, or re-run to finish downloading."
                ),
            )

    # Private helpers
    def _collect_pages(self, url: str) -> tuple[str, list[ParsedPost]] | None:
        # A single next-page fetch overlaps link resolution. It never guesses
        # page URLs or gets ahead of the page limit / advertised Next link.
        if not hasattr(self.client, 'fork'):
            return self._collect_pages_serial(url)
        page_client = self.client.fork()
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix='buidl-next-page') as pool:
            self._page_prefetch = (pool, page_client)
            try:
                return self._collect_pages_serial(url)
            finally:
                self._page_prefetch = None
                # Closing the client happens after the one in-flight request.
                pool.shutdown(wait=True, cancel_futures=True)
                page_client.close()

    def _collect_pages_serial(self, url: str) -> tuple[str, list[ParsedPost]] | None:
        posts: list[ParsedPost] = []
        title = ""
        current = url
        pages_left = 10_000 if self.options.all_pages else max(self.options.max_pages, 1)
        prefetched = None
        visited = set()
        page_failed = False

        while current and pages_left > 0:
            if not self._wait_until_runnable():
                break
            if current in visited:
                self.live_manager.update_log(event='Page error', details='Paginação repetida; a busca parou para evitar um ciclo.')
                page_failed = True
                break
            visited.add(current)
            audit_page = ThreadParser(BeautifulSoup('', 'html.parser'), current).page_number()
            self.coverage.page(audit_page, current, 'failed_page', next_url=current)
            try:
                if prefetched is not None:
                    response = prefetched.result()
                    prefetched = None
                    page_client = self._page_prefetch[1]
                    if hasattr(page_client, 'session') and hasattr(self.client, 'session'):
                        self.client.session.cookies.update(page_client.session.cookies)
                else:
                    response = self.client.get(current)
            except Exception as error:  # noqa: BLE001
                self.live_manager.update_log(
                    event="Page error",
                    details=f"{current}: {error}",
                )
                page_failed = True
                break

            if response.status_code in (401, 403):
                body = getattr(response, "text", "").lower()
                protected = any(marker in body for marker in ("ddos-guard", "cf-chl-", "challenge-platform"))
                details = (
                    f"HTTP {response.status_code}: o site exibiu uma proteção anti-bot antes de entregar a thread. "
                    "Isso não confirma que os cookies venceram. Verifique o acesso e a validação normal no navegador."
                    if protected else
                    f"HTTP {response.status_code}: acesso à thread recusado. Verifique a sessão, os cookies e as permissões no site."
                )
                self.live_manager.update_log(
                    event="Access denied",
                    details=details,
                )
                page_failed = True
                break

            if response.status_code >= 400:
                self.live_manager.update_log(
                    event="Page error",
                    details=f"HTTP {response.status_code} for {current}",
                )
                page_failed = True
                break

            soup = BeautifulSoup(response.text, "html.parser")
            parser = ThreadParser(soup, current)
            if not title:
                title = parser.parse_title()
            if not self._scan_page_total_set:
                self._scan_start_page = parser.page_number()
                self._scan_page_total_set = True
            page_number = parser.page_number()
            self._scan_last_page_no = page_number
            self.scan_stats['page'] = page_number
            has_next = parser.next_page_url() is not None
            self.scan_stats['activity_at'] = time.monotonic()
            # The thread's last page is the natural end of the analysis.
            # It is advertised by XenForo's pagination; when absent (or
            # when the page limit cuts it short) the loop itself decides.
            if not has_next:
                end = page_number
            else:
                last = parser.confirmed_last_page()
                if last is not None and last > page_number:
                    end = last if self.options.all_pages else min(
                        last, self._scan_start_page + max(self.options.max_pages, 1) - 1)
                elif not self.options.all_pages:
                    end = self._scan_start_page + max(self.options.max_pages,1) - 1
                else:
                    end = 0
            if end:
                self.scan_stats['page_last'] = max(end,self.scan_stats.get('page_last',0)) if has_next else end
                end = self.scan_stats['page_last']
                self.scan_stats['pages_total'] = max(1, end - self._scan_start_page + 1)

            if has_next and self.scan_stats.get('page_last',0) and page_number >= self.scan_stats['page_last']:
                self.scan_stats['page_last'] = self.scan_stats['pages_total'] = 0

            page_posts = parser.parse_posts()

            if not page_posts and looks_like_login_wall(soup):
                self.live_manager.update_log(
                    event="Login required",
                    details=(
                        f"{current} returned a login/permission page instead of "
                        "posts. Supply a cookies file from a logged-in browser "
                        "session (--cookies path/to/cookies.txt)."
                    ),
                )
                page_failed = True
                break

            self.coverage.page(page_number, current, 'pending', page_posts, next_url=current)
            posts.extend(page_posts)
            self.scan_stats['pages'] = self.scan_stats.get('pages', 0) + 1
            next_url = parser.next_page_url() if pages_left > 1 else None
            prefetch = getattr(self, '_page_prefetch', None)
            if prefetch and next_url and next_url not in visited and not self._cancelled():
                pool, page_client = prefetch
                if hasattr(page_client, 'session') and hasattr(self.client, 'session'):
                    page_client.session.cookies.update(self.client.session.cookies)
                prefetched = pool.submit(page_client.get, next_url)
            callback = getattr(self, "_on_page", None)
            if callback and page_posts:
                callback(title or "thread", page_posts)
            self.live_manager.update_log(
                event="Page parsed",
                details=f"{current} — {len(page_posts)} posts",
            )

            self.coverage.page(page_number, current, 'read', next_url=next_url or '')
            self.coverage.save()
            pages_left -= 1
            current = next_url

        if posts and page_failed and not self._cancelled():
            raise RuntimeError('A análise não foi concluída: uma página falhou. Os resultados parciais foram mantidos; tente atualizar o tópico.')
        scanned = self.scan_stats.get('pages', 0)
        if scanned:
            # Close the progress at the real last processed page even when the
            # thread ended before the advertised page or the page limit hit.
            self.scan_stats['pages_done'] = scanned
            self.scan_stats['pages_total'] = scanned
            self.scan_stats['page_last'] = self._scan_last_page_no or scanned
            self.scan_stats['page'] = self.scan_stats['page_last']
        if not posts:
            return None
        return title or "thread", posts

    def _build_plan(
        self,
        posts: list[ParsedPost],
        root: Path,
    ) -> list[tuple[ResolvedMedia, Path]]:
        plan: list[tuple[ResolvedMedia, Path]] = getattr(self, "_scan_plan", [])
        seen: set[str] = getattr(self, "_scan_seen", set())
        posts_with_links = 0
        unresolved_hosts = 0

        selected = [
            post
            for post in posts
            if not self.options.post_ids
            or post.post_id in self.options.post_ids
            or post.post_number in self.options.post_ids
        ]

        parsed_matches = []
        for post in selected:
            if not self._wait_until_runnable(): break
            parsed_matches.append((post,parse_hosts(post.html_content)))
        by_post = {id(post): matches for post, matches in parsed_matches}
        for post in posts:
            matches = by_post.get(id(post), [])
            known = {m.url for m in matches}
            soup = BeautifulSoup(post.html_content, 'html.parser')
            references = {urljoin(getattr(self, 'thread_url', ''), node.get(attr))
                for selector, attr in (('a[href]', 'href'), ('video[src],source[src],img[src]', 'src'), ('img[data-src]', 'data-src'))
                for node in soup.select(selector) if node.get(attr)}
            other = sorted(u for u in references - known if urlparse(u).scheme in ('http', 'https'))
            self.coverage.post(post, matches, other, excluded=post not in selected,
                               pending=id(post) not in by_post)
        page_links = sum(len(matches) for _,matches in parsed_matches)
        self.scan_stats['page_links_total'] = page_links
        self.scan_stats['page_links_done'] = 0
        self.scan_stats['links_total'] = self.scan_stats.get('links_total',0) + page_links
        self._scan_root = root
        self._publish_scan(root,force=True)

        def jobs():
            nonlocal posts_with_links
            for post,matches in parsed_matches:
                if not self._wait_until_runnable():
                    break
                if not matches:
                    continue

                posts_with_links += 1
                # Associate each thumbnail only with its own link, not an album
                # or an unrelated image elsewhere in the post.
                thumbnails = {}
                base_url = getattr(self, "thread_url", "")
                post_soup = BeautifulSoup(post.html_content, "html.parser")
                for anchor in post_soup.select("a[href]"):
                    image = anchor.select_one("img")
                    if image:
                        src = image.get("data-src") or image.get("src")
                        if src:
                            thumbnails[urljoin(base_url, anchor["href"])] = urljoin(base_url, src)
                for video in post_soup.select("video[poster]"):
                    sources = [video.get("src")] + [node.get("src") for node in video.select("source[src]")]
                    for source in sources:
                        if source and video.get("poster"):
                            thumbnails[urljoin(base_url, source)] = urljoin(base_url, video["poster"])
                destination = root
                if self.options.separate_posts and not self.options.flat:
                    destination = root / sanitize_name(post.label)

                for match in matches:
                    yield match, post.spoilers, (post, thumbnails, destination)

        for context, match, resolved in self._resolve_jobs(jobs()):
            post, thumbnails, destination = context
            if not self._wait_until_runnable():
                break
            self.live_manager.update_log(
                event="Resolved",
                details=(
                    f"[{match.name}] {match.url} -> "
                    f"{len(resolved)} file(s)"
                ),
                verbose_only=True,
            )
            self.coverage.resolved(post, match.url, resolved)
            if not resolved:
                unresolved_hosts += 1

            for media in resolved:
                if media.warning:
                    self.live_manager.update_log(event="Aviso de qualidade", details=media.warning)
                media.post_label = post.label
                media.origin_url = match.url
                if len(resolved) == 1 and not media.thumbnail_url:
                    media.thumbnail_url = thumbnails.get(match.url)
                if self.options.flat:
                    media.subfolder = ""
                key = media.state_key
                if key in seen:
                    self.live_manager.update_log(
                        event="Duplicate",
                        details=f"Already queued: {key}",
                        verbose_only=True,
                    )
                    continue
                seen.add(key)

                if media.resolver is None and not self._passes_filters(
                    media.filename or media.url,
                ):
                    self.coverage.status(key, "filtered")
                    self.live_manager.update_log(
                        event="Filtered",
                        details=f"Excluded by --ignore/--include: {media.filename or key}",
                        verbose_only=True,
                    )
                    continue

                self.live_manager.update_log(
                    event="Queued",
                    details=f"{media.filename or key} <- {media.url}",
                    verbose_only=True,
                )
                plan.append((media, destination))

            if self.on_prepared and plan:
                self._publish_scan(root)

        self.scan_stats["files"] = len(plan)
        warning = self._scan_warning
        warning["posts"] += len(selected)
        warning["posts_with_links"] += posts_with_links
        warning["unresolved_hosts"] += unresolved_hosts
        return plan

    def _resolve_matches(self, matches, passwords):
        for _context, match, resolved in self._resolve_jobs(
                (match, passwords, None) for match in matches):
            yield match, resolved

    def _resolve_jobs(self, jobs):
        """Bounded continuous resolver queue, preserving the source order.

        Workers have separate sessions. Successful results are reused only in
        this scan and with the same passwords. Copy records before annotating
        them with a post, destination or thumbnail.
        """
        cache = getattr(self, "_scan_cache", {})
        pending = deque()
        jobs = iter(jobs)
        shared = getattr(self, '_resolver_workers', None)
        runtime = shared or _ResolverWorkers(self)
        workers = runtime.workers
        pool = runtime.executor
        exhausted = False

        def resolve_one(match, passwords):
            return runtime.resolve(match, passwords)

        try:
            while pending or not exhausted:
                while not exhausted and len(pending) < workers * 2:
                    if self._cancelled():
                        return
                    try:
                        match, passwords, context = next(jobs)
                    except StopIteration:
                        exhausted = True
                        break
                    key = (match.url, tuple(passwords or ()))
                    future = cache.get(key)
                    # A temporary host failure may succeed in a later post.
                    if future is not None and future.done() and not future.result():
                        future = None
                    self.scan_stats["links"] = self.scan_stats.get("links", 0) + 1
                    reused = future is not None
                    if future is None:
                        future = pool.submit(resolve_one, match, passwords)
                        cache[key] = future
                        self.scan_stats["queries"] = self.scan_stats.get("queries", 0) + 1
                    else:
                        self.scan_stats["reused"] = self.scan_stats.get("reused", 0) + 1
                    pending.append((context, match, passwords, future, key, reused))
                if not pending:
                    continue
                context, match, passwords, future, key, reused = pending.popleft()
                while not future.done():
                    if self._cancelled():
                        return
                    wait([future], timeout=0.1)
                    if getattr(self,'_scan_root',None) is not None:
                        self._publish_scan(self._scan_root)
                if not self._wait_until_runnable():
                    return
                result = future.result()
                if reused and not result:
                    # Only successful resolutions may be reused. An earlier
                    # duplicate may have failed temporarily while in flight.
                    result = pool.submit(resolve_one, match, passwords).result()
                    self.scan_stats["queries"] += 1
                    self.scan_stats["reused"] -= 1
                resolved = [replace(media, headers=dict(media.headers) if media.headers else media.headers)
                            for media in result]
                self.scan_stats['links_done'] = self.scan_stats.get('links_done',0) + 1
                self.scan_stats['page_links_done'] = self.scan_stats.get('page_links_done',0) + 1
                self.scan_stats['activity_at'] = time.monotonic()
                yield context, match, resolved
        finally:
            if shared is None:
                runtime.close()

    def _warn_if_session_looks_stale(
        self,
        *,
        posts: int,
        posts_with_links: int,
        unresolved_hosts: int,
        planned: int,
    ) -> None:
        """Flag the "parsed fine but produced nothing" shape of an expired login.

        A 403 is caught upfront, but a session that lapses mid-run (or a forum
        that hides attachments from guests) still returns readable post HTML —
        just with the media links stripped. That looks like success everywhere
        except the file count, so it is called out explicitly here.
        """
        if posts == 0:
            return

        if posts_with_links == 0:
            self.live_manager.update_log(
                event="No media links",
                details=(
                    f"Parsed {posts} posts but none contained a supported host "
                    "link. If this thread should have attachments, your session "
                    "may have expired or the forum hides media from guests — "
                    "re-export cookies.txt and retry with --reset-cookies."
                ),
            )
            return

        if planned == 0 and unresolved_hosts:
            self.live_manager.update_log(
                event="All hosts unresolved",
                details=(
                    f"Found host links in {posts_with_links} posts but resolved "
                    f"0 files ({unresolved_hosts} host pages returned nothing). "
                    "The hosts may require a login, be rate-limiting, or have "
                    "changed layout. Run with --verbose to see each attempt."
                ),
            )
            return

        # Media links exist but most hosts produced nothing: partial breakage.
        if posts_with_links and unresolved_hosts >= max(3, posts_with_links // 2):
            self.live_manager.update_log(
                event="Many unresolved hosts",
                details=(
                    f"{unresolved_hosts} host links resolved to no files while "
                    f"{planned} were queued. Possible expired session or rate "
                    "limiting — check the log and consider --reset-cookies."
                ),
            )

    def _passes_filters(self, filename: str) -> bool:
        if self.options.ignore and matches_any(self.options.ignore, filename):
            self.live_manager.update_summary(TaskResult.SKIPPED, SkipReason.IGNORED_EXTENSION)
            return False
        if self.options.include and not matches_any(self.options.include, filename):
            self.live_manager.update_summary(TaskResult.SKIPPED, SkipReason.NOT_INCLUDED)
            return False
        return True

    def _run_downloads(
        self,
        plan: list[tuple[ResolvedMedia, Path]],
        state: dict,
        root: Path,
    ) -> bool:
        if not hasattr(self, "coverage"):
            self.coverage = Coverage()
        had_failure = False
        workers = max(1, self.options.workers)
        saved_results = 0
        start_lock = threading.Lock()
        host_start = {}

        def checkpoint(key):
            nonlocal saved_results, had_failure
            if self.options.dry_run:
                return
            try:
                record_state(root, key, state[key])
                saved_results += 1
                if saved_results % 100 == 0:
                    save_state(root, state)
            except OSError as error:
                had_failure = True
                self.live_manager.update_log(event="Checkpoint error", details=f"Não foi possível salvar a retomada: {error}")

        def job(index: int, media: ResolvedMedia, folder: Path):  # noqa: ANN202
            if not self._wait_until_runnable():
                return None

            state_key = media.state_key
            if isinstance(self.downloader, MediaDownloader):
                self.downloader.coverage_keys[index] = state_key
            cached = state.get(state_key)
            if self._cached_file_is_complete(cached, root) and not self.options.dry_run:
                self.coverage.status(state_key, "existing")
                self.live_manager.update_summary(
                    TaskResult.SKIPPED,
                    SkipReason.ALREADY_DOWNLOADED,
                )
                self.live_manager.update_task(
                    self.live_manager.add_task(index, total=1),
                    completed=1,
                )
                return None

            reusable = self._reuse_outcome(media, folder, root)
            if reusable is not None:
                return reusable, media

            # A small delay between file starts keeps rate-limiting CDNs
            # (filester, bunkr) happy when several workers run in parallel.
            if self.options.delay:
                host = urlparse(media.source_url or media.url).netloc.lower()
                with start_lock:
                    now = time.monotonic()
                    slot = max(now, host_start.get(host, now))
                    host_start[host] = slot + self.options.delay / workers
                delay = slot - now
                cancel_event = self.options.cancel_event
                if cancel_event is not None:
                    if cancel_event.wait(delay):
                        return None
                else:
                    time.sleep(delay)
            if not self._wait_until_runnable():
                return None

            refresh_attempts = 3 if media.resolver else 1
            last_outcome: DownloadOutcome | None = None
            current = media
            for refresh_attempt in range(refresh_attempts):
                if not self._wait_until_runnable():
                    return None
                reload_cookies = getattr(self.client, "refresh_cookies_if_changed", lambda: False)
                if reload_cookies():
                    self.live_manager.update_log(event="Cookies atualizados", details="O cookies.txt atualizado foi recarregado sem reiniciar a fila.")
                resolution_error = None
                try:
                    if media.resolver == "bunkr" and refresh_attempt:
                        current = refresh_media(media, self.client, prefer_download_page=True)
                    else:
                        current = refresh_media(media, self.client)
                except ResolverAccessError as error:
                    current = None
                    resolution_error = error
                if resolution_error is not None:
                    last_outcome = DownloadOutcome(TaskResult.FAILED, FailReason.HTTP_ERROR, message=str(resolution_error))
                    if media.resolver != "bunkr":
                        return last_outcome, media
                elif current is None:
                    last_outcome = DownloadOutcome(
                        TaskResult.FAILED,
                        FailReason.UNRESOLVED,
                        message="não foi possível gerar um link temporário novo",
                    )
                else:
                    if current.resolver and not self._passes_filters(
                        current.filename or current.url,
                    ):
                        self.coverage.status(state_key, "filtered")
                        return None
                    track_transfer = getattr(self.live_manager, "item_transfer", None)
                    began = time.monotonic()
                    try:
                        last_outcome = self.downloader.download(current, folder, index)
                    finally:
                        if track_transfer:
                            track_transfer(index, time.monotonic() - began, urlparse(current.url).hostname,
                                           current.filename)

                refreshable = (
                    current is None
                    or bool(re.search(r"HTTP (401|403|404|410)\b|HTML", last_outcome.message, re.I))
                    or (media.resolver == "bunkr" and last_outcome.http_status in TRANSIENT_HTTP_STATUSES)
                )
                if (
                    last_outcome.result is not TaskResult.FAILED
                    or not media.resolver
                    or refresh_attempt >= refresh_attempts - 1
                    or not refreshable
                ):
                    return last_outcome, current or media

                self.live_manager.update_log(
                    event="Refreshing link",
                    details=(
                            f"{(current or media).filename or media.filename}: renovando link "
                        f"temporário após {last_outcome.message or 'falha de rede'} "
                        f"({refresh_attempt + 1}/{refresh_attempts - 1})"
                    ),
                    verbose_only=True,
                )
                if refresh_attempt < refresh_attempts - 1:
                    delay = 0.8 * (refresh_attempt + 1)
                    if self.options.cancel_event is None:
                        time.sleep(delay)
                    elif self.options.cancel_event.wait(delay):
                        return None

            return last_outcome, current or media

        def stored_job(index: int, media: ResolvedMedia, folder: Path):  # noqa: ANN202
            if self._cancelled():
                return None
            started = getattr(self.live_manager, "item_started", None)
            notify = getattr(self.live_manager, "item_result", None)
            if started:
                started(index)
            try:
                result = job(index, media, folder)
            except Exception as error:
                result = DownloadOutcome(TaskResult.FAILED, FailReason.UNRESOLVED,
                                         message=summarize_error(str(error))), media
            if result is None and notify:
                notify(index, None)
            if result is None:
                return None
            outcome, effective_media = result
            if self._cancelled() and outcome.result is TaskResult.FAILED:
                if notify:
                    notify(index, None)
                return None
            try:
                outcome = self._finalize_outcome(outcome, media, root)
            except Exception as error:  # noqa: BLE001 - a destination failure belongs to this file
                outcome = DownloadOutcome(
                    TaskResult.FAILED, FailReason.WRITE_ERROR, message=str(error),
                )
            audit_status = ('completed' if outcome.result is TaskResult.COMPLETED else
                            'existing' if outcome.reason is SkipReason.ALREADY_DOWNLOADED else
                            'skipped' if outcome.result is TaskResult.SKIPPED else 'failed')
            self.coverage.status(media.state_key, audit_status, outcome.message)
            timing = notify(index, outcome) if notify else None
            return outcome, effective_media, timing

        def completed_jobs(executor):
            pending = {}
            jobs = iter(enumerate(plan))
            exhausted = False
            while pending or not exhausted:
                while not exhausted and len(pending) < workers * 2:
                    if self._cancelled():
                        exhausted = True
                        break
                    try:
                        index, (media, folder) = next(jobs)
                    except StopIteration:
                        exhausted = True
                        break
                    pending[executor.submit(stored_job, index, media, folder)] = media
                if not pending:
                    break
                done, _ = wait(pending, return_when=FIRST_COMPLETED)
                for future in done:
                    yield future, pending.pop(future)

        with ThreadPoolExecutor(max_workers=workers) as executor:
            for future, media in completed_jobs(executor):
                try:
                    result = future.result()
                except Exception as error:  # noqa: BLE001
                    had_failure = True
                    self.live_manager.update_summary(TaskResult.FAILED, FailReason.UNRESOLVED)
                    message = summarize_error(str(error))
                    self.live_manager.update_log(
                        event="Unexpected error",
                        details=(
                            f"{media.filename or 'arquivo sem nome'} — {message}\n"
                            f"URL: {media.state_key}"
                        ),
                    )
                    state[media.state_key] = {
                        "status": "failed",
                        "filename": media.filename or "",
                        "reason": FailReason.UNRESOLVED.name,
                        "message": message,
                    }
                    checkpoint(media.state_key)
                    continue

                if result is None:
                    continue
                outcome, effective_media, timing = result

                self.live_manager.update_summary(outcome.result, outcome.reason)
                state_key = media.state_key

                if outcome.result is TaskResult.FAILED:
                    had_failure = True
                    message = self._failure_message(outcome.reason, outcome.message)
                    state[state_key] = {
                        "status": "failed",
                        "filename": effective_media.filename or media.filename or "",
                        "reason": (
                            outcome.reason.name if outcome.reason is not None else "UNKNOWN"
                        ),
                        "message": message,
                        "http_status": outcome.http_status,
                    }
                    self.live_manager.update_log(
                        event="Download failed",
                        details=(
                            f"{effective_media.filename or media.filename or 'arquivo sem nome'} "
                            f"— {message}\nURL: {state_key}"
                        ),
                    )
                elif (
                    outcome.path
                    and outcome.result in (TaskResult.COMPLETED, TaskResult.SKIPPED)
                    and outcome.reason in (None, SkipReason.ALREADY_DOWNLOADED)
                ):
                    state[state_key] = self._completed_state(outcome.path, root)
                    if effective_media.bunkr_file_id:
                        state[state_key]["bunkr_file_id"] = effective_media.bunkr_file_id
                else:
                    state[state_key] = {
                        "status": outcome.result.name.lower(),
                        "filename": effective_media.filename or media.filename or "",
                    }

                if timing:
                    state[state_key]["timing"] = timing
                checkpoint(state_key)
                if outcome.result is TaskResult.COMPLETED and outcome.path:
                    self.live_manager.update_log(
                        event="Downloaded",
                        details=outcome.path.name,
                    )

        if not self.options.dry_run:
            save_state(root, state)

        return had_failure

    def _reuse_outcome(self, media, folder: Path, root: Path) -> DownloadOutcome | None:  # noqa: ANN001
        """Optional platform staging recovery, before resolving a fresh URL."""
        return None

    def _finalize_outcome(self, outcome: DownloadOutcome, media, root: Path) -> DownloadOutcome:  # noqa: ANN001
        """Platform storage commit, before counting or recording success."""
        return outcome

    @staticmethod
    def _state_status(value: object) -> str:
        if isinstance(value, str):
            return value
        if isinstance(value, dict):
            return str(value.get("status") or "")
        return ""

    @classmethod
    def _cached_file_is_complete(cls, cached: object, root: Path) -> bool:
        """Validate the recorded destination and size before skipping."""
        if not isinstance(cached, dict) or cls._state_status(cached) != "completed":
            return False
        relative_path = cached.get("path")
        expected_size = cached.get("size")
        if not isinstance(relative_path, str) or not isinstance(expected_size, int):
            return False
        try:
            root_resolved = root.resolve()
            candidate = (root / relative_path).resolve()
            candidate.relative_to(root_resolved)
            return candidate.is_file() and candidate.stat().st_size == expected_size > 0
        except (ValueError, OSError, RuntimeError):
            return False

    @staticmethod
    def _completed_state(path: Path, root: Path) -> dict[str, object]:
        return {
            "status": "completed",
            "path": path.resolve().relative_to(root.resolve()).as_posix(),
            "size": path.stat().st_size,
        }

    @staticmethod
    def _failure_message(reason, raw_message: str) -> str:  # noqa: ANN001
        if reason is FailReason.WRITE_ERROR:
            return f"erro ao gravar no disco: {raw_message or 'motivo desconhecido'}"
        if reason is FailReason.UNRESOLVED:
            return raw_message or "não foi possível renovar ou resolver o link"
        if reason in (FailReason.HTTP_ERROR, FailReason.NETWORK_ERROR):
            return summarize_error(raw_message)
        return summarize_error(raw_message) if raw_message else "falha desconhecida"
