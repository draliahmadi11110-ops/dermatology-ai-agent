"""Stdlib-only multi-page PDF writer with Dari/Arabic RTL shaping.

Uses the embedded Noto Naskh Arabic font (SIL OFL 1.1, see font_naskh.py)
as a Type0/CIDFontType2 font with Identity-H encoding and a ToUnicode map,
so shaped Dari text renders and extracts as the original logical text.
Latin-script runs use the standard Helvetica font (WinAnsi). Shaping uses
the font's own GSUB fina/init/medi substitution maps; bidi handling is a
pragmatic run-level implementation (Arabic runs RTL, Latin/digit runs LTR,
run order reversed for RTL paragraphs). It is not a full UAX #9 engine:
deeply nested embeddings and Arabic ligatures beyond letter joining are
out of scope and documented as a limit.
"""

from __future__ import annotations

import re
import zlib

from . import font_naskh

_ARABIC = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")
_TRANSPARENT = set(range(0x064B, 0x0660)) | {0x0670, 0x0640} | set(
    range(0x06D6, 0x06DD)
) | set(range(0x06DF, 0x06E5)) | {0x06E7, 0x06E8} | set(range(0x06EA, 0x06EE))
_ZWNJ = "‌"
_PAGE_W, _PAGE_H, _MARGIN = 595, 842, 56
_LINE_HEIGHT = 22


def _is_arabic(char: str) -> bool:
    return bool(_ARABIC.match(char))


def _joining(char: str) -> str:
    """dual / right / none joining class from the font's GSUB coverage."""
    glyph = font_naskh.CMAP.get(ord(char), 0)
    if not glyph:
        return "none"
    if glyph in font_naskh.INIT:
        return "dual"
    if glyph in font_naskh.FINA:
        return "right"
    return "none"


def shape_arabic(text: str) -> list[tuple[int, str]]:
    """Shape one Arabic run; return (glyph_id, logical_char) in visual order."""
    chars = [c for c in text]
    shaped: list[tuple[int, str]] = []
    # Determine joining neighbours, skipping transparent marks; ZWNJ breaks.
    def neighbour(index: int, step: int) -> str | None:
        i = index + step
        while 0 <= i < len(chars):
            if chars[i] == _ZWNJ:
                return None
            if ord(chars[i]) in _TRANSPARENT:
                i += step
                continue
            return chars[i]
        return None

    for index, char in enumerate(chars):
        if char == _ZWNJ:
            continue
        glyph = font_naskh.CMAP.get(ord(char), 0)
        if ord(char) in _TRANSPARENT or not _is_arabic(char):
            shaped.append((glyph, char))
            continue
        prev = neighbour(index, -1)
        nxt = neighbour(index, 1)
        joins_prev = (
            prev is not None
            and _joining(prev) == "dual"
            and _joining(char) in ("dual", "right")
        )
        joins_next = (
            nxt is not None
            and _joining(char) == "dual"
            and _joining(nxt) in ("dual", "right")
        )
        if joins_prev and joins_next:
            glyph = font_naskh.MEDI.get(glyph, glyph)
        elif joins_prev:
            glyph = font_naskh.FINA.get(glyph, glyph)
        elif joins_next:
            glyph = font_naskh.INIT.get(glyph, glyph)
        shaped.append((glyph, char))
    shaped.reverse()  # logical -> visual for RTL run
    return shaped


def _runs(text: str) -> list[tuple[str, str]]:
    """Split into (kind, text) runs: 'ar' Arabic, 'lat' other."""
    runs: list[tuple[str, str]] = []
    for char in text:
        kind = "ar" if _is_arabic(char) or char == _ZWNJ else "lat"
        # Neutral spaces/punctuation attach to the previous run.
        if char in " .,;:!?()[]«»-–—/\\" and runs:
            kind = runs[-1][0]
        if runs and runs[-1][0] == kind:
            runs[-1] = (kind, runs[-1][1] + char)
        else:
            runs.append((kind, char))
    return [(kind, run.strip()) for kind, run in runs if run.strip()]


def _glyph_width(glyph: int, size: float) -> float:
    if 0 <= glyph < len(font_naskh.WIDTHS):
        return font_naskh.WIDTHS[glyph] / font_naskh.FONT_UNITS_PER_EM * size
    return 0.5 * size


def _text_width(text: str, size: float) -> float:
    width = 0.0
    for kind, run in _runs(text):
        if kind == "ar":
            width += sum(_glyph_width(g, size) for g, _ in shape_arabic(run))
        else:
            width += len(run) * 0.52 * size  # Helvetica approximation
        width += 0.3 * size
    return width


def _wrap(text: str, size: float, max_width: float) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines, current = [], ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if current and _text_width(candidate, size) > max_width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def _line_ops(text: str, size: float, y: float, rtl: bool) -> tuple[bytes, dict[int, str]]:
    """Content-stream ops for one line; returns (ops, glyph->unicode)."""
    max_width = _PAGE_W - 2 * _MARGIN
    width = min(_text_width(text, size), max_width)
    x = _PAGE_W - _MARGIN - width if rtl else _MARGIN
    runs = _runs(text)
    if rtl:
        runs = list(reversed(runs))
    ops: list[bytes] = []
    to_unicode: dict[int, str] = {}
    cursor = x
    for kind, run in runs:
        if kind == "ar":
            shaped = shape_arabic(run)
            for glyph, char in shaped:
                to_unicode.setdefault(glyph, char)
            hex_text = "".join(f"{glyph:04X}" for glyph, _ in shaped)
            ops.append(
                f"BT /F1 {size:g} Tf {cursor:.1f} {y:.1f} Td <{hex_text}> Tj ET".encode()
            )
            cursor += sum(_glyph_width(g, size) for g, _ in shaped) + 0.3 * size
        else:
            safe = run.encode("cp1252", errors="replace").decode("cp1252")
            escaped = safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            ops.append(
                f"BT /F2 {size:g} Tf {cursor:.1f} {y:.1f} Td ({escaped}) Tj ET".encode(
                    "cp1252", errors="replace"
                )
            )
            cursor += len(run) * 0.52 * size + 0.3 * size
    return b"\n".join(ops), to_unicode


def build_pdf_multipage(
    title: str,
    blocks: list[tuple[str, str]],
) -> bytes:
    """blocks: list of (kind, text); kind in title/heading/paragraph."""
    max_width = _PAGE_W - 2 * _MARGIN
    lines: list[tuple[float, str, bool]] = []  # size, text, rtl
    for kind, text in blocks:
        size = {"title": 18, "heading": 14}.get(kind, 11.5)
        rtl = bool(_ARABIC.search(text))
        for line in _wrap(text, size, max_width):
            lines.append((size, line, rtl))
        lines.append((6, "", rtl))
    lines_per_page = int((_PAGE_H - 2 * _MARGIN) // _LINE_HEIGHT)
    pages = [
        lines[i : i + lines_per_page] for i in range(0, max(len(lines), 1), lines_per_page)
    ]

    page_streams: list[bytes] = []
    to_unicode: dict[int, str] = {}
    used_glyphs: set[int] = set()
    for page in pages:
        ops = []
        y = _PAGE_H - _MARGIN
        for size, text, rtl in page:
            if text:
                line_ops, mapping = _line_ops(text, size, y, rtl)
                ops.append(line_ops)
                to_unicode.update(mapping)
                used_glyphs.update(mapping)
            y -= _LINE_HEIGHT if size > 6 else 10
        page_streams.append(b"\n".join(ops))

    # ToUnicode CMap
    bfchar = []
    items = sorted(to_unicode.items())
    for i in range(0, len(items), 100):
        chunk = items[i : i + 100]
        bfchar.append(f"{len(chunk)} beginbfchar")
        for glyph, char in chunk:
            bfchar.append(f"<{glyph:04X}> <{ord(char):04X}>")
        bfchar.append("endbfchar")
    cmap_text = (
        "/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
        "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
        "/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n"
        "1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n"
        + "\n".join(bfchar)
        + "\nendcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n"
    ).encode()

    font_data = font_naskh.font_bytes()
    font_stream = zlib.compress(font_data, 9)
    widths = " ".join(
        f"{g} [{font_naskh.WIDTHS[g] if g < len(font_naskh.WIDTHS) else 500}]"
        for g in sorted(used_glyphs)
    )

    # Object layout: 1 catalog, 2 pages, 3.. page/content pairs, then fonts.
    objects: list[bytes] = []
    page_ids = [3 + 2 * i for i in range(len(pages))]
    font_id = 3 + 2 * len(pages)
    descendant_id, descriptor_id, fontfile_id, tounicode_id, helvetica_id = (
        font_id + 1,
        font_id + 2,
        font_id + 3,
        font_id + 4,
        font_id + 5,
    )
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    for i, stream in enumerate(page_streams):
        compressed = zlib.compress(stream, 9)
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_PAGE_W} {_PAGE_H}] "
            f"/Contents {page_ids[i] + 1} 0 R /Resources << /Font "
            f"<< /F1 {font_id} 0 R /F2 {helvetica_id} 0 R >> >> >>".encode()
        )
        objects.append(
            b"<< /Length " + str(len(compressed)).encode()
            + b" /Filter /FlateDecode >>\nstream\n" + compressed + b"\nendstream"
        )
    objects.append(
        f"<< /Type /Font /Subtype /Type0 /BaseFont /NotoNaskhArabic "
        f"/Encoding /Identity-H /DescendantFonts [{descendant_id} 0 R] "
        f"/ToUnicode {tounicode_id} 0 R >>".encode()
    )
    objects.append(
        f"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /NotoNaskhArabic "
        f"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> "
        f"/FontDescriptor {descriptor_id} 0 R /DW 500 /W [{widths}] >>".encode()
    )
    objects.append(
        f"<< /Type /FontDescriptor /FontName /NotoNaskhArabic /Flags 4 "
        f"/FontBBox [-100 -400 1200 1200] /Ascent 900 /Descent -400 "
        f"/CapHeight 700 /StemV 80 /FontFile2 {fontfile_id} 0 R >>".encode()
    )
    objects.append(
        b"<< /Length " + str(len(font_stream)).encode()
        + b" /Length1 " + str(len(font_data)).encode()
        + b" /Filter /FlateDecode >>\nstream\n" + font_stream + b"\nendstream"
    )
    cmap_compressed = zlib.compress(cmap_text, 9)
    objects.append(
        b"<< /Length " + str(len(cmap_compressed)).encode()
        + b" /Filter /FlateDecode >>\nstream\n" + cmap_compressed + b"\nendstream"
    )
    objects.append(
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
        b"/Encoding /WinAnsiEncoding >>"
    )

    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for index, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output += f"{index} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(output)
    output += f"xref\n0 {len(objects) + 1}\n".encode()
    output += b"0000000000 65535 f \n"
    for offset in offsets:
        output += f"{offset:010d} 00000 n \n".encode()
    output += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(output)
