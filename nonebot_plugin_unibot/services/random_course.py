"""Versioned CN random-class rules, drawing, score bounds and pass outlook.

The public catalog supplies playability and note counts. Personal Score[] is
optional and is only joined by the exact (song id, difficulty) chart key.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from fractions import Fraction
from functools import lru_cache
import random
import re
import unicodedata

from .rating import chart_rating, current_version, eligible
from .song_model import Catalog, Chart, Song


WIKI_SOURCE = "https://wikiwiki.jp/chunithmwiki/%E3%82%AF%E3%83%A9%E3%82%B9%E8%AA%8D%E5%AE%9A%28VERSE%29"
SEGA_SOURCE = "https://info-chunithm.sega.jp/10804/"
HDD_SOURCE = "SDHD X-VERSE-X 2.45.00 A000 CourseDifSort/CourseRule"
RULE_SET_VERSION = 24500
RULE_SET_NAME = "X-VERSE-X"

MISS = "miss"
JUSTICE_OR_BELOW = "justice_or_below"
# (MISS or any non-critical judgement, count that ends the play).
_HARD_SKILLS = ((MISS, 20), (MISS, 10), (JUSTICE_OR_BELOW, 300), (MISS, 10))
_MODERN_SKILL_MARKS = {
    "hard": _HARD_SKILLS,
    "brave": ((JUSTICE_OR_BELOW, 150),),
    "absolute": ((JUSTICE_OR_BELOW, 50),),
    "catastrophy": ((JUSTICE_OR_BELOW, 10),),
}
_LEGACY_SKILL_MARKS = {
    "hard": _HARD_SKILLS,
    "absolute": ((JUSTICE_OR_BELOW, 150), (JUSTICE_OR_BELOW, 150)),
    "absolutep": ((JUSTICE_OR_BELOW, 50),),
    "catastrophy": ((JUSTICE_OR_BELOW, 10),),
}
SKILL_MARKS_BY_CN_VERSION = {
    "2024": _LEGACY_SKILL_MARKS,  # SUN PLUS clear marks, including surviving NEW skills.
    "2025": _LEGACY_SKILL_MARKS,  # LUMINOUS family, same thresholds for remaining sources.
    "2026": _MODERN_SKILL_MARKS,  # VERSE skill labels from 2025-09-16.
    "2027": _MODERN_SKILL_MARKS,
}
_CN_MODERN_SKILLS = date(2025, 9, 16)
_COMBO_SCORE_FLOORS = {"fullcombo": 500_000, "alljustice": 1_000_000, "alljusticecritical": 1_010_000}


@dataclass(frozen=True)
class CourseRule:
    key: str
    name: str
    short_name: str
    levels: tuple[str, str, str]
    initial_life: int
    damage_condition: str
    recovery_life: int
    badge_slot: int
    version: int = RULE_SET_VERSION
    source: tuple[str, ...] = (WIKI_SOURCE, SEGA_SOURCE, HDD_SOURCE)

    @property
    def title(self):
        return f"{self.name} · RANDOM"

    @property
    def damage_label(self):
        return "MISS" if self.damage_condition == MISS else "JUSTICE 及以下"


RULES = (
    CourseRule("I", "CLASS Ⅰ", "I", ("10", "10+", "11"), 50, MISS, 10, 1),
    CourseRule("II", "CLASS Ⅱ", "II", ("11+", "12", "12+"), 50, MISS, 0, 2),
    CourseRule("III", "CLASS Ⅲ", "III", ("12+", "13", "13+"), 30, MISS, 0, 3),
    CourseRule("IV", "CLASS Ⅳ", "IV", ("13+", "14", "14+"), 500, JUSTICE_OR_BELOW, 0, 4),
    CourseRule("V", "CLASS Ⅴ", "V", ("14", "14+", "15"), 300, JUSTICE_OR_BELOW, 0, 5),
    CourseRule("infinity", "CLASS ∞", "∞", ("14+", "15", "15+"), 200, JUSTICE_OR_BELOW, 0, 6),
)
RULES_BY_KEY = {rule.key: rule for rule in RULES}
RULES_BY_VERSION = {RULE_SET_VERSION: RULES}
# The CN cabinet and the LXNS public resource pack version independently.
RULE_VERSION_BY_CATALOG = {24000: RULE_SET_VERSION, 24500: RULE_SET_VERSION}

_COMMANDS = {
    "一段": "I", "1段": "I",
    "二段": "II", "2段": "II",
    "三段": "III", "3段": "III",
    "四段": "IV", "4段": "IV",
    "五段": "V", "5段": "V",
    "无限": "infinity", "无限段": "infinity", "∞": "infinity",
}
_COMMAND_RE = re.compile(r"^[/!.]?\s*随机\s*(一段|1段|二段|2段|三段|3段|四段|4段|五段|5段|无限段|无限|∞)\s*$",
                         re.IGNORECASE)


class CoursePoolError(ValueError):
    def __init__(self, levels):
        self.levels = tuple(levels)
        super().__init__("random course pool is empty")


class RuleVersionError(ValueError):
    pass


@dataclass(frozen=True)
class ChartChoice:
    song: Song
    chart: Chart

    @property
    def key(self):
        return self.song.id, self.chart.difficulty

    @property
    def note_count(self):
        notes = self.chart.attributes.get("notes")
        value = notes.get("total") if isinstance(notes, dict) else None
        return value if type(value) is int and value > 0 else None


@dataclass(frozen=True)
class CourseDraw:
    rule: CourseRule
    choices: tuple[ChartChoice, ChartChoice, ChartChoice]
    pool_counts: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class JudgementBounds:
    total: int
    lost_min: int
    lost_max: int
    consistent: bool
    miss_min: int
    miss_max: int
    attack_min: int
    attack_max: int
    noncritical_min: int
    noncritical_max: int


@dataclass(frozen=True)
class HistoricalEvidence:
    source: str
    upper: int | None
    lower: int = 0


@dataclass(frozen=True)
class TrackAssessment:
    choice: ChartChoice
    record: dict | None
    score_source: str | None
    confidence: float
    bounds: JudgementBounds | None
    history: tuple[HistoricalEvidence, ...] = ()
    similar_upper: int | None = None
    similar_count: int = 0
    rating_support: bool = False

    @property
    def historical_upper(self):
        return min((item.upper for item in self.history if item.upper is not None), default=None)

    @property
    def historical_lower(self):
        return min((item.lower for item in self.history), default=None)


@dataclass(frozen=True)
class LifeSimulation:
    passed: bool
    final_life: int
    failed_track: int | None

@dataclass(frozen=True)
class CoursePrediction:
    key: str
    label: str
    confidence: float
    historical: LifeSimulation | None = None
    comparison: LifeSimulation | None = None


PREDICTION_LABELS = {
    "hope_high": "过段希望很大",
    "hope_good": "过段希望较大",
    "challenge": "有一定挑战",
    "hard": "过段难度较高",
    "insufficient": "数据不足",
}


def normalize_command(text):
    return " ".join(unicodedata.normalize("NFKC", str(text or "")).strip().split())


def parse_command(text):
    match = _COMMAND_RE.fullmatch(normalize_command(text))
    if match is None:
        return None
    return RULES_BY_KEY[_COMMANDS[match.group(1)]]


def rules_for_version(version):
    try:
        return RULES_BY_VERSION[int(version)]
    except (KeyError, TypeError, ValueError):
        raise RuleVersionError(f"random course rules are not configured for catalog version {version!r}") from None


def active_rule_set(catalog):
    try:
        catalog_version = current_version(catalog)
    except ValueError as error:
        raise RuleVersionError("random course needs an authoritative catalog version") from error
    if catalog_version not in RULE_VERSION_BY_CATALOG:
        raise RuleVersionError(f"random course rules are not configured for catalog version {catalog_version!r}")
    return catalog_version, rules_for_version(RULE_VERSION_BY_CATALOG[catalog_version])


def version_title(catalog, version):
    for row in catalog.metadata.get("versions", []):
        if isinstance(row, dict) and row.get("version") == version and isinstance(row.get("title"), str):
            return row["title"]
    return f"CHUNITHM {RULE_SET_NAME}" if version == RULE_SET_VERSION else str(version)


def eligible_pool(catalog: Catalog, rule: CourseRule, track_index: int, *, now=None):
    level = rule.levels[track_index]
    return tuple(
        ChartChoice(song, chart)
        for song in catalog.songs.values()
        for chart in song.charts
        if chart.difficulty < 5
        and chart.attributes.get("level") == level
        and eligible(song, chart, now)
    )


def pool_counts(catalog: Catalog, rule: CourseRule, *, now=None):
    return tuple((level, len(eligible_pool(catalog, rule, index, now=now)))
                 for index, level in enumerate(rule.levels))


def draw_course(catalog: Catalog, rule: CourseRule, *, rng=None, now=None):
    """Draw independently with replacement, as the in-game Random course does."""
    rng = rng or random.SystemRandom()
    pools = [eligible_pool(catalog, rule, index, now=now) for index in range(3)]
    empty = [rule.levels[index] for index, pool in enumerate(pools) if not pool]
    if empty:
        raise CoursePoolError(empty)
    choices = tuple(rng.choice(pool) for pool in pools)
    return CourseDraw(rule, choices, tuple((level, len(pool)) for level, pool in zip(rule.levels, pools)))


def score_from_judgements(critical, justice, attack, miss):
    """Exact CHUNITHM integer score from weighted note values.

    CRITICAL/JUSTICE/ATTACK are worth 101/100/50 units, MISS zero, and one
    unit is 1,010,000 / (101 * N). The final score is floored.
    """
    counts = critical, justice, attack, miss
    if any(type(count) is not int or count < 0 for count in counts) or not sum(counts):
        raise ValueError("invalid judgement counts")
    total = sum(counts)
    return (101 * critical + 100 * justice + 50 * attack) * 10000 // total


def _ceil_div(numerator, denominator):
    return -(-numerator // denominator)


@lru_cache(maxsize=512)
def judgement_bounds(score, total):
    """Find exact extrema for all feasible (J, A, M) at the floored score."""
    if type(total) is not int or total <= 0:
        raise ValueError("invalid total note count")
    if type(score) is not int or not 0 <= score <= 1_010_000:
        raise ValueError("invalid score")
    deficit = 1_010_000 - score
    # D - 1 < 10000 L / N <= D. The left endpoint is open even when integral.
    loss_lo = (total * (deficit - 1)) // 10_000 + 1
    loss_hi = total * deficit // 10_000
    first_miss = max(0, _ceil_div(loss_lo - 51 * total, 50))
    last_miss = min(total, loss_hi // 101)
    minimum = maximum = None
    if loss_lo <= loss_hi:
        for miss in range(first_miss, last_miss + 1):
            notes = total - miss
            lo, hi = loss_lo - 101 * miss, loss_hi - 101 * miss
            # At fixed M and A, J can fill [0, notes - A] in single units.
            first_attack = max(0, _ceil_div(lo - notes, 50))
            last_attack = min(notes, hi // 51)
            if first_attack > last_attack:
                continue
            # A + max(0, lo - 51*A) is minimized next to its turning point.
            nearest = (min(last_attack, max(first_attack, attack))
                       for attack in (lo // 51, _ceil_div(lo, 51)))
            low_count = min(miss + attack + max(0, lo - 51 * attack) for attack in nearest)
            low = (101 * miss + max(lo, 51 * first_attack), miss, first_attack, low_count)
            high = (101 * miss + min(hi, notes + 50 * last_attack), miss, last_attack,
                    miss + min(notes, hi - 50 * first_attack))
            minimum = low if minimum is None else tuple(map(min, minimum, low))
            maximum = high if maximum is None else tuple(map(max, maximum, high))
    if minimum is None:
        return JudgementBounds(total, loss_lo, loss_hi, False, 0, 0, 0, 0, 0, 0)
    lost, miss, attack, noncritical = zip(minimum, maximum)
    return JudgementBounds(total, *lost, True, *miss, *attack, *noncritical)


def exact_judgements(record, total):
    """Return exact nested judge counts only when supplied and score-consistent."""
    for field in ("judge_counts", "judgments", "judgements"):
        value = record.get(field)
        if not isinstance(value, dict):
            continue
        critical = value.get("critical", value.get("justice_critical", value.get("jcritical")))
        justice, attack, miss = value.get("justice"), value.get("attack"), value.get("miss")
        counts = (critical, justice, attack, miss)
        if any(type(item) is not int or item < 0 for item in counts):
            continue
        if sum(counts) != total:
            continue
        if score_from_judgements(*counts) != record.get("score"):
            return None
        return dict(zip(("critical", "justice", "attack", "miss"), counts))
    return None


def _skill_sources(choice, clear):
    # The date is when this chart first became playable in CN. A chart's original
    # Japanese version and the date a score was uploaded cannot date its lamp.
    released = choice.chart.attributes.get("release_date")
    try:
        modern_only = date.fromisoformat(released) >= _CN_MODERN_SKILLS
    except (TypeError, ValueError):
        modern_only = False
    versions = ("2026", "2027") if modern_only else SKILL_MARKS_BY_CN_VERSION
    return tuple(source for version in versions
                 for source in SKILL_MARKS_BY_CN_VERSION[version].get(clear, ()))


def _skill_evidence(rule, choice, record, total):
    clear = str(record.get("clear") or "").lower().replace("+", "p")
    sources = _skill_sources(choice, clear)
    if not sources:
        return None
    score = record["score"]
    if total is not None:
        # Even putting all permitted bad judgements into MISS cannot put this
        # clear below the best score. An inconsistent mark carries no bound.
        most_miss = min(total, max(threshold for _, threshold in sources) - 1)
        if score < score_from_judgements(total - most_miss, 0, 0, most_miss):
            return None
    if rule.damage_condition == JUSTICE_OR_BELOW and any(metric == MISS for metric, _ in sources):
        return HistoricalEvidence("skill", None)
    upper = max(threshold for _, threshold in sources) - 1
    return HistoricalEvidence("skill", min(upper, total) if total else upper)


def _record_evidence(rule, choice, record):
    total = choice.note_count
    bounds = judgement_bounds(record["score"], total) if total else None
    history = []
    is_miss = rule.damage_condition == MISS
    if bounds is not None and bounds.consistent:
        counts = exact_judgements(record, total)
        if counts is not None:
            damage = counts["miss"] if is_miss else sum(counts[key] for key in ("miss", "attack", "justice"))
            history.append(HistoricalEvidence("score_judgements", damage, damage))
        else:
            low, high = ((bounds.miss_min, bounds.miss_max) if is_miss else
                         (bounds.noncritical_min, bounds.noncritical_max))
            history.append(HistoricalEvidence("score", high, low))
    # A malformed score/物量 pair can come from a chart revision. Its lamps may
    # refer to that revision too, so do not treat them as current-chart proof.
    if bounds is not None and not bounds.consistent:
        return bounds, ()
    skill = _skill_evidence(rule, choice, record, total)
    if skill is not None:
        history.append(skill)
    combo = str(record.get("full_combo") or "").lower()
    floor = _COMBO_SCORE_FLOORS.get(combo)
    if floor is not None and record["score"] >= floor:
        upper = 0 if is_miss or combo == "alljusticecritical" else None
        lower = 0
        if upper is None and bounds is not None:
            # An independent FC/AJ run cannot outscore the best. With no MISS,
            # each bad judgement loses at most 51 units (FC) or 1 unit (AJ).
            weight = 51 if combo == "fullcombo" else 1
            lower = _ceil_div(bounds.lost_min, weight)
        history.append(HistoricalEvidence(combo, upper, lower))
    if record["score"] == 1_010_000 and not any(item.upper == 0 for item in history):
        history.append(HistoricalEvidence("perfect_score", 0))
    return bounds, tuple(history)


def _similar_evidence(rule, catalog, records, target, now):
    if target.note_count is None:
        return None, 0
    target_constant = Decimal(str(target.chart.attributes["level_value"]))
    candidates = []
    for (song_id, difficulty), record in records.items():
        if not 0 <= difficulty < 5 or song_id == target.song.id:
            continue
        song = catalog.songs.get(song_id)
        chart = next((item for item in song.charts if item.difficulty == difficulty), None) if song else None
        if chart is None or not eligible(song, chart, now):
            continue
        choice = ChartChoice(song, chart)
        gap = abs(Decimal(str(chart.attributes["level_value"])) - target_constant)
        if gap > Decimal("0.50") or choice.note_count is None:
            continue
        candidates.append((gap, song_id, difficulty, choice, record))
    selected = {}
    for _, song_id, _, choice, record in sorted(candidates):
        if song_id in selected:
            continue
        _, history = _record_evidence(rule, choice, record)
        upper = min((item.upper for item in history if item.upper is not None), default=None)
        if upper is not None:
            selected[song_id] = _ceil_div(upper * target.note_count, choice.note_count)
        if len(selected) == 8:
            break
    ordered = sorted(selected.values())
    if not ordered:
        return None, 0
    return ordered[_ceil_div(3 * len(ordered), 4) - 1], len(ordered)


def assess_track(rule, choice, catalog, records, player_rating, *, now=None):
    record = records.get(choice.key)
    if record is not None:
        bounds, history = _record_evidence(rule, choice, record)
        if any(item.upper is not None for item in history):
            return TrackAssessment(choice, record, "same", 0.85, bounds, history)
    else:
        bounds, history = None, ()
    rating_support = (player_rating is not None and
                      Decimal(str(player_rating)) >= chart_rating(choice.chart.attributes["level_value"], 1_005_000))
    similar, count = _similar_evidence(rule, catalog, records, choice, now) if records else (None, 0)
    source = "similar" if count >= 3 else "similar_low" if count else "rating" if player_rating is not None else None
    confidence = 0.55 + 0.05 * rating_support if count >= 3 else 0.35 if count else 0.15 if source else 0.0
    return TrackAssessment(choice, record, source, confidence, bounds, history, similar, count, rating_support)


def simulate(rule, damages):
    life = rule.initial_life
    for index, damage in enumerate(damages):
        life -= damage
        if life <= 0:
            return LifeSimulation(False, life, index + 1)
        if index < 2 and rule.recovery_life:
            life = min(rule.initial_life, life + rule.recovery_life)
    return LifeSimulation(True, life, None)


def classify_prediction(rule, tracks):
    confidence = min(track.confidence for track in tracks)
    direct = [track.historical_upper for track in tracks]
    if all(upper is not None for upper in direct):
        historical = simulate(rule, direct)
        if historical.passed:
            margin = Fraction(historical.final_life, rule.initial_life)
            if margin >= Fraction(2, 5):
                return CoursePrediction("hope_high", PREDICTION_LABELS["hope_high"], confidence, historical)
            if margin >= Fraction(3, 20):
                return CoursePrediction("hope_good", PREDICTION_LABELS["hope_good"], confidence, historical)
        else:
            lows = [track.historical_lower for track in tracks]
            # A failing optimistic scenario is negative evidence only across
            # the supplied historical runs. A wide interval alone is neutral.
            if not simulate(rule, lows).passed:
                return CoursePrediction("hard", PREDICTION_LABELS["hard"], confidence, historical)
        return CoursePrediction("challenge", PREDICTION_LABELS["challenge"], confidence, historical)

    if any(upper is None and track.similar_count < 3 for upper, track in zip(direct, tracks)):
        return CoursePrediction("insufficient", PREDICTION_LABELS["insufficient"], confidence)
    comparison = simulate(rule, [upper if upper is not None else track.similar_upper
                                 for upper, track in zip(direct, tracks)])
    corroborated = all(upper is not None or track.similar_count >= 5 or track.rating_support
                       for upper, track in zip(direct, tracks))
    key = ("hope_good" if direct.count(None) == 1
           and corroborated and comparison.passed and comparison.final_life * 5 >= rule.initial_life * 2
           else "challenge")
    return CoursePrediction(key, PREDICTION_LABELS[key], confidence, comparison=comparison)


def assess_course(rule, catalog, draw, snapshot=None):
    records = {(row["id"], row["level_index"]): row for row in snapshot.scores} if snapshot else {}
    player_rating = snapshot.player.get("rating") if snapshot else None
    tracks = tuple(assess_track(rule, choice, catalog, records, player_rating) for choice in draw.choices)
    return tracks, classify_prediction(rule, tracks)


def score_label(score):
    if score >= 1_009_000:
        return "sssp"
    if score >= 1_007_500:
        return "sss"
    if score >= 1_005_000:
        return "ssp"
    if score >= 1_000_000:
        return "ss"
    if score >= 990_000:
        return "sp"
    if score >= 975_000:
        return "s"
    if score >= 950_000:
        return "aaa"
    if score >= 925_000:
        return "aa"
    if score >= 900_000:
        return "a"
    if score >= 800_000:
        return "bbb"
    if score >= 700_000:
        return "bb"
    if score >= 600_000:
        return "b"
    if score >= 500_000:
        return "c"
    return "d"
