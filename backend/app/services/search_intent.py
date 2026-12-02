"""Deterministic multilingual parsing for hard job-search constraints."""
import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import urlencode


def fold(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.casefold())
    return "".join(char for char in value if not unicodedata.combining(char))


CITY_ALIASES = {
    "casablanca": ("casablanca", "casa", "الدار البيضاء", "كازا"),
    "rabat": ("rabat", "الرباط"),
    "tangier": ("tangier", "tanger", "طنجة"),
    "marrakech": ("marrakech", "marrakesh", "مراكش"),
    "fes": ("fes", "fez", "fès", "فاس"),
    "meknes": ("meknes", "meknès", "مكناس"),
    "agadir": ("agadir", "أكادير", "اكادير"),
    "oujda": ("oujda", "وجدة"),
    "al hoceima": ("al hoceima", "alhoceima", "الحسيمة"),
    "tetouan": ("tetouan", "tétouan", "تطوان"),
    "kenitra": ("kenitra", "kénitra", "القنيطرة"),
    "mohammedia": ("mohammedia", "المحمدية"),
    "sale": ("salé", "sale", "سلا"),
    "temara": ("temara", "témara", "تمارة"),
    "nador": ("nador", "الناظور"),
    "el jadida": ("el jadida", "الجديدة"),
    "safi": ("safi", "آسفي", "اسفي"),
    "essaouira": ("essaouira", "الصويرة"),
    "settat": ("settat", "سطات"),
    "beni mellal": ("beni mellal", "béni mellal", "بني ملال"),
    "khouribga": ("khouribga", "خريبكة"),
    "laayoune": ("laayoune", "العيون"),
    "dakhla": ("dakhla", "الداخلة"),
    "paris": ("paris",), "lyon": ("lyon",), "london": ("london",),
    "berlin": ("berlin",),
}
MOROCCAN_CITIES = frozenset(CITY_ALIASES) - {"paris", "lyon", "london", "berlin"}
ROLE_PHRASES = (
    ("data engineer", "data engineer"), ("data engineering", "data engineer"),
    ("ingenieur data", "data engineer"), ("ingenierie des donnees", "data engineer"),
    ("هندسة البيانات", "data engineer"),
    ("data scientist", "data scientist"), ("data science", "data scientist"),
    ("science des donnees", "data scientist"), ("علم البيانات", "data scientist"),
    ("data analyst", "data analyst"), ("data analysis", "data analyst"),
    ("analyste de donnees", "data analyst"), ("تحليل البيانات", "data analyst"),
    ("machine learning", "machine learning engineer"), ("ml engineer", "machine learning engineer"),
    ("ai", "machine learning engineer"),
    ("intelligence artificielle", "machine learning engineer"), ("ذكاء اصطناعي", "machine learning engineer"),
    ("frontend", "frontend developer"), ("front end", "frontend developer"),
    ("backend", "backend developer"), ("back end", "backend developer"),
    ("software engineer", "software engineer"), ("developpeur logiciel", "software engineer"),
    ("full stack", "full stack developer"), ("devops", "devops engineer"),
    ("business intelligence", "business intelligence analyst"),
)
REQUEST_CUES = re.compile(r"looking for|seeking|searching for|\bfind(?: me)?\b|\bshow me\b|interested in|\bwant\b|\bcherche\b|\brecherche\b|\bveux\b|\bbghit\b|\b3tini\b|\bkanqelleb\b|ابحث|أبحث|بغيت|اريد|أريد", re.I)
INTERNSHIP = re.compile(r"\b(intern(ship)?s?|trainee|praktik\w*|stage|stagiaire|pfe|pfa|werkstudent)\b|تدريب|ستاج", re.I)


def _contains(text: str, phrase: str) -> bool:
    return bool(re.search(r"(?<!\w)" + re.escape(fold(phrase)) + r"(?!\w)", text))


@dataclass(frozen=True)
class SearchIntent:
    query: str
    cities: tuple[str, ...]
    opportunity_type: str
    remote_only: bool
    pfe_only: bool = False
    exclude_senior: bool = False
    paid_only: bool = False
    exclude_unpaid: bool = False
    morocco_only: bool = False

    def linkedin_url(self) -> str:
        keywords = self.query + (" internship" if self.opportunity_type == "internship" else "")
        params = {"keywords": keywords, "location": ", ".join(self.cities) if self.cities else ("Morocco" if self.morocco_only else "Worldwide")}
        return "https://www.linkedin.com/jobs/search/?" + urlencode(params)

    def indeed_url(self) -> str:
        terms = self.query + (" stage" if self.opportunity_type == "internship" else "")
        return "https://ma.indeed.com/jobs?" + urlencode({"q": terms, "l": ", ".join(self.cities) or ("Morocco" if self.morocco_only else "")})


def parse_search_intent(text: str, preferred_city: str = "", opportunity_type: str = "auto", fallback_role: str = "") -> SearchIntent:
    normalized = fold(text)
    cues = list(REQUEST_CUES.finditer(normalized))
    target = normalized[cues[0].end():][:180] if cues else normalized
    city_text = target if any(_contains(target, alias) for aliases in CITY_ALIASES.values() for alias in aliases) else normalized
    if preferred_city.strip():
        cities = (preferred_city.strip(),)
    else:
        cities = tuple(city for city, aliases in CITY_ALIASES.items() if any(_contains(city_text, alias) for alias in aliases))
    pfe_only = bool(re.search(r"\bpfe\b|projet de fin d.etudes|مشروع نهاية الدراسة", target))
    if opportunity_type == "auto":
        opportunity_type = "internship" if INTERNSHIP.search(target) else "any"
        if re.search(r"\b(full[- ]time|permanent|cdi)\b", target) and not INTERNSHIP.search(target):
            opportunity_type = "job"
    explicit_role = next((role for phrase, role in ROLE_PHRASES if _contains(target, phrase)), "")
    if not explicit_role and not cues:
        explicit_role = next((role for phrase, role in ROLE_PHRASES if _contains(normalized, phrase)), "")
    generic_role = ""
    if cues and not explicit_role:
        candidate = re.split(r"\b(?:internships?|interns?|stages?|jobs?|roles?|positions?|offres?|in|at|for|en|f|fi)\b", target, maxsplit=1)[0]
        candidate = re.sub(r"\b(?:a|an|the|to|work|as|un|une|des|les|du|de|le|la|chi|full[- ]time|part[- ]time)\b", " ", candidate)
        generic_role = " ".join(re.findall(r"[\w+#.]+", candidate)[:3])
        if generic_role.split(" ", 1)[0] in {"only", "any", "all", "some", "similar", "more", "new", "paid", "unpaid", "remote"}:
            generic_role = ""
    if pfe_only and generic_role.startswith(("les offres", "offres", "opportunities", "jobs", "les stages")):
        generic_role = ""
    query = "" if pfe_only and not explicit_role and not generic_role else (explicit_role or generic_role or fallback_role)
    paid_only = bool(re.search(r"\bpaid\b|\bremunere\b|\bmokhallas\b|مؤدى عنه|مدفوع", target)) and not bool(re.search(r"\bunpaid\b|\bnon remunere\b", target))
    exclude_unpaid = bool(re.search(r"exclud(?:e|ing) unpaid|not unpaid|pas de stage non remunere|ma ykounch.*(?:bla khlass|non remunere)", target))
    return SearchIntent(
        query=query, cities=cities, opportunity_type=opportunity_type,
        remote_only=bool(re.search(r"\bremote(?:ly)?\b|\bteletravail\b|عن بعد", target)),
        pfe_only=pfe_only,
        exclude_senior=bool(re.search(r"\b(?:exclude|no|not|sans|pas de)\s+senior\b|\bjunior\b|\bdebutant\b|ma ykounch.*experience|ما.*خبرة", target)),
        paid_only=paid_only, exclude_unpaid=exclude_unpaid,
        morocco_only=bool(re.search(r"\b(?:morocco|maroc|maghrib)\b|المغرب", target)),
    )


def matches_constraints(job: dict, intent: SearchIntent) -> bool:
    title = fold(job.get("title") or "")
    description = fold((job.get("description") or "")[:1500])
    location = fold(job.get("location") or "")
    is_intern = job.get("opportunity_type") == "internship" or bool(INTERNSHIP.search(title))
    if intent.opportunity_type == "internship" and not is_intern:
        return False
    if intent.opportunity_type == "job" and is_intern:
        return False
    if intent.pfe_only and not (_contains(title, "pfe") or _contains(description, "pfe")):
        return False
    if intent.exclude_senior and _contains(title, "senior"):
        return False
    if intent.remote_only and not ("remote" in location or "teletravail" in location or "remote" in title or "teletravail" in description):
        return False
    if intent.cities and not any(any(_contains(location, alias) for alias in CITY_ALIASES.get(fold(city), (city,))) for city in intent.cities):
        return False
    if intent.morocco_only and not intent.cities and not (
        any(_contains(location, alias) for city in MOROCCAN_CITIES for alias in CITY_ALIASES[city])
        or any(name in location for name in ("morocco", "maroc", "المغرب"))
    ):
        return False
    unpaid = bool(re.search(r"\bunpaid\b|\bnon remunere\b|غير مدفوع", f"{title} {description}"))
    if intent.exclude_unpaid and unpaid:
        return False
    if intent.paid_only and (unpaid or not (job.get("salary_min") is not None or job.get("salary_max") is not None or re.search(r"\bpaid\b|\bremunere\b|مدفوع", f"{title} {description}"))):
        return False
    return True
