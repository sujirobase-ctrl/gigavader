"""Shared media model and resolvers for direct links, images and galleries."""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from src.config import ARCHIVE_EXTENSIONS, AUDIO_EXTENSIONS, IMAGE_EXTENSIONS, VIDEO_EXTENSIONS
from src.file_utils import filename_from_url, sanitize_name
from src.http_client import HttpClient

MEDIA_EXTENSIONS = (
    IMAGE_EXTENSIONS + VIDEO_EXTENSIONS + AUDIO_EXTENSIONS + ARCHIVE_EXTENSIONS
)


@dataclass
class ResolvedMedia:
    """A file to download, optionally backed by a renewable source page."""

    url: str
    filename: str
    subfolder: str = ""
    headers: dict[str, str] | None = None
    source_url: str | None = None
    resolver: str | None = None
    thumbnail_url: str | None = None
    post_label: str = ""
    origin_url: str | None = None
    warning: str | None = None
    bunkr_file_id: str | None = None

    @property
    def state_key(self) -> str:
        """Stable key used across refreshes of short-lived signed URLs."""
        return self.source_url or self.url


def is_direct_media(url: str) -> bool:
    """Whether the URL already points at a media file."""
    path = urlparse(url).path.lower()
    return path.endswith(MEDIA_EXTENSIONS)


def _soup_of(client: HttpClient, url: str) -> BeautifulSoup:
    return client.get_soup(url)


def _meta_content(soup: BeautifulSoup, *properties: str) -> str | None:
    for prop in properties:
        node = soup.find("meta", attrs={"property": prop}) or soup.find(
            "meta", attrs={"name": prop},
        )
        if node and node.get("content"):
            return node["content"]
    return None


# --- Individual resolvers ----------------------------------------------------


def _resolve_direct(url: str, _client: HttpClient) -> list[ResolvedMedia]:
    """Treat the URL as an already-direct media link."""
    if not is_direct_media(url):
        return []

    parsed = urlparse(url)
    hostname = (parsed.hostname or "").casefold()

    # Goonbox pages commonly expose both the original and a medium thumbnail
    # such as ``photo.md.jpg``.  The thumbnail endpoint is frequently removed
    # while ``photo.jpg`` remains valid, so normalize both entries to the same
    # original URL.  ThreadDownloader can then de-duplicate them before any
    # network request is made.
    if hostname == "goonbox.cr" and "/images/" in parsed.path.casefold():
        url = re.sub(r"\.(?:md|th)(\.[a-z0-9]{2,5})(?=\?|$)", r"\1", url, flags=re.IGNORECASE)

    headers = None
    if hostname == "i.redd.it":
        # A document-style Accept header (and stale browser cookies) can make
        # Reddit's image CDN return an HTML interstitial for an existing image.
        headers = {
            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
            "Referer": "https://www.reddit.com/",
            "Cookie": "",
        }

    return [ResolvedMedia(url=url, filename=filename_from_url(url), headers=headers)]


def _resolve_nitter(url: str, _client: HttpClient) -> list[ResolvedMedia]:
    """Rewrite nitter proxy image URLs back to pbs.twimg.com."""
    rewritten = re.sub(
        r"https?://nitter\.[^/]+/pic/(orig/)?media%2F(.+)",
        r"https://pbs.twimg.com/media/\2",
        url,
        flags=re.IGNORECASE,
    )
    return [ResolvedMedia(url=rewritten, filename=filename_from_url(rewritten))]


def _resolve_imagevenue(url: str, client: HttpClient) -> list[ResolvedMedia]:
    """Follow the interstitial page to the full-size image."""
    soup = _soup_of(client, url)
    node = soup.select_one(".col-md-12 > a > img") or soup.select_one("#main-image")
    if node is None or not node.get("src"):
        return []
    src = urljoin(url, node["src"])
    return [ResolvedMedia(url=src, filename=filename_from_url(src))]


def _resolve_meta_image(url: str, client: HttpClient) -> list[ResolvedMedia]:
    """Generic image-host resolver via og:image / twitter:image."""
    soup = _soup_of(client, url)
    src = _meta_content(soup, "og:image", "twitter:image")

    if not src:
        node = (
            soup.select_one("#image-viewer-container img")
            or soup.select_one(".image-viewer img")
            or soup.select_one("img.centred")
            or soup.select_one("link[rel='image_src']")
        )
        if node is not None:
            src = node.get("src") or node.get("href")

    if not src:
        return []

    src = urljoin(url, src)
    src = re.sub(r"\.md(\.[a-z0-9]{2,4})$", r"\1", src)  # strip thumbnail marker
    src = re.sub(r"\.th(\.[a-z0-9]{2,4})$", r"\1", src)
    return [ResolvedMedia(url=src, filename=filename_from_url(src))]


def _resolve_postimg(url: str, client: HttpClient) -> list[ResolvedMedia]:
    """postimg.cc single image."""
    soup = _soup_of(client, url)
    node = soup.select_one("#main-image") or soup.select_one("a#download")
    src = None
    if node is not None:
        src = node.get("src") or node.get("href")
    if not src:
        src = _meta_content(soup, "og:image")
    if not src:
        return []
    src = urljoin(url, src).split("?")[0]
    return [ResolvedMedia(url=src, filename=filename_from_url(src))]


def _resolve_pixhost(url: str, client: HttpClient) -> list[ResolvedMedia]:
    """pixhost.to thumbnails map directly to the image server."""
    if "/thumbs/" in url or re.match(r"https?://t\d*\.pixhost\.to/", url):
        direct = url.replace("/thumbs/", "/images/")
        direct = re.sub(r"https?://t(\d*)\.pixhost\.to", r"https://img\1.pixhost.to", direct)
        return [
            ResolvedMedia(
                url=direct,
                filename=filename_from_url(direct),
                headers={"Referer": "https://pixhost.to/"},
            ),
        ]
    return _resolve_meta_image(url, client)


def _resolve_imgbox(url: str, client: HttpClient) -> list[ResolvedMedia]:
    """imgbox thumbnails and single pages."""
    if re.match(r"https?://(thumbs|images)\d*\.imgbox\.com/", url):
        direct = re.sub(r"https?://thumbs(\d*)\.imgbox\.com", r"https://images\1.imgbox.com", url)
        direct = direct.replace("_t.", "_o.")
        return [ResolvedMedia(url=direct, filename=filename_from_url(direct))]
    return _resolve_meta_image(url, client)


def _resolve_gallery(url: str, client: HttpClient) -> list[ResolvedMedia]:
    """Generic album page: collect item links, then resolve each one."""
    soup = _soup_of(client, url)
    folder = sanitize_name(
        (soup.select_one("h1") or soup.select_one("title")).get_text(strip=True)
        if (soup.select_one("h1") or soup.select_one("title"))
        else "album",
    )

    candidates: list[str] = []
    for anchor in soup.select("a[href]"):
        href = urljoin(url, anchor["href"])
        if is_direct_media(href):
            candidates.append(href)

    for img in soup.select("img[src]"):
        src = urljoin(url, img["src"])
        src = re.sub(r"\.(md|th)(\.[a-z0-9]{2,4})$", r"\2", src)
        if is_direct_media(src):
            candidates.append(src)

    seen: set[str] = set()
    resolved: list[ResolvedMedia] = []
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        resolved.append(
            ResolvedMedia(
                url=candidate,
                filename=filename_from_url(candidate),
                subfolder=folder,
            ),
        )
    return resolved
