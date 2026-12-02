"""Small, deterministic intent parser for constraints in a user's job prompt."""
import re
from dataclasses import dataclass
from urllib.parse import urlencode
from app.services.arbeitnow_source import INTERNSHIP_TERMS

CITY_ALIASES = {
    "casablanca": ("casablanca", "casa"), "rabat": ("rabat",),
    "marrakech": ("marrakech", "marrakesh"), "tangier": ("tangier", "tanger"),
    "fes": ("fes", "fez", "fès"), "agadir": ("agadir",),
    "meknes": ("meknes", "meknès"), "oujda": ("oujda",),
    "kenitra": ("kenitra", "kénitra"), "tetouan": ("tetouan", "tétouan"),
    "temara": ("temara", "témara"), "sale": ("salé", "sale"),
    "nador": ("nador",), "el jadida": ("el jadida",),
    "safi": ("safi",), "essaouira": ("essaouira",),
    "mohammedia": ("mohammedia",), "settat": ("settat",),
    "beni mellal": ("beni mellal", "béni mellal"), "khouribga": ("khouribga",),
    "laayoune": ("laayoune", "laâyoune"), "dakhla": ("dakhla",),
    "paris": ("paris",), "lyon": ("lyon",), "london": ("london",),
    "berlin": ("berlin",),
}
ROLE_PHRASES = (
    ("data engineer", "data engineer"), ("data engineering", "data engineer"),
    ("data scientist", "data scientist"), ("data science", "data scientist"),
    ("data analyst", "data analyst"), ("data analysis", "data analyst"),
    ("machine learning", "machine learning engineer"), ("ml engineer", "machine learning engineer"),
    ("frontend", "frontend developer"), ("front end", "frontend developer"),
    ("backend", "backend developer"), ("back end", "backend developer"),
    ("software engineer", "software engineer"), ("full stack", "full stack developer"),
    ("devops", "devops engineer"), ("business intelligence", "business intelligence analyst"),
)


@dataclass(frozen=True)
class SearchIntent:
    query: str
    cities: tuple[str, ...]
    opportunity_type: str
    remote_only: bool

    def linkedin_url(self) -> str:
        keywords = self.query + (" internship" if self.opportunity_type == "internship" else "")
        params = {"keywords": keywords, "location": ", ".join(self.cities) if self.cities else "Worldwide"}
        return "https://www.linkedin.com/jobs/search/?" + urlencode(params)


def parse_search_intent(text: str, preferred_city: str = "", opportunity_type: str = "auto", fallback_role: str = "") -> SearchIntent:
    lower = text.lower()
    request_segment = re.search(r"\b(?:looking for|seeking|searching for|interested in|want)\b(.{0,120})", lower)
    city_text = request_segment.group(1) if request_segment and any(
        re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", request_segment.group(1))
        for aliases in CITY_ALIASES.values() for alias in aliases) else lower
    if preferred_city.strip():
        cities = (preferred_city.strip(),)
    else:
        cities = tuple(city for city, aliases in CITY_ALIASES.items()
                       if any(re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", city_text) for alias in aliases))
    if opportunity_type == "auto":
        opportunity_type = "internship" if INTERNSHIP_TERMS.search(lower) else "any"
        if re.search(r"\b(full[- ]time|permanent|cdi)\b", lower) and not re.search(r"looking for .{0,30}intern", lower):
            opportunity_type = "job"
    target = request_segment.group(1) if request_segment else lower
    explicit_role = next((role for phrase, role in ROLE_PHRASES if phrase in target), "")
    if not explicit_role:
        explicit_role = next((role for phrase, role in ROLE_PHRASES if phrase in lower), "")
    generic_role = ""
    if request_segment and not explicit_role:
        candidate = re.split(r"\b(?:internship|intern|stage|job|role|position|in|at|for)\b", target, maxsplit=1)[0]
        candidate = re.sub(r"\b(?:a|an|the|to|work|as|full[- ]time|part[- ]time)\b", " ", candidate)
        generic_role = " ".join(re.findall(r"[\w+#.]+", candidate)[:3])
    query = explicit_role or generic_role or fallback_role or "software engineer"
    return SearchIntent(query=query, cities=cities, opportunity_type=opportunity_type,
                        remote_only=bool(re.search(r"\bremote(?:ly)?\b|\bteletravail\b|\btélétravail\b", target)))


def matches_constraints(job: dict, intent: SearchIntent) -> bool:
    text = f"{job.get('title', '')} {job.get('description', '')[:300]}"
    is_intern = job.get("opportunity_type") == "internship" or bool(INTERNSHIP_TERMS.search(job.get("title", "")))
    if intent.opportunity_type == "internship" and not is_intern:
        return False
    if intent.opportunity_type == "job" and is_intern:
        return False
    location = job.get("location", "").lower()
    if intent.remote_only and not ("remote" in location or "teletravail" in location or "télétravail" in text.lower()):
        return False
    if intent.cities and not (intent.remote_only and "remote" in location) and not any(city.lower() in location or any(alias in location for alias in CITY_ALIASES.get(city, ())) for city in intent.cities):
        return False
    return True
