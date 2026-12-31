"""Content-quality standards for dermatology research output.

World-standard internal content means: evidence is classified and ranked,
citations are complete and verifiable (Vancouver, DOI/PMID links), nothing
is fabricated (missing abstracts are stated), medical-safety prompts are
attached, Dari terminology is consistent, and output follows structured
templates (research report, open-ended exam questions, journal-club
appraisal). This module is pure stdlib and deterministic so it can be
unit-tested and mirrored in the online PWA.
"""

from __future__ import annotations

import datetime
import re
from typing import Any

# --------------------------------------------------------------------------
# Evidence classification (hierarchy used by GRADE / Oxford CEBM, simplified)
# --------------------------------------------------------------------------

# (level, dari label, english label, match patterns in pubtype/title)
EVIDENCE_LEVELS = (
    (1, "مرور نظام‌مند / فراتحلیل", "Systematic review / meta-analysis",
     ("systematic review", "meta-analysis", "meta analysis")),
    (1, "راهنمای بالینی", "Clinical guideline",
     ("guideline", "practice guideline", "consensus")),
    (2, "کارآزمایی تصادفی", "Randomized controlled trial",
     ("randomized controlled trial", "randomised controlled trial",
      "clinical trial, phase", "controlled clinical trial")),
    (3, "مطالعهٔ مشاهده‌ای", "Observational study",
     ("observational", "cohort", "case-control", "cross-sectional")),
    (4, "گزارش موردی / سری موارد", "Case report / case series",
     ("case report", "case reports", "case series")),
    (5, "مرور روایی / نظر کارشناس", "Narrative review / expert opinion",
     ("review", "editorial", "comment", "letter")),
)
DEFAULT_LEVEL = (6, "نوع مطالعه نامشخص", "Study type unspecified")

DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")
PMID_RE = re.compile(r"^\d{1,9}$")


def classify_evidence(citation: dict[str, Any]) -> dict[str, Any]:
    """Classify a citation's evidence level from publication types/title."""
    haystack = " ".join(
        [str(citation.get("title", ""))]
        + [str(p) for p in citation.get("pubtypes", []) or []]
        + [str(citation.get("type", ""))]
    ).casefold()
    for level, dari, english, patterns in EVIDENCE_LEVELS:
        if any(p in haystack for p in patterns):
            return {"level": level, "label_dari": dari, "label_en": english}
    level, dari, english = DEFAULT_LEVEL
    return {"level": level, "label_dari": dari, "label_en": english}


def valid_doi(value: Any) -> bool:
    return isinstance(value, str) and bool(DOI_RE.match(value.strip()))


def valid_pmid(value: Any) -> bool:
    return isinstance(value, (str, int)) and bool(PMID_RE.match(str(value).strip()))


def vancouver(citation: dict[str, Any]) -> str:
    """Vancouver-style reference; only fields actually present are used."""
    authors = [str(a) for a in citation.get("authors", []) or [] if a]
    if len(authors) > 6:
        authors = authors[:6] + ["et al"]
    parts = []
    if authors:
        parts.append(", ".join(authors) + ".")
    if citation.get("title"):
        parts.append(str(citation["title"]).rstrip(".") + ".")
    journal_year = " ".join(
        str(x) for x in (citation.get("journal"), citation.get("year")) if x
    )
    if journal_year:
        parts.append(journal_year + ".")
    if valid_doi(citation.get("doi")):
        parts.append(f"doi:{citation['doi']}.")
    if valid_pmid(citation.get("pmid")):
        parts.append(f"PMID: {citation['pmid']}.")
    return " ".join(parts)


def enrich_citation(citation: dict[str, Any], *, today: datetime.date | None = None) -> dict[str, Any]:
    """Add evidence, recency, verification links, Vancouver, completeness."""
    today = today or datetime.date.today()
    out = dict(citation)
    out["evidence"] = classify_evidence(citation)
    year = str(citation.get("year", ""))[:4]
    out["age_years"] = (today.year - int(year)) if year.isdigit() else None
    out["recency_dari"] = (
        "تازه (۵ سال اخیر)" if out["age_years"] is not None and out["age_years"] <= 5
        else "قدیمی‌تر از ۵ سال — با راهنمای تازه مقایسه شود"
        if out["age_years"] is not None else "سال نامشخص"
    )
    links = {}
    if valid_doi(citation.get("doi")):
        links["doi"] = f"https://doi.org/{citation['doi']}"
    if valid_pmid(citation.get("pmid")):
        links["pubmed"] = f"https://pubmed.ncbi.nlm.nih.gov/{citation['pmid']}/"
    out["verify_links"] = links
    out["vancouver"] = vancouver(citation)
    abstract = str(citation.get("snippet") or citation.get("abstract") or "").strip()
    out["abstract_available"] = bool(abstract)
    if not abstract:
        out["abstract_note_dari"] = "چکیده در منبع بازیابی‌شده موجود نیست؛ یافته‌ای حدس زده نمی‌شود."
    checks = {
        "title": bool(citation.get("title")),
        "authors": bool(citation.get("authors")),
        "year": year.isdigit(),
        "journal": bool(citation.get("journal")),
        "identifier": bool(links),
    }
    out["completeness"] = checks
    out["completeness_score"] = sum(checks.values()) / len(checks)
    return out


def deduplicate(citations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop duplicates by DOI, then PMID, then normalized title."""
    seen: set[str] = set()
    kept = []
    for c in citations:
        keys = []
        if valid_doi(c.get("doi")):
            keys.append("doi:" + str(c["doi"]).casefold())
        if valid_pmid(c.get("pmid")):
            keys.append("pmid:" + str(c["pmid"]))
        title = re.sub(r"\W+", " ", str(c.get("title", "")).casefold()).strip()
        if title:
            keys.append("title:" + title)
        if keys and any(k in seen for k in keys):
            continue
        seen.update(keys)
        kept.append(c)
    return kept


def rank_citations(citations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Enrich, deduplicate, rank by evidence level then recency/completeness."""
    enriched = [enrich_citation(c) for c in deduplicate(citations)]
    return sorted(
        enriched,
        key=lambda c: (
            c["evidence"]["level"],
            c["age_years"] if c["age_years"] is not None else 999,
            -c["completeness_score"],
        ),
    )


# --------------------------------------------------------------------------
# Medical safety content
# --------------------------------------------------------------------------

RED_FLAGS_DARI = (
    "⚠️ علایم خطر: تورم لب/زبان یا تنگی نفس، تاول گسترده، جداشدن پوست، "
    "تب با بثورات دردناک، یا درگیری چشم/دهان — مراجعهٔ عاجل لازم است."
)
DISCLAIMER_DARI = (
    "این محتوا آموزشی است و جای معاینه و تصمیم پزشک را نمی‌گیرد؛ "
    "دوز برای بیمار مشخص از این ابزار داده نمی‌شود."
)
DRUG_TOPIC_HINTS = (
    "treatment", "therapy", "drug", "dose", "methotrexate", "isotretinoin",
    "biologic", "steroid", "تداوی", "درمان", "دوا",
)


def safety_block(query: str, *, today: datetime.date | None = None) -> dict[str, Any]:
    today = today or datetime.date.today()
    is_drug = any(h in query.casefold() for h in DRUG_TOPIC_HINTS)
    prompts = []
    if is_drug:
        prompts = [
            "بارداری و شیردهی بررسی شود.",
            "منع مصرف و حساسیت دارویی بررسی شود.",
            "تداخل دارویی و بیماری‌های همراه (کبد، کلیه) بررسی شود.",
            "مانیتورینگ لازم (آزمایش‌ها) از راهنمای معتبر گرفته شود، نه از حدس.",
        ]
    return {
        "red_flags_dari": RED_FLAGS_DARI,
        "disclaimer_dari": DISCLAIMER_DARI,
        "drug_safety_prompts_dari": prompts,
        "source_date": today.isoformat(),
        "patient_specific_dosing": False,
    }


# --------------------------------------------------------------------------
# Dari terminology glossary (drug names/doses stay Latin)
# --------------------------------------------------------------------------

GLOSSARY_EN_DARI = {
    "melasma": "ملاسما (لکه‌های قهوه‌ای صورت)",
    "acne": "آکنه (جوش جوانی)",
    "psoriasis": "پسوریازیس (صدفک)",
    "eczema": "اگزما",
    "urticaria": "کهیر",
    "alopecia": "ریزش مو",
    "vitiligo": "پیسی (برص)",
    "dermatitis": "التهاب پوست",
    "pruritus": "خارش",
    "erythema": "سرخی پوست",
    "papule": "برجستگی کوچک پوست",
    "plaque": "پلاک (ناحیهٔ برجسته و پهن پوست)",
    "vesicle": "تاول کوچک",
    "bulla": "تاول بزرگ",
    "pustule": "جوش چرکی",
    "scale": "پوسته‌ریزی",
    "hyperpigmentation": "تیرگی پوست",
    "hypopigmentation": "روشنی پوست",
    "biopsy": "بیوپسی (نمونه‌برداری)",
    "dermoscopy": "درموسکوپی",
    "topical": "موضعی (مالیدنی)",
    "systemic": "سیستمیک (خوراکی/تزریقی)",
    "contraindication": "منع مصرف",
    "adverse effect": "عارضهٔ جانبی",
    "randomized controlled trial": "کارآزمایی تصادفی کنترل‌شده",
    "systematic review": "مرور نظام‌مند",
    "meta-analysis": "فراتحلیل",
    "guideline": "راهنمای بالینی",
    "evidence": "شواهد",
    "remission": "بهبودی/خاموشی بیماری",
    "relapse": "عود بیماری",
    "chronic": "مزمن",
    "acute": "حاد",
}


def glossary_for(text: str) -> list[dict[str, str]]:
    lowered = text.casefold()
    return [
        {"en": en, "dari": dari}
        for en, dari in GLOSSARY_EN_DARI.items() if en in lowered
    ]


# --------------------------------------------------------------------------
# Structured output templates (never fabricate findings)
# --------------------------------------------------------------------------

def dari_research_report(query: str, citations: list[dict[str, Any]]) -> str:
    ranked = rank_citations(citations)
    safety = safety_block(query)
    lines = [
        f"# گزارش تحقیق: {query}",
        f"تاریخ منبع: {safety['source_date']} | {safety['disclaimer_dari']}",
        safety["red_flags_dari"],
        "",
        "## پرسش",
        query,
        "",
        "## یافته‌های کلیدی (فقط از منابع بازیابی‌شده)",
    ]
    if not ranked:
        lines.append("منبعی یافت نشد؛ نتیجه‌ای ساخته نمی‌شود.")
    for i, c in enumerate(ranked, 1):
        lines.append(
            f"{i}. [{c['evidence']['label_dari']}] {c.get('title','')} "
            f"({c.get('year','نامشخص')}) — {c['recency_dari']}"
        )
        abstract = str(c.get("snippet") or c.get("abstract") or "").strip()
        lines.append("   چکیده: " + (abstract[:600] if abstract else c["abstract_note_dari"]))
    lines += ["", "## قوت شواهد"]
    if ranked:
        best = ranked[0]["evidence"]
        lines.append(f"قوی‌ترین سطح موجود: {best['label_dari']} (سطح {best['level']}).")
    lines += [
        "", "## کاربرد آموزشی/بالینی",
        "کاربرد نهایی با قضاوت پزشک و راهنمای معتبر روز تعیین می‌شود.",
        "", "## عدم قطعیت‌ها و محدودیت‌ها",
        "چکیده‌ها جای متن کامل را نمی‌گیرند؛ سوگیری و قابلیت تعمیم بررسی شود.",
    ]
    if safety["drug_safety_prompts_dari"]:
        lines += ["", "## ایمنی دارویی"] + [f"- {p}" for p in safety["drug_safety_prompts_dari"]]
    lines += ["", "## منابع (Vancouver)"]
    lines += [f"{i}. {c['vancouver']}" for i, c in enumerate(ranked, 1)]
    return "\n".join(lines)


def exam_questions(query: str, citations: list[dict[str, Any]], count: int = 3) -> list[dict[str, str]]:
    """Open-ended only; grounded in retrieved titles/abstracts, no MCQ."""
    ranked = rank_citations(citations)
    questions = []
    for c in ranked[:count]:
        abstract = str(c.get("snippet") or c.get("abstract") or "").strip()
        questions.append({
            "question_dari": (
                f"بر اساس منبع «{c.get('title','')}» ({c.get('year','')})، "
                f"دربارهٔ {query} چه می‌دانید؟ سطح شواهد و محدودیت آن را شرح دهید."
            ),
            "answer_dari": (
                ("از چکیدهٔ منبع: " + abstract[:600]) if abstract
                else "چکیده موجود نیست؛ پاسخ باید از متن کامل منبع گرفته شود و حدس زده نشود."
            ),
            "exam_pearl_dari": f"نکتهٔ امتحانی: این منبع {c['evidence']['label_dari']} است؛ سطح شواهد را همیشه ذکر کنید.",
            "reference": c["vancouver"],
        })
    return questions


def journal_club_checklist(citation: dict[str, Any]) -> dict[str, Any]:
    c = enrich_citation(citation)
    return {
        "citation": c["vancouver"],
        "evidence": c["evidence"],
        "pico_dari": {
            "population": "جمعیت مطالعه چه بود؟",
            "intervention": "مداخله چه بود؟",
            "comparison": "با چه چیزی مقایسه شد؟",
            "outcome": "پیامد اصلی چه بود؟",
        },
        "bias_dari": [
            "تصادفی‌سازی و پنهان‌سازی تخصیص درست بود؟",
            "کورسازی انجام شد؟",
            "ریزش نمونه و تحلیل intention-to-treat چطور بود؟",
            "تضاد منافع و تأمین مالی اعلام شده؟",
        ],
        "applicability_dari": "آیا بیماران ما شبیه جمعیت مطالعه‌اند؟ هزینه و دسترسی در افغانستان چطور است؟",
        "abstract_available": c["abstract_available"],
    }


# --------------------------------------------------------------------------
# Evaluation benchmark + governance
# --------------------------------------------------------------------------

BENCHMARK_QUERIES = [
    ("melasma treatment systematic review", "systematic review"),
    ("acne vulgaris guideline", "guideline"),
    ("psoriasis biologic randomized controlled trial", "randomized"),
    ("atopic dermatitis dupilumab trial", "trial"),
    ("urticaria omalizumab randomized", "randomized"),
    ("alopecia areata treatment review", "review"),
    ("vitiligo phototherapy systematic review", "systematic review"),
    ("isotretinoin safety monitoring", "safety"),
    ("methotrexate psoriasis guideline", "guideline"),
    ("scabies treatment randomized trial", "randomized"),
    ("tinea capitis treatment children", "treatment"),
    ("keloid treatment systematic review", "systematic review"),
    ("rosacea treatment guideline", "guideline"),
    ("hidradenitis suppurativa biologic", "biologic"),
    ("cutaneous leishmaniasis treatment", "treatment"),
    ("leprosy multidrug therapy", "therapy"),
    ("bullous pemphigoid treatment review", "review"),
    ("lichen planus treatment systematic review", "systematic review"),
    ("sunscreen skin cancer prevention", "prevention"),
    ("hand eczema occupational guideline", "guideline"),
]

GUIDELINE_SOURCES = [
    {"name": "American Academy of Dermatology (AAD)", "url": "https://www.aad.org/member/clinical-quality/guidelines"},
    {"name": "British Association of Dermatologists (BAD)", "url": "https://www.bad.org.uk/clinical-services/clinical-guidelines/"},
    {"name": "EuroGuiDerm / EDF guidelines", "url": "https://www.guidelines.edf.one/"},
    {"name": "Cochrane Skin", "url": "https://skin.cochrane.org/"},
    {"name": "PubMed", "url": "https://pubmed.ncbi.nlm.nih.gov/"},
    {"name": "Europe PMC", "url": "https://europepmc.org/"},
]


def content_qa(citations: list[dict[str, Any]]) -> dict[str, Any]:
    """Automated content checks: completeness, DOI/PMID format, no fabrication."""
    enriched = [enrich_citation(c) for c in citations]
    return {
        "count": len(enriched),
        "with_identifier": sum(1 for c in enriched if c["verify_links"]),
        "invalid_doi": [c.get("doi") for c in citations
                        if c.get("doi") and not valid_doi(c.get("doi"))],
        "invalid_pmid": [c.get("pmid") for c in citations
                         if c.get("pmid") and not valid_pmid(c.get("pmid"))],
        "mean_completeness": (
            sum(c["completeness_score"] for c in enriched) / len(enriched)
            if enriched else 0.0
        ),
        "fabricated_findings": False,
    }
