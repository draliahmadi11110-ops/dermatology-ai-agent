"""Open-access full-text resolution and Dari translation helpers.

Mirror of the online PWA endpoints (/v2/research/fulltext and
/v2/research/translate). Open access only: Europe PMC full-text XML,
PMC OA and Unpaywall best OA location. Paywalls are never bypassed;
when no OA copy exists the caller gets the abstract plus a Dari notice.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

OA_HOSTS = (
    "ebi.ac.uk", "europepmc.org", "ncbi.nlm.nih.gov", "nih.gov",
    "frontiersin.org", "plos.org", "mdpi.com", "nature.com",
    "springer.com", "biomedcentral.com", "hindawi.com", "wiley.com",
    "oup.com", "cambridge.org", "sagepub.com", "tandfonline.com",
    "karger.com", "dovepress.com", "cureus.com", "jamanetwork.com",
    "bmj.com", "thelancet.com", "nejm.org",
)

PAYWALL_NOTICE_DARI = (
    "متن کامل آزاد نیست — چکیده و مشخصات دانلود می‌شود. "
    "برای متن کامل از کتابخانه یا ناشر استفاده کنید؛ دورزدن پرداخت انجام نمی‌شود."
)


def oa_host_ok(url: str) -> bool:
    """True only for HTTPS URLs on allowlisted scholarly hosts (SSRF guard)."""
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme != "https" or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    return any(host == h or host.endswith("." + h) for h in OA_HOSTS)


def xml_to_text(xml: str, limit: int = 0) -> str:
    text = xml
    text = re.sub(r"</(p|sec|title|abstract|li|tr)>", "\n\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    for entity, char in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"),
                         ("&quot;", '"'), ("&#39;", "'"), ("&apos;", "'")):
        text = text.replace(entity, char)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = text.strip()
    return text[:limit] if limit else text


def chunk_text(text: str, size: int = 900) -> list[str]:
    chunks: list[str] = []
    rest = (text or "").strip()
    while len(rest) > size:
        cut = rest.rfind(". ", 0, size)
        if cut < size * 0.5:
            cut = rest.rfind(" ", 0, size)
        if cut <= 0:
            cut = size
        chunks.append(rest[: cut + 1].strip())
        rest = rest[cut + 1 :].strip()
    if rest:
        chunks.append(rest)
    return chunks


def valid_article_id(doi: str = "", pmid: str = "") -> bool:
    return bool(re.fullmatch(r"10\.\d{4,9}/\S+", doi or "")
                or re.fullmatch(r"\d+", pmid or ""))


def xml_to_blocks(xml: str) -> list[dict]:
    """Structured blocks: headings, paragraphs, tables, captions, references.

    Every paragraph is preserved in order; references stay Latin/unchanged.
    No length cap: completeness is the contract (translation is line-by-line).
    """
    text = xml or ""
    refs: list[str] = []

    def _refs(match: re.Match) -> str:
        items = re.findall(r"<ref[\s>][\s\S]*?</ref>", match.group(0), flags=re.I)
        cleaned = [_clean(i) for i in items if _clean(i)]
        refs.extend(cleaned or ([_clean(match.group(0))] if _clean(match.group(0)) else []))
        return " "

    text = re.sub(r"<ref-list[\s\S]*?</ref-list>", _refs, text, flags=re.I)
    table_blocks: list[dict] = []

    def _table(match: re.Match) -> str:
        frag = match.group(0)
        cap = re.search(r"<caption[\s\S]*?</caption>", frag, flags=re.I)
        if cap and _clean(cap.group(0)):
            table_blocks.append({"type": "caption", "text": _clean(cap.group(0))})
        for row in re.findall(r"<tr[\s>][\s\S]*?</tr>", frag, flags=re.I):
            cells = [_clean(c) for c in
                     re.findall(r"<t[dh][\s>][\s\S]*?</t[dh]>", row, flags=re.I)]
            cells = [c for c in cells if c]
            if cells:
                table_blocks.append({"type": "table", "text": " | ".join(cells)})
        return f"\n@@BLOCKS{len(table_blocks)}@@\n"

    text = re.sub(r"<table-wrap[\s\S]*?</table-wrap>", _table, text, flags=re.I)

    def _fig(match: re.Match) -> str:
        cap = re.search(r"<caption[\s\S]*?</caption>", match.group(0), flags=re.I)
        if cap and _clean(cap.group(0)):
            table_blocks.append({"type": "caption", "text": _clean(cap.group(0))})
        return f"\n@@BLOCKS{len(table_blocks)}@@\n"

    text = re.sub(r"<fig[\s>][\s\S]*?</fig>", _fig, text, flags=re.I)
    ordered: list[dict] = []
    consumed = 0
    pattern = re.compile(
        r"<title[\s>][\s\S]*?</title>|<abstract[\s>][\s\S]*?</abstract>"
        r"|<p[\s>][\s\S]*?</p>|<li[\s>][\s\S]*?</li>"
        r"|<h[1-4][\s>][\s\S]*?</h[1-4]>|@@BLOCKS\d+@@", re.I)
    for match in pattern.finditer(text):
        frag = match.group(0)
        if frag.startswith("@@BLOCKS"):
            upto = int(re.sub(r"\D", "", frag))
            while consumed < upto:
                ordered.append(table_blocks[consumed])
                consumed += 1
            continue
        if frag.lower().startswith("<abstract"):
            ordered.append({"type": "heading", "text": "Abstract"})
            inner = [_clean(q) for q in
                     re.findall(r"<p[\s>][\s\S]*?</p>", frag, flags=re.I)]
            inner = [t for t in inner if t]
            if inner:
                ordered.extend({"type": "paragraph", "text": t} for t in inner)
            elif _clean(frag):
                ordered.append({"type": "paragraph", "text": _clean(frag)})
            continue
        kind = "heading" if re.match(r"<(title|h[1-4])", frag, re.I) else "paragraph"
        cleaned = _clean(frag)
        if len(cleaned) > 1:
            ordered.append({"type": kind, "text": cleaned})
    while consumed < len(table_blocks):
        ordered.append(table_blocks[consumed])
        consumed += 1
    dedup = [b for i, b in enumerate(ordered)
             if i == 0 or b["text"] != ordered[i - 1]["text"]]
    if refs:
        dedup.append({"type": "heading", "text": "References"})
        dedup.extend({"type": "reference", "text": t} for t in refs)
    return dedup


def _clean(fragment: str) -> str:
    text = re.sub(r"<[^>]+>", " ", fragment or "")
    for entity, char in (("&nbsp;", " "), ("&amp;", "&"), ("&lt;", "<"),
                         ("&gt;", ">"), ("&quot;", '"'),
                         ("&#39;", "'"), ("&apos;", "'")):
        text = text.replace(entity, char)
    return re.sub(r"\s+", " ", text).strip()


def translate_blocks(blocks, translator):
    """Translate every block paragraph-by-paragraph, without reduction.

    ``translator`` maps one paragraph string to its Dari translation.
    References pass through unchanged. Output count == input count,
    however long the article is; there is no character cap.
    """
    out = []
    for block in blocks:
        if block.get("type") == "reference":
            out.append(dict(block))
            continue
        chunks = chunk_text(block.get("text", ""), 900) or [""]
        translated = " ".join(translator(chunk) for chunk in chunks)
        out.append({"type": block.get("type", "paragraph"), "text": translated})
    assert len(out) == len(blocks)
    return out
