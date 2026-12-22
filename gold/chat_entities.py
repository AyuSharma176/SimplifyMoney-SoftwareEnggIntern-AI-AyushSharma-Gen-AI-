"""Find verifiable rupee amounts and schedule terms in the latest message."""
import calendar
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from .domain import INR, LIMITS, in_month, paise

FREQUENCIES = {
    "daily": r"\b(?:daily|every day|each day|roz|har din)\b|रोज़?|हर दिन|दैनिक",
    "weekly": r"\b(?:weekly|every week|each week|har hafte|har hafta)\b|हर हफ़्ते|हर हफ्ते|साप्ताहिक",
    "monthly": r"\b(?:monthly|every month|each month|har mahine|mahine)\b|हर महीने|मासिक",
}
MONTHS = {name.lower(): idx for idx, name in enumerate(calendar.month_name) if name}
MONTHS.update({name.lower(): idx for idx, name in enumerate(calendar.month_abbr) if name})
MONTHS["sept"] = 9
MONTH = "(?:" + "|".join(sorted(MONTHS, key=len, reverse=True)) + ")"
RELATIVE = {
    "today": 0, "aaj": 0, "आज": 0, "tomorrow": 1, "yesterday": -1,
    "कल से": 1, "kal se": 1, "next month": None, "agle mahine se": None, "अगले महीने से": None,
}
RELATIVE_PATTERN = "|".join(RELATIVE)
NAMED_DATE = rf"(?:{MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?|\d{{1,2}}(?:st|nd|rd|th)?\s+{MONTH})"
START = re.compile(rf"(?<!\w)({RELATIVE_PATTERN}|\d{{4}}-\d{{2}}-\d{{2}}|"
                   rf"{NAMED_DATE}(?:,? \d{{4}})?|\d{{1,2}}(?:st|nd|rd|th))(?!\w)")
MULTIPLIERS = {"hundred": 100, "thousand": 1000, "lakh": 100_000, "lac": 100_000,
               "crore": 10_000_000, "hazaar": 1000, "hazar": 1000, "हजार": 1000, "हज़ार": 1000,
               "लाख": 100_000}
SCALE = "|".join(MULTIPLIERS)
WORDS = {name: idx for idx, name in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen twenty".split())}
CARDINALS = "|".join(WORDS)
NUMBER = re.compile(rf"(?<!\w)(?P<sign>[+-]?) *(?:₹|rs\.? *(?![a-z])|inr\b)? *"
                    rf"(?P<sign2>[+-]?) *(?P<number>[0-9][0-9,]*(?:\.[0-9]+)?|\.[0-9]+|"
                    rf"(?:{CARDINALS})(?= +(?:{SCALE})\b)|zero|शून्य)"
                    rf"(?: +(?P<scale>{SCALE})(?!\w))?(?!\w)")
UNSUPPORTED_AMOUNT = re.compile(
    r"\d\s*(?:g|gm|gms|grams?|kg|tola|k|usd|dollars?|euros?|pounds?|e[+-]?\d+)\b|[$€£%]|"
    r"\b(?:usd|eur|gbp|nan|infinity|inf)\b|\d\s*[+*/]\s*\d|\d-\d|\d\.[0-9]+\.[0-9]+|"
    r"[+-]\s*(?:(?:₹|rs\.?|inr)\s*)?\d|"
    r"\d\s*(?:hundreds|thousands|lacs|lakhs|crores|million|billion)\b|"
    r"\b(?:hundred|thousand|lakh|lac|crore)\s+(?:and |point )?(?:\d|one\b|two\b|three\b|four\b|five\b|six\b|seven\b|eight\b|nine\b|ten\b)|"
    r"\b(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)[ -](?:one|two|three|four|five|six|seven|eight|nine)\b"
)


def normalize(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower().translate(str.maketrans("−–—’", "---'"))
    return " ".join("".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in s).split()).rstrip("!.?")


def start_date(token: str, today: date) -> str:
    if token in RELATIVE:
        delta = RELATIVE[token]
        if delta is None:
            return in_month(today.year + (today.month == 12), today.month % 12 + 1, 1).isoformat()
        return (today + timedelta(days=delta)).isoformat()
    if re.fullmatch(r"\d{1,2}(?:st|nd|rd|th)", token):
        day = int(token[:-2])
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th") if not 11 <= day <= 13 else "th"
        if not 1 <= day <= 31 or token[-2:] != suffix:
            raise ValueError("Use a valid monthly day from 1 to 31.")
        return str(day)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", token):
        return date.fromisoformat(token).isoformat()
    words = token.replace(",", "").split()
    month, = (MONTHS[word] for word in words[:2] if word in MONTHS)
    day, = (int(re.sub(r"(?:st|nd|rd|th)$", "", word)) for word in words[:2] if word not in MONTHS)
    if len(words) == 3:
        return date(int(words[2]), month, day).isoformat()
    # Resolve the next occurrence in the current or next year. Ask for an explicit year
    # when a leap day has no occurrence in that range.
    for year in (today.year, today.year + 1):
        try:
            first = date(year, month, day)
        except ValueError:
            continue
        if first >= today:
            return first.isoformat()
    raise ValueError("Use a valid start date in YYYY-MM-DD format.")


@dataclass(frozen=True)
class Entities:
    amount: int = 0
    frequency: str = ""
    start: str = ""


def extract(s: str, today: date) -> Entities:
    starts = START.findall(s)
    # A date qualifier is distinct from the frequency itself.
    work = START.sub(" ", s)
    frequencies = [name for name, pattern in FREQUENCIES.items() if re.search(pattern, work)]
    if len(starts) > 1 or len(frequencies) > 1:
        raise ValueError("Please give one frequency and one start date.")
    try:
        start = start_date(starts[0], today) if starts else ""
    except (ValueError, OverflowError):
        raise ValueError("Use a valid start date in YYYY-MM-DD format.") from None
    if UNSUPPORTED_AMOUNT.search(work):
        raise ValueError("Use one exact rupee amount with supported rupee units.")
    amounts = list(NUMBER.finditer(work))
    if len(amounts) > 1:
        raise ValueError("Which single rupee amount should I use?")
    amount = 0
    if amounts:
        match, = amounts
        raw = match["number"].removesuffix(",")
        if match["sign"] or match["sign2"]:
            raise ValueError(LIMITS)
        if raw in WORDS or raw == "शून्य":
            raw = str(WORDS.get(raw, 0))
        if not INR.fullmatch(raw) or len(raw) > 24:
            raise ValueError(LIMITS)
        if scale := match["scale"]:
            value = Decimal(raw.replace(",", "")) * MULTIPLIERS[scale]
            raw = f"{value:.2f}"
        amount = paise(raw)
    elif re.search(r"\d", work):
        # A digit survived date removal but wasn't a valid standalone number.
        raise ValueError(LIMITS)
    return Entities(amount, frequencies[0] if frequencies else "", start)
