"""Helpers shared by the site modules: page loading and a tiny HTML tree."""

from __future__ import annotations

import re
from html.parser import HTMLParser

from ticketwatch.models import Blocked, Theatre

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


def load(page, url: str, settle_ms: int = 2000):
    """Open a URL in the shared browser page and wait for it to settle. Raises Blocked."""
    resp = page.goto(url, wait_until="domcontentloaded", timeout=60_000)
    try:
        page.wait_for_load_state("networkidle", timeout=20_000)
    except Exception:
        pass
    page.wait_for_timeout(settle_ms)
    title = (page.title() or "").lower()
    status = resp.status if resp else None
    if status in (403, 429) or "access denied" in title or "just a moment" in title or "attention required" in title:
        raise Blocked(f"blocked by the site (HTTP {status or '?'})")
    return resp


class Node:
    __slots__ = ("tag", "attrs", "children", "parent")

    def __init__(self, tag: str, attrs: dict, parent: "Node | None"):
        self.tag, self.attrs, self.children, self.parent = tag, attrs, [], parent

    @property
    def cls(self) -> str:
        return self.attrs.get("class") or ""

    def has_class(self, suffix: str) -> bool:
        """True if any class ends with `suffix` (CSS-module names carry a hash prefix)."""
        return any(c.endswith(suffix) for c in self.cls.split())

    def iter(self):
        for c in self.children:
            if isinstance(c, Node):
                yield c
                yield from c.iter()

    def find_all(self, pred) -> list["Node"]:
        return [n for n in self.iter() if pred(n)]

    def find(self, pred) -> "Node | None":
        return next((n for n in self.iter() if pred(n)), None)

    def text(self) -> str:
        parts = []
        for c in self.children:
            parts.append(c if isinstance(c, str) else c.text())
        return re.sub(r"\s+", " ", " ".join(parts)).strip()

    def own_text(self) -> str:
        return re.sub(r"\s+", " ", " ".join(c for c in self.children if isinstance(c, str))).strip()


class _TreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root", {}, None)
        self.cur = self.root
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
            return
        node = Node(tag, dict(attrs), self.cur)
        self.cur.children.append(node)
        if tag not in VOID:
            self.cur = node

    def handle_startendtag(self, tag, attrs):
        if tag not in ("script", "style"):
            self.cur.children.append(Node(tag, dict(attrs), self.cur))

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
            return
        n = self.cur
        while n is not self.root and n.tag != tag:
            n = n.parent
        if n is not self.root:
            self.cur = n.parent

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.cur.children.append(data)


def parse_html(html: str) -> Node:
    b = _TreeBuilder()
    b.feed(html)
    b.close()
    return b.root


def merge_theatres(groups: list[list[Theatre]]) -> list[Theatre]:
    """Combine the per-language pages of one date: same cinema id -> one theatre with all its shows."""
    def key(s):
        return s.start, s.session_id, s.language, s.screen, s.format

    by_id: dict[str, Theatre] = {}
    for theatres in groups:
        for t in theatres:
            if t.id in by_id:
                seen = {key(s) for s in by_id[t.id].shows}
                by_id[t.id].shows += [s for s in t.shows if key(s) not in seen]
            else:
                by_id[t.id] = Theatre(t.id, t.name, list(t.shows), t.distance_km, t.url)
    for t in by_id.values():
        t.shows.sort(key=lambda s: s.start)
    return list(by_id.values())
