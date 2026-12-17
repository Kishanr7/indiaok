"""Only the posting's location or an explicit hiring sentence can grant access."""

import re

from .models import Eligibility, Job

INDIA = re.compile(
    r"\b(India|Bengaluru|Bangalore|Hyderabad|Pune|Chennai|Mumbai|Delhi|Gurugram|Gurgaon|Noida|"
    r"Kolkata|Kochi|Ahmedabad|Coimbatore|Indore|Jaipur|Chandigarh|Thiruvananthapuram)\b",
    re.I,
)
REGION = re.compile(
    r"\b(world[ -]?wide|global(?:ly)?|APAC|Asia[- /–]?Pacific|anywhere|any time\s?zone|all time\s?zones)\b",
    re.I,
)
REMOTE = re.compile(
    r"\b(remote(?:ly)?|work from home|home[- ]based|WFH|work from anywhere|fully distributed)\b",
    re.I,
)
OFFICE = re.compile(
    r"\b(hybrid|on[- ]?site|in[- ]office|office[- ]based|non[- ]remote|not (?:a )?remote)\b", re.I
)
FOREIGN = (
    r"(?:U\.?S\.?(?:A\.?)?|United States(?: of America)?|Canada|Canadian|U\.?K\.?|"
    r"United Kingdom|Britain|Australia|New Zealand|Singapore|Japan|Philippines|Pakistan|"
    r"Indonesia|Malaysia|Thailand|China|Korea|Vietnam|Bangladesh|Taiwan|Hong Kong|"
    r"Europe(?:an)?|EU|EMEA|LATAM|South America|North America|Latin America|Americas?|AMER|"
    r"Germany|France|Ireland|Spain|Portugal|Poland|Netherlands|Italy|Sweden|Switzerland|"
    r"Romania|Ukraine|Brazil|Mexico|Argentina|Colombia|Chile|Africa|Nigeria|Kenya|"
    r"South Africa|Israel|UAE|Dubai|London|New York|California|Texas|San Francisco|"
    r"Toronto|Berlin|England|Great Britain|Russia|Turkey|PHL|ANZ|DACH|EEA|"
    r"Prague|Casablanca|SF Bay Area|San Francisco Bay Area|Lehi, UT|"
    r"Finland|Norway|Denmark|Belgium|Austria|Estonia|Latvia|Lithuania|Hungary|"
    r"Czechia|Czech Republic|Bulgaria|Greece|Croatia|Serbia|Cyprus|Malta|Iceland|"
    r"Peru|Uruguay|Costa Rica|Egypt|Morocco|Ghana|Saudi Arabia|Qatar|Sri Lanka|Nepal)"
)
OTHER = re.compile(rf"\b{FOREIGN}\b", re.I)
FOREIGN_LOCATION = re.compile(
    r"\blocations?\s*[:\-–—]\s*(?:remote[\s(,/\-–—]*)?"
    # A location label can include a city and state before the country.
    rf"(?:[\w'’.-]+(?: [\w'’.-]+){{0,3}},\s*){{0,2}}(?:the )?{FOREIGN}\b",
    re.I,
)
BLOCK = re.compile(
    r"\b(?:except|exclud(?:es?|ing)|outside)\b.{0,55}?\b(?:India|APAC)\b|"
    r"\b(?:cannot|can['’]t|not|unable to|don['’]t|won['’]t|no longer)\s+"
    r"(?:(?:currently |presently )?(?:hir|work|accept|open|employ|recruit|consider|"
    r"available|support|eligible|based|located|reside).{0,65}?|(?:in |from |to )?)"
    r"\b(?:India|APAC)\b|\bno Indian? (?:residents?|applicants?|candidates?)\b|"
    r"\bIndia(?:[- ]based candidates|n residents)? (?:is |are )?(?:excluded|not (?:eligible|supported|allowed))\b|"
    rf"\b{FOREIGN}[- ](?:only|based only|residents? only|citizens? only|work authori[sz]ation|citizenship)|"
    rf"\b(?:authori[sz]ed|eligible|authori[sz]ation|right|permission) to work in (?:the )?{FOREIGN}\b|"
    rf"\b(?:only|must|need to|required to|have to|should)\b.{{0,45}}"
    rf"\b(?:in|within|from|of|across) (?:the )?{FOREIGN}\b|"
    rf"\b(?:hiring|open to|restricted to|limited to|reside in|role is based in|can be filled in|"
    rf"remote (?:in|from|within))\s+(?:(?:candidates?|applicants?|residents?) (?:in|from|of) )?(?:the )?{FOREIGN}\b|"
    rf"\bremote\s*[-,:–—(]\s*{FOREIGN}\b|"
    r"\b(?:not (?:a |fully )?remote(?![- ]only)|no remote (?:option|work)|"
    r"(?:this )?(?:position|role|job) is (?:a )?(?:hybrid|on[- ]?site)|"
    r"this is (?:a|an) (?:hybrid|on[- ]?site|office[- ]based) (?:role|position|job)\b"
    r"(?!(?:\s+|,\s*)(?:combining|that combines|covering|between)\b)|"
    r"hybrid work(?:ing)? (?:model|schedule|arrangement)|LI[- ](?:HYBRID|ONSITE)|"
    r"(?:work (?:mode|model|location)|location|workplace|work arrangement)\s*[:\-–—]\s*"
    r"(?:hybrid|on[- ]?site|work from (?:the )?office|WFO)|"
    r"locations?\s*[:\-–—]\s*[^|:;.!?]{1,70}[,\-–—]\s*(?:hybrid|on[- ]?site))\b|"
    r"\(\s*(?:work from office|WFO|hybrid|on[- ]?site)\s*\)|"
    r"[|•]\s*[^\w\s|]{0,3}\s*(?:hybrid|on[- ]?site)\s*(?:[|•]|$)",
    re.I,
)
# Check both "2 days/week in the office" and "working in office 2 days a week".
_DURATION = (
    r"(?:[1-7]|one|two|three|four|five|six|seven)\s+(?:days?|months?|weeks?)"
    r"(?:(?:\s+(?:a|per)\s+|\s*/\s*)(?:week|month))?"
)
_ATTEND = (
    r"(?:(?:(?:be|work|working) )?in[- ](?:(?:the|our) )?office|"
    r"work(?:ing)? from (?:(?:the|our) )?office|(?:(?:be|work) )?on[- ]?site)"
)
ATTENDANCE = re.compile(
    rf"\b(?:{_DURATION}\s+{_ATTEND}|{_ATTEND}\s+(?:for )?{_DURATION}|"
    rf"(?:{_ATTEND}(?: (?:work|attendance|presence))?|office (?:attendance|presence)) "
    rf"is (?:required|mandatory)|"
    rf"hybrid (?:role|position|job)\b[^;.!?]{{0,65}}(?<!optional )\b{_ATTEND}|"
    rf"(?:mandatory|requires?|required(?: to)?|must|expected to)\s+"
    rf"(?:(?:daily|regular|days?)\s+)?{_ATTEND})\b",
    re.I,
)
UNSPECIFIED = re.compile(
    r"\b(?:(?:select(?:ed)?|certain|approved|supported|specific) (?:locations|countries|regions)|"
    r"must (?:currently )?(?:reside|live|be (?:based|located)) (?:in|within)|"
    r"restricted to residents of)\b",
    re.I,
)
HIRING = re.compile(
    r"\b(?:candidate[s]?|applicants?|applications?|hiring|we hire|can (?:live|work)|"
    r"must (?:live|reside|be based)|based (?:in|anywhere)|open to|work from|"
    r"locations?(?=\s*(?:[:\-–—]|is\b|are\b))|"
    r"remote (?:from|in|within|across|worldwide|anywhere)|fully remote|this (?:role|position|job))\b",
    re.I,
)
GENERIC = re.compile(
    r"\b(?:customers?|clients?|offices?|users?|serving|headquartered|team members?|colleagues|"
    r"global (?:team|business|company|leader|scale)|teams? (?:based )?in|market(?:s)?|"
    r"geographic(?:al)? location|(?:pay|salary|salaries|compensation|benefits?) "
    r"(?:varies|vary|depends?|based on|determined by))\b",
    re.I,
)
NEUTRAL = re.compile(
    r"[\s,|()/:\-–—]*(?:fully |100% )?(?:remote|work from home|home[- ]based|WFH)?[\s,|()/:\-–—]*",
    re.I,
)
REMOTE_TERMS = re.compile(
    r"^(?:(?:job |employment |work )?(?:type|arrangement|model|location)\s*:\s*|"
    r"this is a )?(?:(?:full[- ]time|part[- ]time|contract)[, ]+\s*)?"
    r"(?:fully |100% )?remote(?: (?:position|job|role))?[.!]?$|^#LI-Remote$",
    re.I,
)
SENTENCES = re.compile(r"\n+|(?<!\b[A-Z]\.)(?<=[.!?])\s+")

BOILERPLATE = re.compile(
    r"\b(?:equal (?:employment )?opportunity|eeo|non-discrimination|"
    r"(?:benefits|policies) (?:for|applicable to) (?:our )?(?:U\.?S\.?|United States) (?:employees|entity|hires)|"
    r"for (?:our )?(?:U\.?S\.?|United States)[ -](?:based )?(?:employees|applicants|hires) only)\b",
    re.I,
)
HARD_LIMIT = re.compile(
    r"\b(?:must (?:currently )?(?:live|reside|be (?:located|based))|"
    r"(?:candidates?|applicants?) (?:must|need to|are required to)|"
    r"(?:only (?:hiring|open|available)|except India|excluding India|cannot hire|not eligible))\b",
    re.I,
)
HOURS = re.compile(r"\b(?:hours?|overlap|business hours|time zones?)\b", re.I)
MIXED_LIST = re.compile(
    rf"\b(?:(?:work in|based in|reside in|hiring in|remote in|remote from) |"
    rf"remote\s*[-,:–—(]\s*)(?:the )?{FOREIGN}"
    rf"(?:\s*(?:,|or|and|/)\s*(?:the )?{FOREIGN})*\s*,?\s*(?:or|and|/|,)\s*India\b",
    re.I,
)


def incidental(line: str, match: re.Match[str]) -> bool:
    """Ignore only the incidental clause. A separate veto still wins."""
    text = match.group()
    if re.fullmatch(
        r"(?:U\.?S\.?|United States) (?:citizenship|work authori[sz]ation) "
        r"may be required for (?:some|certain) (?:positions|roles)\.?",
        line,
        re.I,
    ):
        return True
    if not OTHER.search(text) or re.search(
        r"\b(?:except|excluding|outside)\b.*\bIndia\b", text, re.I
    ):
        return False
    if (listed := MIXED_LIST.search(line)) and listed.start() < match.end() <= listed.end():
        return True
    if re.search(
        r"\b(?:clients?|customers?|teams?|colleagues|offices?) (?:based )?in\b", text, re.I
    ):
        return not HARD_LIMIT.search(text)
    if HOURS.search(line) and (
        re.search(r"overlap|work with", text, re.I)
        or re.match(r"remote\b", text, re.I)
        and HOURS.match(line[match.end() :].strip(". "))
    ):
        return True
    return bool(
        BOILERPLATE.search(line)
        and not HARD_LIMIT.search(line)
        and not re.search(r"\b(?:must|required|mandatory)\b", line, re.I)
        and not re.search(r"only|reside|must|require[sd]|restricted|limited to", text, re.I)
    )


def _quote(line: str, match: re.Match[str] | None = None) -> str:
    # Keep an exact substring even when a long sentence places evidence near the end.
    start = max(0, match.end() - 180) if match and len(line) > 200 else 0
    return line[start : start + 200].strip()


def _office_requirement(line: str) -> re.Match[str] | None:
    lower = line.lower()
    if "office" not in lower and "site" not in lower:
        return None
    for match in ATTENDANCE.finditer(line):
        if re.search(
            r"\b(?:no|not|never|optional|don['’]t|doesn['’]t)\s+(?:(?:require|mandatory)\s+)?$",
            line[: match.start()],
            re.I,
        ):
            continue
        if re.match(
            r"\s+(?:(?:is|are) )?(?:optional|not (?:required|mandatory))\b",
            line[match.end() :],
            re.I,
        ):
            continue
        return match
    return None


def classify(job: Job) -> tuple[Eligibility, str]:
    if job.workplace == "timezone restricted":
        return "excluded", "timezone restricted"
    locations = [text.strip() for text in (job.location, *job.other_locations) if text.strip()]
    if job.workplace in {"hybrid", "onsite", "on-site", "on_site"}:
        return "excluded", _quote(job.workplace)
    for line in [*locations, job.title]:
        if match := OFFICE.search(line) or _office_requirement(line):
            return "excluded", _quote(line, match)
        for match in BLOCK.finditer(line):
            if not (INDIA.search(line) and incidental(line, match)):
                return "excluded", _quote(line, match)
        if UNSPECIFIED.search(line) and not INDIA.search(line):
            return "unclear", _quote(line)

    direct = next((s for s in locations if INDIA.search(s)), None)
    broad = next((s for s in locations if REGION.search(s)), None)
    if not direct:
        for line in locations:
            if match := OTHER.search(line):
                return "excluded", _quote(line, match)
        if not locations and (match := OTHER.search(job.title)) and match.end() == len(job.title):
            return "excluded", _quote(job.title, match)
        # A specific location such as "Remote - Helsinki" cannot be overridden by boilerplate.
        if not broad and any(not NEUTRAL.fullmatch(s) for s in locations):
            return "unclear", _quote(locations[0])

    city = direct and direct.strip().lower() != "india" and not REMOTE.search(direct)
    # Lever can mark an entire requisition remote even when the Indian office is city-only.
    remote = bool(
        (job.workplace == "remote" and not (city and job.source in {"lever", "lever_eu"}))
        or REMOTE.search(job.title)
        or (direct and REMOTE.search(direct))
        or (not direct and any(REMOTE.search(s) for s in locations))
    )
    explicit = direct or broad
    if not explicit and (INDIA.search(job.description) or REGION.search(job.description)):
        explicit = next(
            (
                s
                for s in SENTENCES.split(job.description)
                if HIRING.search(s)
                and (INDIA.search(s) or REGION.search(s))
                and not GENERIC.search(s)
            ),
            None,
        )
    for raw in SENTENCES.split(job.description):
        line = raw.strip()
        if not line:
            continue
        if match := _office_requirement(line):
            return "excluded", _quote(line, match)
        for match in BLOCK.finditer(line):
            if (explicit or INDIA.search(line)) and incidental(line, match):
                continue
            return "excluded", _quote(line, match)
        if REMOTE_TERMS.fullmatch(line) and not city:
            remote = True
        if UNSPECIFIED.search(line) and not (INDIA.search(line) or REGION.search(line)):
            return "unclear", _quote(line)
        # Prefer a direct sentence tying remote work to India over a bare country field.
        if (
            INDIA.search(line)
            and re.search(
                r"\b(?:remote(?:ly| work)?|work from home)\s*(?:[-–—,:(]|\b(?:from|in|within|across)\b)\s*India\b"
                r"|\bIndia\s*(?:[-–—,:(]|\bis\b)\s*(?:fully )?remote\b",
                line,
                re.I,
            )
            and not GENERIC.search(line)
            and not OTHER.search(line)
        ):
            direct = _quote(line, INDIA.search(line))
            remote = True
        if not HIRING.search(line) or GENERIC.search(line):
            continue
        if OTHER.search(line) and not INDIA.search(line):
            if FOREIGN_LOCATION.search(line) or re.search(
                r"\b(?:located in|based in|residents of|reside in)\b", line, re.I
            ):
                return "excluded", _quote(line)
            continue
        if (
            REMOTE.search(line)
            and (
                not city
                or INDIA.search(line)
                or re.search(
                    r"\b(?:this (?:role|position|job) is (?:a )?(?:fully |100% )?remote|work (?:mode|location): remote)\b",
                    line,
                    re.I,
                )
            )
            and not re.search(r"\bremote[- ]first (?:company|culture|team)\b", line, re.I)
        ):
            remote = True
        if not direct and (match := INDIA.search(line)):
            direct = _quote(line, match)
        if not broad and (match := REGION.search(line)) and match.group().lower() != "global":
            broad = _quote(line, match)
    if remote and direct:
        return "india_ok", _quote(direct, INDIA.search(direct))
    if remote and broad:
        return "region_ok", _quote(broad, REGION.search(broad))
    return "unclear", ""
