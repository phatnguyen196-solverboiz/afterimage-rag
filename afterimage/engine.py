"""Deterministic local retrieval and incremental replay."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Iterable

STOP_WORDS = frozenset(
    "a an and are as at be by can do does for from how i in is it me of on or "
    "our should that the there this to use was what when where which who will with".split()
)


def terms(value: str) -> frozenset[str]:
    return frozenset(re.findall(r"[^\W_]+", value.casefold())) - STOP_WORDS


@dataclass(frozen=True)
class Section:
    id: str
    title: str
    excerpt: str
    revision: str = field(init=False)
    title_terms: frozenset[str] = field(init=False, repr=False)
    excerpt_terms: frozenset[str] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        if not all(isinstance(value, str) and value.strip() for value in (self.id, self.title, self.excerpt)):
            raise ValueError("A section requires a nonempty id, title and excerpt.")
        canonical = json.dumps((self.id, self.title, self.excerpt), ensure_ascii=False, separators=(",", ":"))
        object.__setattr__(self, "revision", sha256(canonical.encode("utf-8")).hexdigest())
        object.__setattr__(self, "title_terms", terms(self.title))
        object.__setattr__(self, "excerpt_terms", terms(self.excerpt))

    def public(self) -> dict:
        return {"id": self.id, "title": self.title, "excerpt": self.excerpt, "revision": self.revision}


@dataclass(frozen=True)
class Question:
    id: str
    text: str
    tokens: frozenset[str] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "tokens", terms(self.text))


@dataclass(frozen=True)
class Match:
    id: str
    revision: str
    score: int

    @property
    def rank(self) -> tuple[int, str]:
        return (-self.score, self.id)


@dataclass(frozen=True)
class Answer:
    text: str
    citation: Match | None
    retrieved: tuple[Match, ...]

    def public(self) -> dict:
        return asdict(self)


@dataclass
class Work:
    scores: int = 0
    renders: int = 0


@dataclass(frozen=True)
class Replay:
    answers: dict[str, Answer]
    reasons: dict[str, str]
    work: Work
    signature: tuple


def index(sections: Iterable[Section]) -> dict[str, Section]:
    result = {}
    for section in sections:
        if section.id in result:
            raise ValueError(f"Duplicate section ID: {section.id}")
        result[section.id] = section
    return result


def score(question: Question, section: Section, work: Work) -> Match | None:
    work.scores += 1
    title_hits = question.tokens & section.title_terms
    excerpt_hits = question.tokens & section.excerpt_terms
    if len(title_hits | excerpt_hits) < 2:
        return None
    return Match(section.id, section.revision, 4 * len(title_hits) + len(excerpt_hits))


def retrieve(question: Question, sections: dict[str, Section], work: Work, k: int) -> tuple[Match, ...]:
    matches = (score(question, section, work) for section in sections.values())
    return tuple(sorted((match for match in matches if match is not None), key=lambda match: match.rank)[:k])


def render(matches: tuple[Match, ...], sections: dict[str, Section], work: Work) -> Answer:
    work.renders += 1
    if not matches:
        return Answer("The handbook has no matching evidence.", None, ())
    citation = matches[0]
    return Answer(sections[citation.id].excerpt, citation, matches)


def signature(questions: tuple[Question, ...], sections: dict[str, Section], k: int) -> tuple:
    question_ids = {question.id: question.text for question in questions}
    if len(question_ids) != len(questions):
        raise ValueError("Duplicate question IDs.")
    return (
        k,
        tuple(sorted(question_ids.items())),
        tuple(sorted((key, section.revision) for key, section in sections.items())),
    )


def full_replay(questions: Iterable[Question], sections: dict[str, Section], k: int = 2) -> Replay:
    if k < 1:
        raise ValueError("k must be positive.")
    questions = tuple(questions)
    snapshot_signature = signature(questions, sections, k)
    work = Work()
    answers = {question.id: render(retrieve(question, sections, work, k), sections, work) for question in questions}
    return Replay(answers, dict.fromkeys(answers, "full replay"), work, snapshot_signature)


def changes(before: dict[str, Section], after: dict[str, Section]) -> tuple[dict[str, str], dict[str, Section]]:
    operations = {}
    replacements = {}
    for section_id in sorted(before.keys() | after.keys()):
        old, new = before.get(section_id), after.get(section_id)
        if old == new:
            continue
        if new is None:
            operations[section_id] = "deleted"
        else:
            operations[section_id] = "inserted" if old is None else "revised"
            replacements[section_id] = new
    return operations, replacements


def targeted_replay(
    questions: Iterable[Question],
    before: dict[str, Section],
    after: dict[str, Section],
    snapshot: Replay,
    k: int = 2,
) -> Replay:
    """Maintain top-k against the same question set and k used for the snapshot."""
    if k < 1:
        raise ValueError("k must be positive.")
    questions = tuple(questions)
    if snapshot.signature != signature(questions, before, k):
        raise ValueError("The snapshot belongs to a different corpus, question set or k.")
    operations, replacements = changes(before, after)
    work = Work()
    answers, reasons = {}, {}
    for question in questions:
        answer = snapshot.answers[question.id]
        cached = answer.retrieved
        cached_ids = {match.id for match in cached}
        stable = [match for match in cached if match.id not in operations]
        candidates = stable + [
            match for section in replacements.values()
            if (match := score(question, section, work)) is not None
        ]
        ranking = sorted(candidates, key=lambda match: match.rank)

        # An unchanged, previously uncached hit ranks below the old kth item.
        # When the old ranking was short, there are no such hits to recover.
        if len(cached) == k and (len(ranking) < k or ranking[k - 1].rank > cached[-1].rank):
            ranking.extend(
                match for key, section in after.items()
                if key not in cached_ids and key not in operations
                if (match := score(question, section, work)) is not None
            )
            ranking.sort(key=lambda match: match.rank)

        top_k = tuple(ranking[:k])
        if top_k == cached:
            answers[question.id] = answer
            continue

        dirty = next((match for match in cached if match.id in operations), None)
        if dirty is not None:
            reasons[question.id] = f"Retrieved section {operations[dirty.id]}: {dirty.id}"
        else:
            entrant = next(match for match in top_k if match.id not in cached_ids)
            reasons[question.id] = f"New contender enters retrieval: {entrant.id}"
        answers[question.id] = render(top_k, after, work)
    return Replay(answers, reasons, work, signature(questions, after, k))


DATA = Path(__file__).resolve().parent / "data" / "ferry.json"


def load_demo(path: Path = DATA) -> tuple[dict, dict[str, Section], list[Question]]:
    fixture = json.loads(path.read_text(encoding="utf-8"))
    sections = index(Section(**value) for value in fixture["sections"])
    questions = [Question(**value) for value in fixture["questions"]]
    return fixture, sections, questions


def revise(sections: dict[str, Section], scenario: dict) -> dict[str, Section]:
    result = dict(sections)
    for section_id in scenario.get("delete", []):
        del result[section_id]
    result.update(index(Section(**value) for value in scenario.get("upsert", [])))
    return result


def run_scenario(fixture: dict, scenario_id: str, before: dict[str, Section], questions: list[Question]) -> dict:
    scenario = fixture["scenarios"][scenario_id]
    k = fixture["top_k"]
    after = revise(before, scenario)
    original = full_replay(questions, before, k)
    targeted = targeted_replay(questions, before, after, original, k)
    full = full_replay(questions, after, k)
    operations, _ = changes(before, after)
    checks = []
    expected_after = fixture["baseline"] | scenario.get("expected", {})
    for question in questions:
        old, new = original.answers[question.id], targeted.answers[question.id]
        checks.append(
            {
                "id": question.id,
                "question": question.text,
                "before": old.public(),
                "after": new.public(),
                "replay_reason": targeted.reasons.get(question.id),
                "oracle_equal": full.answers[question.id] == new,
                "expected_evidence": expected_after[question.id],
                "expected_equal": _expected(old, fixture["baseline"][question.id])
                and _expected(new, expected_after[question.id]),
            }
        )
    return {
        "id": scenario_id,
        "title": scenario["title"],
        "description": scenario["description"],
        "top_k": k,
        "changes": [
            {
                "id": section_id,
                "operation": operation,
                "before": before[section_id].public() if section_id in before else None,
                "after": after[section_id].public() if section_id in after else None,
            }
            for section_id, operation in operations.items()
        ],
        "sections": {
            "before": {key: value.public() for key, value in before.items()},
            "after": {key: value.public() for key, value in after.items()},
        },
        "checks": checks,
        "metrics": {
            "queries": len(questions),
            "oracle_matches": sum(check["oracle_equal"] for check in checks),
            "expected_matches": sum(check["expected_equal"] for check in checks),
            "impact_matches": set(targeted.reasons) == set(scenario["expected_replays"]),
            "targeted": asdict(targeted.work),
            "full": asdict(full.work),
        },
    }


def _expected(answer: Answer, labels: dict | None) -> bool:
    if labels is None:
        return answer.citation is None
    return (
        answer.citation is not None
        and answer.citation.id == labels["id"]
        and labels["contains"] in answer.text
    )
