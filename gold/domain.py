"""Pure money and date calculations. Never accept a binary float."""
import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

MIN_PAISE, MAX_PAISE = 1_000, 10_000_000  # ₹10 to ₹1,00,000 per simulated order
LIMITS = "Choose ₹10.00 to ₹1,00,000.00, with at most two decimal places."
INR = re.compile(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,2}(?:,[0-9]{2})+,[0-9]{3})(?:\.[0-9]{1,2})?")


def paise(raw: str) -> int:
    if not isinstance(raw, str) or len(raw) > 24 or not INR.fullmatch(raw):
        raise ValueError(LIMITS)
    n = int(Decimal(raw.replace(",", "")) * 100)
    if not MIN_PAISE <= n <= MAX_PAISE:
        raise ValueError(LIMITS)
    return n


def money(n: int) -> str:
    return f"{Decimal(n) / 100:.2f}"


def grams(units: int) -> str:
    return f"{Decimal(units) / 10000:.4f}"


def nearest(n: Decimal) -> int:
    return int(n.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def breakdown(total: int, price: int) -> dict:
    """Tax inclusive. price is paise per gram. Preserve paid = net + GST."""
    if type(total) is not int or not MIN_PAISE <= total <= MAX_PAISE:
        raise ValueError(LIMITS)
    if type(price) is not int or not 1 <= price <= 10_000_000:
        raise ValueError("Invalid price")
    net = nearest(Decimal(total) * 100 / 103)
    units = nearest(Decimal(net) * 10000 / price)
    return dict(total=money(total), gold_value=money(net), gst=money(total - net),
                rate=money(price), grams=grams(units))


def in_month(year: int, month: int, anchor: int) -> date:
    return date(year, month, min(anchor, calendar.monthrange(year, month)[1]))


def following(due: date, frequency: str, anchor: int) -> date:
    if frequency == "monthly":
        return in_month(due.year + (due.month == 12), due.month % 12 + 1, anchor)
    return due + timedelta(days={"daily": 1, "weekly": 7}[frequency])


@dataclass(frozen=True)
class Schedule:
    every: str
    first: date
    anchor: int


def schedule(today: date, frequency: str, start: str = "") -> Schedule:
    if frequency not in ("daily", "weekly", "monthly"):
        raise ValueError("How often should the SIP run — daily, weekly or monthly?")
    if start.isdigit() and len(start) <= 2:
        day = int(start)
        if not 1 <= day <= 31 or frequency != "monthly":
            raise ValueError("Use a monthly day from 1 to 31, or a date like 2027-03-15.")
        first = in_month(today.year, today.month, day)
        if first < today:
            first = following(first, frequency, day)
        return Schedule(frequency, first, day)
    relative = {"today": 0, "tomorrow": 1, "yesterday": -1, "": 1}
    try:
        first = (today + timedelta(days=relative[start]) if start in relative
                 else date.fromisoformat(start))
    except ValueError as e:
        raise ValueError("Use a valid start date in YYYY-MM-DD format.") from e
    if first < today or (first - today).days > 3660:
        raise ValueError("Start today or within the next ten years. Past dates cannot be debited.")
    return Schedule(frequency, first, first.day)
