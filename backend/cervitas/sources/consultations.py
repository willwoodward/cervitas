"""Consultations: the 9 NI Executive departments, NI Direct Citizen Space (two instances,
covering departments, HSC trusts, NIHE, Utility Regulator, ...), the NI Assembly's
Citizen Space, and UK-wide consultations from GOV.UK."""

from __future__ import annotations

import re
from collections.abc import Iterable

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from .. import db, http
from ..items import Item, clean_text, to_iso
from .base import Source, log, register

DEPARTMENTS = [
    ("daera", "Department of Agriculture, Environment and Rural Affairs", "https://www.daera-ni.gov.uk"),
    ("dfc", "Department for Communities", "https://www.communities-ni.gov.uk"),
    ("dfe", "Department for the Economy", "https://www.economy-ni.gov.uk"),
    ("de", "Department of Education", "https://www.education-ni.gov.uk"),
    ("dof", "Department of Finance", "https://www.finance-ni.gov.uk"),
    ("doh", "Department of Health", "https://www.health-ni.gov.uk"),
    ("dfi", "Department for Infrastructure", "https://www.infrastructure-ni.gov.uk"),
    ("doj", "Department of Justice", "https://www.justice-ni.gov.uk"),
    ("teo", "The Executive Office", "https://www.executiveoffice-ni.gov.uk"),
]

LISTING_PAGES = 4  # 20 per page, newest first


def _department_fetcher(code: str, name: str, base: str):
    def fetch() -> Iterable[Item]:
        seen = set()
        for page in range(LISTING_PAGES):
            doc = HTMLParser(http.get(f"{base}/consultations", params={"page": page}).text)
            cards = doc.css("a.card")
            if not cards:
                break
            for a in cards:
                href = a.attributes.get("href") or ""
                if "/consultations/" not in href or href in seen:
                    continue
                seen.add(href)
                url = href if href.startswith("http") else base + href
                title = a.css_first(".card__title")
                summary = a.css_first(".card__summary")
                tnode = a.css_first("time")
                status = a.css_first(".consultation-status")
                status_txt = status.text(strip=True) if status else ""
                it = Item(
                    source_id=f"dept-{code}",
                    external_id=url,
                    type="consultation",
                    title=title.text(strip=True) if title else url,
                    url=url,
                    summary=summary.text(strip=True) if summary else "",
                    published_at=to_iso(tnode.attributes.get("datetime")) if tnode else None,
                    status_raw=status_txt,
                    extra={"scope": "ni", "body_name": name},
                )
                if (
                    "open" in status_txt.lower()
                    or "upcoming" in status_txt.lower()
                    or "forthcoming" in status_txt.lower()
                ):
                    _enrich_detail(it)
                else:
                    _reuse_known(it)
                yield it

    return fetch


def _reuse_known(it: Item) -> None:
    """Closed consultations: keep previously scraped dates/body rather than re-fetching."""
    row = db.one(
        "SELECT closes_at, body, extra FROM items WHERE source_id=? AND external_id=?", (it.source_id, it.external_id)
    )
    if row:
        it.closes_at = row["closes_at"]
        it.body = row["body"] or ""


def _enrich_detail(it: Item) -> None:
    try:
        doc = HTMLParser(http.get(it.url).text)
    except Exception as e:
        log.info("detail fetch failed %s: %s", it.url, e)
        return
    dates = doc.css_first(".consultation-dates")
    if dates:
        txt = dates.text(separator=" ", strip=True)
        m = re.search(r"closes\s+(.+?)(?:$|Consultation opens)", txt, re.I)
        if m:
            it.closes_at = to_iso(m.group(1).replace(".", ":"))
        m = re.search(r"opens\s+(.+?)(?:$|Consultation closes)", txt, re.I)
        if m:
            it.starts_at = to_iso(m.group(1).replace(".", ":"))
    body = doc.css_first(".article-content")
    if body:
        it.body = body.html or ""
        for a in body.css("a"):
            href = a.attributes.get("href") or ""
            if "consultations" in href and "nidirect.gov.uk" in href:
                it.extra["respond_url"] = href
                break
        docs = [{"title": a.text(strip=True), "url": (a.attributes.get("href") or "")} for a in body.css("a.file-link")]
        if docs:
            it.extra["documents"] = [
                {**d, "url": d["url"] if d["url"].startswith("http") else it.url.split("/consultations")[0] + d["url"]}
                for d in docs[:10]
            ]
    topics = [a.text(strip=True) for a in doc.css(".site-topics--list a")]
    if topics:
        it.extra["source_topics"] = topics


for code, name, base in DEPARTMENTS:
    register(
        Source(
            id=f"dept-{code}",
            name=name,
            url=f"{base}/consultations",
            kind="consultation",
            fetch=_department_fetcher(code, name, base),
            every_hours=6,
            group="consultations",
        )
    )


# --------------------------------------------------------------------------- Citizen Space

CITIZEN_SPACE_BODIES = {
    "hsc": "Health and Social Care NI",
    "dfc": "Department for Communities",
    "doj": "Department of Justice",
    "dof": "Department of Finance",
    "teo": "The Executive Office",
    "daera": "Department of Agriculture, Environment and Rural Affairs",
    "dfe": "Department for the Economy",
    "dfi-1": "Department for Infrastructure",
    "dfi": "Department for Infrastructure",
    "doh-1": "Department of Health",
    "doh": "Department of Health",
    "de": "Department of Education",
    "uregni": "Utility Regulator",
    "nihe": "Northern Ireland Housing Executive",
    "hseni": "Health and Safety Executive NI",
    "engagement": "Northern Ireland Assembly",
}


def _citizen_space_fetcher(source_id: str, base: str):
    def fetch() -> Iterable[Item]:
        for st in ("open", "forthcoming"):
            try:
                rows = http.get_json(f"{base}/api/2.4/json_search_results", params={"st": st})
            except Exception as e:
                log.info("citizen space %s %s failed: %s", base, st, e)
                continue
            for r in rows:
                start, end = to_iso(r.get("startdate"), dayfirst=False), to_iso(r.get("enddate"), dayfirst=False)
                # Evergreen feedback surveys (open for years) are not consultations
                if start and end and (int(end[:4]) - int(start[:4])) >= 2:
                    continue
                seg = r["url"].split("/")[3] if r["url"].count("/") > 3 else ""
                body_name = CITIZEN_SPACE_BODIES.get(seg, "NI Direct consultations")
                yield Item(
                    source_id=source_id,
                    external_id=r["url"],
                    type="consultation",
                    title=r["title"],
                    url=r["url"],
                    body=r.get("overview") or "",
                    starts_at=start,
                    closes_at=end,
                    published_at=start,
                    status_raw=r.get("status") or st,
                    extra={
                        "scope": "ni",
                        "body_name": body_name,
                        "respond_url": r["url"],
                        "activity_type": r.get("activity_type"),
                    },
                )

    return fetch


register(
    Source(
        "citizenspace-nidirect",
        "NI Direct consultations",
        "https://consultations.nidirect.gov.uk/",
        "consultation",
        _citizen_space_fetcher("citizenspace-nidirect", "https://consultations.nidirect.gov.uk"),
        group="consultations",
    )
)
register(
    Source(
        "citizenspace-nidirect2",
        "NI Direct consultations",
        "https://consultations2.nidirect.gov.uk/",
        "consultation",
        _citizen_space_fetcher("citizenspace-nidirect2", "https://consultations2.nidirect.gov.uk"),
        group="consultations",
    )
)
register(
    Source(
        "niassembly-consult",
        "Northern Ireland Assembly",
        "https://consult.nia-yourassembly.org.uk/",
        "consultation",
        _citizen_space_fetcher("niassembly-consult", "https://consult.nia-yourassembly.org.uk"),
        group="consultations",
    )
)


# --------------------------------------------------------------------------- GOV.UK (UK-wide)

NI_RELEVANT_ORGS = {"Northern Ireland Office"}


def _govuk() -> Iterable[Item]:
    data = http.get_json(
        "https://www.gov.uk/api/search.json",
        params={
            "filter_content_store_document_type": "open_consultation",
            "count": 500,
            "fields": "title,link,description,public_timestamp,end_date,start_date,organisations",
        },
    )
    for r in data["results"]:
        orgs = [o.get("title") for o in r.get("organisations", []) if o.get("title")]
        url = "https://www.gov.uk" + r["link"]
        yield Item(
            source_id="govuk",
            external_id=url,
            type="consultation",
            title=r["title"],
            url=url,
            summary=r.get("description") or "",
            published_at=to_iso(r.get("public_timestamp")),
            starts_at=to_iso(r.get("start_date")),
            closes_at=to_iso(r.get("end_date")),
            status_raw="open",
            no_geocode=True,
            extra={
                "scope": "ni" if NI_RELEVANT_ORGS & set(orgs) else "uk",
                "body_name": ", ".join(orgs[:2]) or "UK Government",
            },
        )


register(
    Source(
        "govuk",
        "UK Government (GOV.UK)",
        "https://www.gov.uk/search/policy-papers-and-consultations",
        "consultation",
        _govuk,
        group="consultations",
    )
)


def clean_title(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", clean_text(s).lower()).strip()
