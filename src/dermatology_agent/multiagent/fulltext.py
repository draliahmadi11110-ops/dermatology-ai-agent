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


def xml_to_text(xml: str, limit: int = 120_000) -> str:
    text = re.sub(r"<ref-list[\s\S]*?</ref-list>", " ", xml, flags=re.I)
    text = re.sub(r"</(p|sec|title|abstract|li|tr)>", "\n\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    for entity, char in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"),
                         ("&quot;", '"'), ("&#39;", "'"), ("&apos;", "'")):
        text = text.replace(entity, char)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()[:limit]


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
