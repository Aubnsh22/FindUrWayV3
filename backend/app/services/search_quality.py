"""Conservative role checks, result deduplication and labeled nearby results."""
import re
from difflib import SequenceMatcher
from urllib.parse import urlsplit

from app.services.search_intent import CITY_ALIASES, MOROCCAN_CITIES, SearchIntent, fold, matches_constraints


ROLE_TERMS = {
    "data engineer": ("data engineer", "data engineering", "ingenieur data", "ingenierie des donnees"),
    "data scientist": ("data scientist", "data science", "science des donnees"),
    "data analyst": ("data analyst", "data analysis", "analyste de donnees"),
    "machine learning engineer": (
        "machine learning", "ml engineer", "ai engineer", "ai research", "artificial intelligence",
        "intelligence artificielle", "apprentissage automatique", "nlp", "llm", "generative ai", "genai",
        "ai", "ia",
    ),
    "devops engineer": ("devops", "site reliability", "sre"),
    "backend developer": ("backend", "back-end", "developpeur back"),
    "frontend developer": ("frontend", "front-end", "developpeur front"),
}
RELATED_ROLE_TERMS = {
    "machine learning engineer": ("data", "analytics", "python", "automation", "software"),
    "data engineer": ("data", "analytics", "cloud", "python", "sql"),
    "data scientist": ("data", "analytics", "statistics", "python"),
}


def _contains(text: str, term: str) -> bool:
    return bool(re.search(r"(?<!\w)" + re.escape(fold(term)) + r"(?!\w)", text))


def role_matches(job: dict, role: str) -> bool:
    if not role:
        return True
    title = fold(job.get("title") or "")
    if role == "machine learning engineer":
        unrelated_title = ("recrutement", "talent acquisition", "comptable", "sales", "commercial", "crm", "sap")
        if any(_contains(title, term) for term in unrelated_title) and not any(
            _contains(title, term) for term in ROLE_TERMS[role]
        ):
            return False
    text = fold(f"{job.get('title') or ''} {(job.get('description') or '')[:2000]}")
    return any(_contains(text, term) for term in ROLE_TERMS.get(role, (role,)))


def is_moroccan(job: dict) -> bool:
    location = fold(job.get("location") or "")
    return ("morocco" in location or "maroc" in location or
            any(_contains(location, alias) for city in MOROCCAN_CITIES for alias in CITY_ALIASES[city]))


def city_priority(job: dict, intent: SearchIntent) -> int:
    location = fold(job.get("location") or "")
    if intent.cities:
        for index, city in enumerate(intent.cities):
            if any(_contains(location, alias) for alias in CITY_ALIASES.get(fold(city), (city,))):
                return index
        return len(intent.cities) if is_moroccan(job) else len(intent.cities) + 1
    return 0 if is_moroccan(job) else 1


def query_relevance_score(job: dict, intent: SearchIntent) -> float:
    """Transparent heuristic for query-only requests; never a hiring probability."""
    score = 20.0
    if intent.query and role_matches(job, intent.query):
        score += 25
    if intent.pfe_only:
        score += 20
    if intent.opportunity_type != "any":
        score += 10
    if intent.cities and city_priority(job, intent) < len(intent.cities):
        score += 15
    elif not intent.cities and is_moroccan(job):
        score += 5
    if job.get("listing_status") == "active":
        score += 5
    return min(score, 95.0)


def _canonical_url(url: str) -> tuple[str, str] | None:
    parsed = urlsplit(url or "")
    if parsed.scheme != "https" or not parsed.hostname:
        return None
    return parsed.hostname.casefold(), parsed.path.rstrip("/").casefold()


def _key(value: str) -> str:
    return " ".join(re.findall(r"\w+", fold(value or "")))


def deduplicate_jobs(rows: list[dict]) -> list[dict]:
    """Collapse same URL or almost identical postings; keep every source link."""
    output: list[dict] = []
    by_url: dict[tuple[str, str], dict] = {}
    by_content: dict[tuple[str, str, str], list[dict]] = {}
    ids: set[str] = set()
    for original in rows:
        job = dict(original)
        source = str(job.get("source") or "")
        identifier = str(job.get("job_id") or "")
        if not identifier:
            continue
        if source and not identifier.startswith(f"{source}:"):
            identifier = f"{source}:{identifier}"
        if identifier in ids:
            continue
        ids.add(identifier)
        job["job_id"] = identifier
        url = str(job.get("url") or "")
        reference = {"source": source, "url": url}
        canonical = _canonical_url(url)
        block = (_key(job.get("title") or ""), _key(job.get("company") or ""), _key(job.get("location") or ""))
        description = _key((job.get("description") or "")[:2500])
        match = by_url.get(canonical) if canonical else None
        if match is None and all(block) and len(description) >= 120:
            for candidate in by_content.get(block, []):
                other_description = _key((candidate.get("description") or "")[:2500])
                if len(other_description) >= 120 and SequenceMatcher(None, description, other_description).ratio() >= 0.985:
                    match = candidate
                    break
        if match is not None:
            if url and reference not in match["source_references"]:
                match["source_references"].append(reference)
            continue
        job["source_references"] = [reference] if url else []
        output.append(job)
        if canonical:
            by_url[canonical] = job
        if all(block):
            by_content.setdefault(block, []).append(job)
    return output


def broader_suggestions(rows: list[dict], intent: SearchIntent, exact_ids: set[str], limit: int = 8) -> list[dict]:
    """Return nearby real listings, explicitly identifying each relaxed criterion."""
    base = SearchIntent(
        query="", cities=(), opportunity_type=intent.opportunity_type,
        remote_only=intent.remote_only, exclude_senior=intent.exclude_senior,
        paid_only=intent.paid_only, exclude_unpaid=intent.exclude_unpaid,
    )
    choices: list[tuple[int, int, int, dict]] = []
    for job in deduplicate_jobs(rows):
        if job["job_id"] in exact_ids or job.get("is_demo") or job.get("listing_status") == "expired":
            continue
        if not matches_constraints(job, base):
            continue
        if intent.morocco_only and not is_moroccan(job):
            continue
        location_rank = city_priority(job, intent)
        if intent.cities and location_rank > len(intent.cities):
            continue
        role_ok = role_matches(job, intent.query)
        pfe_ok = not intent.pfe_only or _contains(fold(f"{job.get('title') or ''} {job.get('description') or ''}"), "pfe")
        missing = []
        if intent.cities and location_rank >= len(intent.cities):
            missing.append("outside the requested city")
        if not role_ok:
            missing.append("the requested profession is not confirmed")
        if not pfe_ok:
            missing.append("PFE is not confirmed")
        if not missing:
            continue
        suggestion = {
            "job_id": job["job_id"], "title": job.get("title") or "Untitled",
            "company": job.get("company") or "Unknown", "location": job.get("location") or "Unknown",
            "source": job.get("source") or "", "url": job.get("url") or "",
            "listing_status": job.get("listing_status") or "unknown",
            "reason": "Broader suggestion: " + "; ".join(missing) + ".",
        }
        title = fold(job.get("title") or "")
        related = sum(_contains(title, term) for term in RELATED_ROLE_TERMS.get(intent.query, ()))
        choices.append((location_rank, len(missing), -related, suggestion))
    if intent.query and any(item[2] < 0 or "profession is not confirmed" not in item[3]["reason"] for item in choices):
        choices = [item for item in choices
                   if item[2] < 0 or "profession is not confirmed" not in item[3]["reason"]]
    choices.sort(key=lambda item: (item[0], item[1], item[2], item[3]["title"].casefold()))
    return [item[3] for item in choices[:limit]]
