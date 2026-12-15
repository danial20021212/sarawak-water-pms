"""Number guardrail: every number, date, time and activity ID in a statement must come from the data.

A statement is checked against
- the data for the activities it cites (the activity's record in the cited version, and every check
  item about that activity), plus
- the project-level summary (project facts, and every check's count and sub-counts),
never against the whole dataset: a right number on the wrong activity fails.

Recognised in the text:
- dates: ISO (2011-04-05, 2011-04-05T16:00), "5 April 2011", "5th Apr 2011", "April 5, 2011",
  month-year "April 2011", and d/m/yyyy;
- times (16:00); years on their own (2011) must be the year of an allowed date;
- activity IDs shaped like the file's own (e.g. A1050). A known ID must be cited; an ID-shaped
  token that isn't in either version is an unknown ID. MS Project IDs are numbers and are checked
  as numbers (the cited task's Unique ID and its displayed task ID are allowed);
- numbers in digits (1,920 and 47.2 too) and number words from two to twenty;
- changes from wording: "2 days earlier", "16 hours shorter", "reduced by 16" are negative;
  "14 days later", "increased by 8" are positive. Such a change must equal a difference field in the
  data (difference_calendar_days, difference_hours, difference_working_days, lag_difference_hours),
  with its sign: "2 days later" doesn't pass just because some other value is 2.
- "-24" is negative and must match with its sign; an unsigned number may match a value of either sign.
A number written with fewer decimals matches the value rounded half up (47.2 for 47.15).
Units are not checked: a number that equals another value of the same cited activity passes.

Any mismatch blocks the draft. A statement without sources is marked "unverified" (checked against
the project-level summary only); that alone does not block.
"""
import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

MONTHS = {m: i for i, names in enumerate(
    [("january", "jan"), ("february", "feb"), ("march", "mar"), ("april", "apr"), ("may",), ("june", "jun"),
     ("july", "jul"), ("august", "aug"), ("september", "sep", "sept"), ("october", "oct"),
     ("november", "nov"), ("december", "dec")], start=1) for m in names}
MONTHS.update({"januari": 1, "februari": 2, "mac": 3, "mei": 5, "julai": 7, "ogos": 8, "oktober": 10,
               "disember": 12})  # Bahasa Malaysia (april, jun, september, november are already there)
NUMBER_WORDS = {w: i for i, w in enumerate(
    ["two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen",
     "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty"], start=2)}

_MONTH = "|".join(sorted(MONTHS, key=len, reverse=True))
_NUM = r"\d[\d,]*(?:\.\d+)?"
_NUMW = "|".join(sorted(NUMBER_WORDS, key=len, reverse=True))
_ANYNUM = rf"(?:{_NUM}|{_NUMW})"

RE_ISO = re.compile(r"(?<![\d-])(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::\d{2})?)?(?!\d)")
RE_DMY = re.compile(rf"(?<!\w)(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH})\.?,?\s+(\d{{4}})(?!\d)", re.I)
RE_MDY = re.compile(rf"(?<!\w)({_MONTH})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})(?!\d)", re.I)
RE_SLASH = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})/(\d{4})(?![\d/])")
RE_MONTH_YEAR = re.compile(rf"(?<!\w)({_MONTH})\.?,?\s+(\d{{4}})(?!\d)", re.I)
RE_TIME = re.compile(r"(?<![\d:])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])")
RE_DIR_AFTER = re.compile(
    rf"(?<![\w.-])(?P<num>{_ANYNUM})\s+(?:(?:calendar|working)\s+)?(?:days?|hours?|h|weeks?)\s+"
    r"(?P<dir>earlier|later|shorter|longer|ahead|behind)\b", re.I)
RE_DIR_BEFORE = re.compile(
    rf"\b(?P<dir>reduced|shortened|cut|decreased|lowered|brought forward|increased|extended|lengthened|"
    rf"delayed|slipped|pushed back)\s+by\s+(?P<num>{_ANYNUM})(?![\w.])", re.I)
RE_MINUS = re.compile(rf"(?:(?<![\w.])[-−]|\bminus\s+)(?P<num>{_NUM})(?![\w.])", re.I)
RE_NUMBER = re.compile(rf"(?<![\w.]){_NUM}(?![\w])")
RE_NUMBER_WORD = re.compile(rf"\b(?:{_NUMW})\b", re.I)
RE_ID_SHAPE = re.compile(r"^([A-Za-z]+)[-_]?(\d+)$")
RE_ANY_ID = re.compile(r"(?<![\w-])[A-Za-z]{1,6}[-_]?\d{3,}(?![\w-])")  # e.g. A1050, CB-0120
NEGATIVE = {"earlier", "shorter", "ahead", "reduced", "shortened", "cut", "decreased", "lowered", "brought forward"}


# ---------------------------------------------------------------- allowed values

class Allowed:
    def __init__(self):
        self.numbers: set[float] = set()
        self.differences: set[float] = set()  # values of *difference* fields: what "N days later" may match
        self.dates: set[date] = set()
        self.times: set[str] = set()

    def add_typed(self, text: str) -> None:
        """Numbers and dates a person typed (e.g. the officer's own words): allowed as they are, and as
        changes of either sign ("14 days late" may become "14 days later")."""
        for regex, order in ((RE_ISO, "ymd"), (RE_DMY, "dmy"), (RE_MDY, "mdy"), (RE_SLASH, "dmy_num")):
            for m in regex.finditer(text):
                if order == "ymd":
                    d = _date_or_none(int(m[1]), int(m[2]), int(m[3]))
                elif order == "dmy":
                    d = _date_or_none(int(m[3]), MONTHS[m[2].lower()], int(m[1]))
                elif order == "mdy":
                    d = _date_or_none(int(m[3]), MONTHS[m[1].lower()], int(m[2]))
                else:
                    d = _date_or_none(int(m[3]), int(m[2]), int(m[1]))
                if d is not None:
                    self.dates.add(d)
        values = [_to_float(m.group()) for m in RE_NUMBER.finditer(text)]
        values += [float(NUMBER_WORDS[m.group().lower()]) for m in RE_NUMBER_WORD.finditer(text)]
        for v in values:
            self.numbers.update((v, -v))
            self.differences.update((v, -v))

    def copy(self) -> "Allowed":
        a = Allowed()
        a.numbers, a.differences = set(self.numbers), set(self.differences)
        a.dates, a.times = set(self.dates), set(self.times)
        return a

    @property
    def years(self) -> set[int]:
        return {d.year for d in self.dates}

    @property
    def months(self) -> set[tuple[int, int]]:
        return {(d.year, d.month) for d in self.dates}

    def add(self, value, key: str | None = None) -> None:
        """Add every number and date found in value (dicts and lists are walked). Numbers under a
        change key (containing 'difference' or 'slip', or ending in 'change_days') also count as
        differences."""
        if value is None or isinstance(value, bool):
            return
        if isinstance(value, dict):
            for k, v in value.items():
                self.add(v, k)
        elif isinstance(value, (list, tuple, set)):
            for v in value:
                self.add(v, key)
        elif isinstance(value, (int, float)):
            self.numbers.add(float(value))
            if key is not None and _is_change_key(key):
                self.differences.add(float(value))
        elif isinstance(value, datetime):
            self.dates.add(value.date())
            self.times.add(f"{value.hour:02d}:{value.minute:02d}")
        elif isinstance(value, date):
            self.dates.add(value)
        elif isinstance(value, str):
            try:
                dt = datetime.fromisoformat(value)
            except ValueError:
                # Text (names, file names, numeric MS Project IDs): the numbers in it.
                for m in RE_NUMBER.finditer(value):
                    self.numbers.add(_to_float(m.group()))
            else:
                self.add(dt)


def _is_change_key(key: str) -> bool:
    """difference_hours, lag_difference_hours, slip_days, finish_slip_days, finish_change_days, ..."""
    return "difference" in key or "slip" in key or key.endswith("change_days")


def _to_float(text: str) -> float:
    return float(text.replace(",", ""))


def _parse_num(text: str) -> float:
    word = NUMBER_WORDS.get(text.lower())
    return float(word) if word is not None else _to_float(text)


def _decimals(text: str) -> int:
    return len(text.split(".", 1)[1]) if "." in text else 0


def _round_half_up(value: float, decimals: int) -> Decimal:
    return Decimal(str(value)).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)


def _number_ok(value: float, text_decimals: int, signed: bool, allowed: set[float]) -> bool:
    target = Decimal(str(value)).quantize(Decimal(1).scaleb(-text_decimals))
    for a in allowed:
        candidates = (a,) if signed else (a, -a)
        if any(_round_half_up(c, text_decimals) == target for c in candidates):
            return True
    return False


# ---------------------------------------------------------------- scanning one statement

class _Scan:
    def __init__(self, text: str):
        self.text = text
        self.masked = list(text)
        self.values: list[dict] = []

    def take(self, match: re.Match, group: int | str = 0) -> bool:
        """Mask a span so later patterns don't read it again; False if already taken."""
        start, end = match.span(group)
        if any(c == "\0" for c in self.masked[start:end]):
            return False
        self.masked[start:end] = ["\0"] * (end - start)
        return True

    @property
    def rest(self) -> str:
        return "".join(self.masked)

    def record(self, text: str, kind: str, ok: bool, reason: str | None = None, value=None) -> None:
        self.values.append({"text": text, "kind": kind, "value": value, "ok": ok, "reason": reason})


def _date_or_none(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _scan_dates(s: _Scan, allowed: Allowed) -> None:
    def check(match, d: date | None):
        if not s.take(match):
            return
        if d is None:
            s.record(match.group(), "date", False, "not a valid date")
        else:
            ok = d in allowed.dates
            s.record(match.group(), "date", ok, None if ok else "date not in the cited data", d.isoformat())

    for m in RE_ISO.finditer(s.rest):
        check(m, _date_or_none(int(m[1]), int(m[2]), int(m[3])))
    for m in RE_DMY.finditer(s.rest):
        check(m, _date_or_none(int(m[3]), MONTHS[m[2].lower()], int(m[1])))
    for m in RE_MDY.finditer(s.rest):
        check(m, _date_or_none(int(m[3]), MONTHS[m[1].lower()], int(m[2])))
    for m in RE_SLASH.finditer(s.rest):  # day/month/year, as written in Malaysia
        check(m, _date_or_none(int(m[3]), int(m[2]), int(m[1])))
    for m in RE_MONTH_YEAR.finditer(s.rest):
        if s.take(m):
            ym = (int(m[2]), MONTHS[m[1].lower()])
            ok = ym in allowed.months
            s.record(m.group(), "month", ok, None if ok else "month not in the cited data", f"{ym[0]}-{ym[1]:02d}")
    for m in RE_TIME.finditer(s.rest):
        if s.take(m):
            t = f"{int(m[1]):02d}:{m[2]}"
            ok = t in allowed.times
            s.record(m.group(), "time", ok, None if ok else "time not in the cited data", t)


def _scan_ids(s: _Scan, known_ids: set[str], cited_ids: set[str],
              unknown_reason: str = "unknown activity ID (in neither version)") -> None:
    prefixes = {m[1] for i in known_ids if (m := RE_ID_SHAPE.match(i))}
    if known_ids:
        pattern = "|".join(re.escape(i) for i in sorted(known_ids, key=len, reverse=True))
        for m in re.finditer(rf"(?<![\w-])(?:{pattern})(?![\w-])", s.rest):
            if s.take(m):
                ok = m.group() in cited_ids
                s.record(m.group(), "activity_id", ok, None if ok else "activity ID mentioned but not cited")
    if prefixes:
        pattern = "|".join(re.escape(p) for p in sorted(prefixes, key=len, reverse=True))
        for m in re.finditer(rf"(?<![\w-])(?:{pattern})[-_]?\d+(?![\w-])", s.rest):
            if s.take(m):
                s.record(m.group(), "activity_id", False, unknown_reason)


def _scan_numbers(s: _Scan, allowed: Allowed) -> None:
    def check(match, group, value: float, signed: bool, decimals: int, change: bool = False):
        if not s.take(match, group):
            return
        if not signed and decimals == 0 and 1900 <= value <= 2100 and int(value) in allowed.years:
            s.record(match.group(group), "year", True, value=int(value))
            return
        if change:  # "2 days later", "reduced by 16": must be an actual difference in the data, with its sign
            ok = _number_ok(value, decimals, True, allowed.differences)
            s.record(match.group(), "change", ok, None if ok else "change not in the cited data", value)
            return
        ok = _number_ok(value, decimals, signed, allowed.numbers)
        s.record(match.group(), "number", ok, None if ok else "number not in the cited data", value)

    for regex in (RE_DIR_AFTER, RE_DIR_BEFORE):
        for m in regex.finditer(s.rest):
            magnitude = _parse_num(m["num"])
            sign = -1 if m["dir"].lower() in NEGATIVE else 1
            check(m, "num", sign * magnitude, True, _decimals(m["num"]), change=True)
    for m in RE_MINUS.finditer(s.rest):
        check(m, "num", -_to_float(m["num"]), True, _decimals(m["num"]))
    for m in RE_NUMBER.finditer(s.rest):
        check(m, 0, _to_float(m.group()), False, _decimals(m.group()))
    for m in RE_NUMBER_WORD.finditer(s.rest):
        check(m, 0, float(NUMBER_WORDS[m.group().lower()]), False, 0)


# ---------------------------------------------------------------- public

def scan_text(text: str, allowed: Allowed, known_ids: set[str], cited_ids: set[str],
              unknown_id_reason: str = "unknown activity ID (in neither version)",
              any_id_ok: set[str] | None = None) -> _Scan:
    """Every date, time, activity ID and number in text, each marked ok or not. With any_id_ok, every
    ID-shaped token (e.g. XY-0123) that isn't in it fails too, even with a prefix no data has."""
    scan = _Scan(text)
    _scan_dates(scan, allowed)
    _scan_ids(scan, known_ids, cited_ids, unknown_id_reason)
    if any_id_ok is not None:
        for m in RE_ANY_ID.finditer(scan.rest):
            if m.group() not in any_id_ok and scan.take(m):
                scan.record(m.group(), "activity_id", False, unknown_id_reason)
    _scan_numbers(scan, allowed)
    return scan


def activity_ids_in(value) -> set[str]:
    """Activity IDs in tool data: the values of keys named activity_id or *_activity_id, and the strings
    in lists under keys ending in activity_ids."""
    found: set[str] = set()
    if isinstance(value, dict):
        for k, v in value.items():
            if isinstance(v, str) and (k == "activity_id" or k.endswith("_activity_id")):
                found.add(v)
            elif isinstance(v, list) and k.endswith("activity_ids"):
                found |= {x for x in v if isinstance(x, str)}
            else:
                found |= activity_ids_in(v)
    elif isinstance(value, list):
        for v in value:
            found |= activity_ids_in(v)
    return found


def check_answer(text: str, data: list, *, typed: str | None = None, sources: list[dict] | None = None,
                 versions: set[int] | None = None) -> dict:
    """The assistant's answer against all the data its tools returned in this turn (plus, if given, the
    numbers and dates the officer typed). Every activity ID in the text, and every cited source, must be
    in that data; every cited version must be one of the project's versions."""
    allowed = Allowed()
    allowed.add(data)
    if typed:
        allowed.add_typed(typed)
    ids = activity_ids_in(data)
    known = {i for i in ids if re.search(r"[A-Za-z]", i)}
    scan = scan_text(text, allowed, known, known, "activity ID not in the tool results", any_id_ok=ids)
    failures = [{"text": v["text"], "kind": v["kind"], "reason": v["reason"]} for v in scan.values if not v["ok"]]
    for src in sources or []:
        if versions is not None and src.get("version") not in versions:
            failures.append({"text": str(src.get("version")), "kind": "source",
                             "reason": "cited version is not a version of this project"})
        aid = src.get("activity_id")
        if aid is not None and aid not in ids:
            failures.append({"text": aid, "kind": "source", "reason": "cited activity is not in the tool results"})
    return {"passed": not failures, "failures": failures, "values": scan.values}


def _items_about(checks: list[dict], activity_id: str) -> list[dict]:
    return [item for c in checks for item in c.get("items", [])
            if activity_id in (item.get("activity_id"), item.get("predecessor_activity_id"),
                               item.get("successor_activity_id"))]


def project_allowed(summary: dict, checks: list[dict]) -> Allowed:
    allowed = Allowed()
    allowed.add(summary)
    for c in checks:  # counts, and the numbers in each check's reason and notes (project-level text)
        allowed.add(c.get("count"))
        allowed.add(c.get("counts"))
        allowed.add(c.get("reason"))
        allowed.add(c.get("notes"))
    return allowed


def check_letter(statements: list[dict], summary: dict, checks: list[dict],
                 activities: dict[int, dict[str, dict]]) -> dict:
    """statements: [{section, text, sources: [{version, activity_id}]}].
    activities: {version_number: {activity_id: activity}} for the previous and current versions."""
    base = project_allowed(summary, checks)
    known_ids = {aid for acts in activities.values() for aid in acts if re.search(r"[A-Za-z]", aid)}
    results = []
    for index, st in enumerate(statements):
        allowed, failures, warnings, cited = base.copy(), [], [], set()
        for src in st.get("sources", []):
            version, aid = src.get("version"), src.get("activity_id")
            if version not in activities:
                failures.append({"text": str(version), "kind": "source",
                                 "reason": f"cited version {version} is not one of the compared versions"})
                continue
            if aid is None:
                continue
            record = activities[version].get(aid)
            if record is None:
                other = next((acts[aid] for v, acts in activities.items() if v != version and aid in acts), None)
                if other is None:
                    failures.append({"text": aid, "kind": "source", "reason": "cited activity is in neither version"})
                    continue
                warnings.append(f"{aid} is not in version {version}; its record in the other version was used.")
                record = other
            cited.add(aid)
            allowed.add(record)
            allowed.add(_items_about(checks, aid))
        scan = scan_text(st.get("text", ""), allowed, known_ids, cited)
        failures.extend({"text": v["text"], "kind": v["kind"], "reason": v["reason"]}
                        for v in scan.values if not v["ok"])
        results.append({"index": index, "section": st.get("section"), "result": "fail" if failures else "pass",
                        "unverified": not st.get("sources"), "failures": failures, "warnings": warnings,
                        "values": scan.values})
    failed = [r for r in results if r["result"] == "fail"]
    return {
        "passed": not failed,
        "statements_checked": len(results),
        "statements_failed": len(failed),
        "statements_unverified": sum(r["unverified"] for r in results),
        "failures": [{"statement": r["index"], "section": r["section"], **f} for r in failed for f in r["failures"]],
        "statements": results,
    }
