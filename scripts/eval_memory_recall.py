"""Retrieval-only evaluation of personal-memory recall on a synthetic, fictional fixture.

    python -m scripts.eval_memory_recall [--mode keyword|hybrid|both] [--split all|tune|held_out]
                                         [--json out.json] [--sweep] [--show-failures]

It measures whether `gateway.memory_retrieval` finds the right saved note, asks which one when
notes conflict, and abstains when nothing supports an answer (PROJECT_PLAN "Pilot scorecard",
"Does recall work?"). It does not judge spoken replies: factual support and appropriate uncertainty
in responses still need human review.

Each household's notes are ranked on their own, exactly as the gateway ranks one authorized
household's notes, so other households' notes are never candidates.

Metrics (answerable = expect "single" or "ambiguous"):
  recall@k   share of a query's relevant note ids found in the first k results of `rank`, averaged
             over answerable queries (a contradiction needs both notes for full credit)
  MRR        mean reciprocal rank of the first relevant note in `rank` (0 when absent)
  decision   `choose` was right: the one relevant note for "single"; two or more notes including
             every relevant one for "ambiguous"; nothing for "none"
  false-conf `choose` returned exactly one note that is not the expected single answer, i.e. it
             answered an unanswerable question or asserted one side of a contradiction
  abstain    `choose` returned nothing, among queries whose expectation is "none"
"""

import argparse
import itertools
import json
import sys
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Protocol

from gateway.memory_retrieval import ScoredNote, choose, rank, choose_from_ranked
from gateway.settings import ConfigurationError, EmbeddingSettings, load_settings

FIXTURE = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "memory_recall.json"
CATEGORIES = ("paraphrase", "keyword", "repeat", "contradiction", "unanswerable", "cross_household", "filler")
EXPECTS = ("single", "ambiguous", "none")
SPLITS = ("all", "tune", "held_out")
RECALL_TARGET = 0.90  # PROJECT_PLAN: at least 90% of answerable cases find the right source in the top three.
SWEEP_GRID = {
    "semantic_floor": (0.1, 0.2, 0.3, 0.4),
    "semantic_weight": (0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0),
    "min_score": (0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7),
    "margin": (0.02, 0.04, 0.06, 0.08, 0.1, 0.12, 0.15),
}
SCOPE_NOTICE = (
    "Retrieval metrics only, on synthetic fictional notes. They are not response-quality metrics: "
    "human reviewers must still score factual support and appropriate uncertainty in replies."
)


class Embedder(Protocol):
    model_id: str

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]] | None: ...

    def embed_query(self, text: str) -> list[float] | None: ...


@dataclass
class Vectors:
    """Document vectors per household (by note id) and one vector per query id (None = failed)."""

    notes: dict[str, dict[str, list[float]]] = field(default_factory=dict)
    queries: dict[str, list[float] | None] = field(default_factory=dict)


@dataclass(frozen=True)
class QueryResult:
    id: str
    household: str
    query: str
    category: str
    expect: str
    relevant: tuple[str, ...]
    held_out: bool
    intent: str | None
    ranked: tuple[str, ...]
    chosen: tuple[str, ...]
    keyword_fallback: bool = False


def load_fixture(path: Path | str = FIXTURE) -> dict[str, Any]:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def select(queries: Iterable[Mapping[str, Any]], split: str) -> list[Mapping[str, Any]]:
    if split not in SPLITS:
        raise ValueError(f"split must be one of {SPLITS}")
    return [q for q in queries if split == "all" or q["held_out"] == (split == "held_out")]


def embed_fixture(fixture: Mapping[str, Any], embedder: Embedder,
                  queries: Iterable[Mapping[str, Any]] | None = None) -> Vectors | None:
    """Embed each household's notes once as documents and each query once. None if documents fail."""
    vectors = Vectors()
    for household, data in fixture["households"].items():
        notes = data["notes"]
        embedded = embedder.embed_documents([note["content"] for note in notes])
        if embedded is None or len(embedded) != len(notes):
            return None
        vectors.notes[household] = {note["id"]: vector for note, vector in zip(notes, embedded)}
    for query in fixture["queries"] if queries is None else queries:
        vectors.queries[query["id"]] = embedder.embed_query(query["query"])
    return vectors


def decide(ranked: Sequence[ScoredNote], settings: EmbeddingSettings) -> list[Mapping[str, Any]]:
    """`choose`'s hybrid decision applied to an existing ranking, so a sweep ranks once per weight.

    tests/test_memory_recall_eval.py checks that this matches `choose` whenever a query vector exists.
    """
    return choose_from_ranked(ranked, settings)


def _ids(notes: Iterable[Mapping[str, Any]]) -> tuple[str, ...]:
    return tuple(note["id"] for note in notes)


def _result(query: Mapping[str, Any], ranked: Sequence[ScoredNote], chosen: Iterable[Mapping[str, Any]],
            own_ids: set[str], fallback: bool) -> QueryResult:
    result = QueryResult(
        id=query["id"], household=query["household"], query=query["query"], category=query["category"],
        expect=query["expect"], relevant=tuple(query["relevant"]), held_out=query["held_out"],
        intent=query.get("intent"), ranked=_ids(item.note for item in ranked), chosen=_ids(chosen),
        keyword_fallback=fallback,
    )
    foreign = set(result.ranked + result.chosen) - own_ids
    if foreign:  # Cannot happen while only own notes are passed; guards future changes to this script.
        raise AssertionError(f"{query['id']} returned notes from another household: {sorted(foreign)}")
    return result


def run(fixture: Mapping[str, Any], *, settings: EmbeddingSettings, vectors: Vectors | None = None,
        split: str = "all", queries: Sequence[Mapping[str, Any]] | None = None) -> list[QueryResult]:
    """Rank and choose for every selected query, passing only that query's household's notes.

    With `vectors`, a query whose own vector is missing falls back to keyword recall, as the gateway
    does when the embedding call fails.
    """
    households = fixture["households"]
    selected = select(fixture["queries"], split) if queries is None else list(queries)
    results = []
    for query in selected:
        household = query["household"]
        notes = households[household]["notes"]
        query_vector = vectors.queries.get(query["id"]) if vectors else None
        note_vectors = vectors.notes.get(household) if vectors and query_vector is not None else None
        ranked = rank(query["query"], notes, settings=settings, query_vector=query_vector, note_vectors=note_vectors)
        chosen = choose(query["query"], notes, settings=settings, query_vector=query_vector, note_vectors=note_vectors)
        results.append(_result(query, ranked, chosen, {n["id"] for n in notes},
                               fallback=vectors is not None and query_vector is None))
    return results


def is_correct(result: QueryResult) -> bool:
    chosen = set(result.chosen)
    if result.expect == "single":
        return result.chosen == result.relevant
    if result.expect == "ambiguous":
        return len(chosen) >= 2 and set(result.relevant) <= chosen
    return not chosen


def is_false_confident(result: QueryResult) -> bool:
    return len(result.chosen) == 1 and not (result.expect == "single" and result.chosen == result.relevant)


def _recall_at(result: QueryResult, k: int) -> float:
    return len(set(result.ranked[:k]) & set(result.relevant)) / len(result.relevant)


def _reciprocal_rank(result: QueryResult) -> float:
    for position, note_id in enumerate(result.ranked, 1):
        if note_id in result.relevant:
            return 1 / position
    return 0.0


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def metrics(results: Sequence[QueryResult]) -> dict[str, Any]:
    answerable = [r for r in results if r.expect != "none"]
    unanswerable = [r for r in results if r.expect == "none"]
    return {
        "n": len(results),
        "answerable": len(answerable),
        "recall@1": _mean([_recall_at(r, 1) for r in answerable]),
        "recall@3": _mean([_recall_at(r, 3) for r in answerable]),
        "mrr": _mean([_reciprocal_rank(r) for r in answerable]),
        "decision_accuracy": _mean([float(is_correct(r)) for r in results]),
        "false_confident_rate": _mean([float(is_false_confident(r)) for r in results]),
        "false_confident": sum(is_false_confident(r) for r in results),
        "abstention_on_none": _mean([float(not r.chosen) for r in unanswerable]),
        "missed_answerable": sum(not r.chosen for r in answerable),
        "keyword_fallbacks": sum(r.keyword_fallback for r in results),
    }


def repeat_consistency(results: Sequence[QueryResult]) -> dict[str, Any]:
    """Among repeated questions (same intent), how many groups got the same `choose` result every time."""
    groups: dict[str, set[tuple[str, ...]]] = defaultdict(set)
    for r in results:
        if r.intent:
            groups[r.intent].add(tuple(sorted(r.chosen)))
    consistent = sum(len(outcomes) == 1 for outcomes in groups.values())
    return {"groups": len(groups), "consistent": consistent}


def summarize(results: Sequence[QueryResult]) -> dict[str, Any]:
    overall = metrics(results)
    recall3 = overall["recall@3"]
    return {
        "overall": overall,
        "by_category": {c: metrics([r for r in results if r.category == c]) for c in CATEGORIES
                        if any(r.category == c for r in results)},
        "repeat_consistency": repeat_consistency(results),
        "recall_target": {"threshold": RECALL_TARGET, "recall@3": recall3,
                          "passed": recall3 is not None and recall3 >= RECALL_TARGET},
    }


def objective(summary_metrics: Mapping[str, Any]) -> float:
    return (summary_metrics["decision_accuracy"] or 0.0) - 2 * (summary_metrics["false_confident_rate"] or 0.0)


def sweep(fixture: Mapping[str, Any], vectors: Vectors, base: EmbeddingSettings,
          grid: Mapping[str, Sequence[float]] = SWEEP_GRID) -> dict[str, Any]:
    """Grid-search weight, min_score and margin on the tune split only; report held-out for the winner.

    `rank` depends only on the weight, so each query is ranked once per weight and `decide` applies
    every (min_score, margin) pair to that ranking.
    """
    tune = select(fixture["queries"], "tune")
    households = fixture["households"]
    best: tuple[tuple[float, float, float], EmbeddingSettings, dict[str, Any]] | None = None
    for floor, weight in itertools.product(grid.get("semantic_floor", (base.semantic_floor,)), grid["semantic_weight"]):
        weighted = replace(base, semantic_weight=weight, semantic_floor=floor)
        fallback = {q["id"] for q in tune if vectors.queries.get(q["id"]) is None}
        keyword = {r.id: r for r in run(fixture, settings=weighted, queries=[q for q in tune if q["id"] in fallback])}
        ranked = {}
        for query in tune:
            if query["id"] not in fallback:
                household = query["household"]
                ranked[query["id"]] = rank(query["query"], households[household]["notes"], settings=weighted,
                                           query_vector=vectors.queries[query["id"]],
                                           note_vectors=vectors.notes[household])
        for min_score, margin in itertools.product(grid["min_score"], grid["margin"]):
            candidate = replace(weighted, min_score=min_score, margin=margin)
            results = [
                keyword[q["id"]] if q["id"] in fallback else _result(
                    q, ranked[q["id"]], decide(ranked[q["id"]], candidate),
                    {n["id"] for n in households[q["household"]]["notes"]}, fallback=False)
                for q in tune
            ]
            scores = metrics(results)
            key = (objective(scores), scores["recall@3"] or 0.0, -abs(min_score - base.min_score))
            if best is None or key > best[0]:
                best = (key, candidate, scores)
    assert best is not None
    _, chosen, tune_scores = best
    held_out = summarize(run(fixture, settings=chosen, vectors=vectors, split="held_out"))
    return {
        "settings": {"semantic_floor": chosen.semantic_floor, "semantic_weight": chosen.semantic_weight,
                     "min_score": chosen.min_score, "margin": chosen.margin},
        "tune": tune_scores,
        "held_out": held_out,
        "objective": "decision_accuracy - 2 * false_confident_rate (tune split)",
    }


# ---------------------------------------------------------------- output

def _fmt(value: Any) -> str:
    if value is None:
        return "  n/a"
    if isinstance(value, float):
        return f"{value:5.2f}"
    return f"{value:>5}"


COLUMNS = (("n", "n"), ("ans", "answerable"), ("R@1", "recall@1"), ("R@3", "recall@3"), ("MRR", "mrr"),
           ("dec", "decision_accuracy"), ("fconf", "false_confident_rate"), ("abst", "abstention_on_none"),
           ("miss", "missed_answerable"))


def format_summary(title: str, summary: Mapping[str, Any]) -> str:
    header = f"{'category':<16}" + "".join(f"{label:>7}" for label, _ in COLUMNS)
    lines = [title, header, "-" * len(header)]
    rows = list(summary["by_category"].items()) + [("ALL", summary["overall"])]
    for name, values in rows:
        lines.append(f"{name:<16}" + "".join(f"{_fmt(values[key]):>7}" for _, key in COLUMNS))
    target = summary["recall_target"]
    verdict = "PASS" if target["passed"] else "FAIL"
    lines.append(f"Plan target: answerable recall@3 >= {target['threshold']:.0%}: {_fmt(target['recall@3']).strip()} "
                 f"-> {verdict}")
    consistency = summary["repeat_consistency"]
    lines.append(f"Repeated questions answered identically: {consistency['consistent']}/{consistency['groups']} "
                 "intent groups")
    fallbacks = summary["overall"]["keyword_fallbacks"]
    if fallbacks:
        lines.append(f"Query embeddings failed for {fallbacks} queries; those used keyword recall.")
    return "\n".join(lines)


def format_failures(results: Sequence[QueryResult]) -> str:
    lines = ["Incorrect decisions (synthetic queries; note ids only):"]
    for r in results:
        if not is_correct(r):
            flag = " FALSE-CONFIDENT" if is_false_confident(r) else ""
            lines.append(f"  {r.id} [{r.category}/{r.expect}] {r.query!r}: expected {list(r.relevant)}, "
                         f"chose {list(r.chosen)}, top3 {list(r.ranked[:3])}{flag}")
    return "\n".join(lines)


def _hybrid_embedder(out: Callable[[str], None]) -> tuple[Any, EmbeddingSettings] | None:
    needs = ("Hybrid mode needs an embedding provider: set EMBEDDINGS_PROVIDER=voyage with VOYAGE_API_KEY, "
             "or EMBEDDINGS_PROVIDER=local with a local model. Hybrid skipped; no scores reported.")
    try:
        settings = load_settings().embeddings
    except ConfigurationError as error:
        out(f"Hybrid skipped: configuration error: {error}")
        return None
    if settings.provider == "none":
        out(needs)
        return None
    try:
        from gateway.embeddings import create_embedder  # Lazy: optional provider dependencies.
    except ImportError as error:
        out(f"Hybrid skipped: gateway.embeddings is not available ({error}).")
        return None
    embedder = create_embedder(settings)
    if embedder is None:
        out(needs)
        return None
    return embedder, settings


def main(argv: Sequence[str] | None = None, out: Callable[[str], None] = print) -> dict[str, Any]:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mode", choices=("keyword", "hybrid", "both"), default="both")
    parser.add_argument("--split", choices=SPLITS, default="all")
    parser.add_argument("--json", dest="json_path", help="write metrics and per-query results to this file")
    parser.add_argument("--sweep", action="store_true",
                        help="hybrid only: tune semantic_weight, min_score and margin on the tune split")
    parser.add_argument("--show-failures", action="store_true")
    parser.add_argument("--fixture", default=str(FIXTURE))
    args = parser.parse_args(argv)

    fixture = load_fixture(args.fixture)
    report: dict[str, Any] = {"notice": SCOPE_NOTICE, "split": args.split, "modes": {}}
    out(SCOPE_NOTICE)
    out(f"Fixture: {len(fixture['households'])} households, "
        f"{sum(len(h['notes']) for h in fixture['households'].values())} notes, "
        f"{len(select(fixture['queries'], args.split))} queries in split '{args.split}'.\n")

    if args.mode in ("keyword", "both"):
        results = run(fixture, settings=EmbeddingSettings(), split=args.split)
        summary = summarize(results)
        out(format_summary("== keyword (current behaviour; choose() uses find_notes, no vectors) ==", summary))
        if args.show_failures:
            out(format_failures(results))
        out("")
        report["modes"]["keyword"] = {"summary": summary, "results": [r.__dict__ for r in results]}

    if args.mode in ("hybrid", "both"):
        configured = _hybrid_embedder(out)
        if configured is not None:
            embedder, settings = configured
            try:
                vectors = embed_fixture(fixture, embedder)
                if vectors is None:
                    out("Hybrid skipped: the embedding provider returned no document vectors.")
                else:
                    model = getattr(embedder, "model_id", settings.model_id)
                    results = run(fixture, settings=settings, vectors=vectors, split=args.split)
                    summary = summarize(results)
                    out(format_summary(
                        f"== hybrid ({model}; weight={settings.semantic_weight}, min_score={settings.min_score}, "
                        f"margin={settings.margin}) ==", summary))
                    if args.show_failures:
                        out(format_failures(results))
                    out("")
                    entry: dict[str, Any] = {"model": model, "summary": summary,
                                             "results": [r.__dict__ for r in results]}
                    if args.sweep:
                        tuned = sweep(fixture, vectors, settings)
                        s = tuned["settings"]
                        out(f"Sweep (tune split only, objective {tuned['objective']}): best "
                            f"weight={s['semantic_weight']}, min_score={s['min_score']}, margin={s['margin']}; "
                            f"tune decision={_fmt(tuned['tune']['decision_accuracy']).strip()}, "
                            f"false-confident={_fmt(tuned['tune']['false_confident_rate']).strip()}")
                        out(format_summary("== hybrid, swept settings, held-out split ==", tuned["held_out"]))
                        out("")
                        entry["sweep"] = tuned
                    report["modes"]["hybrid"] = entry
            finally:
                close = getattr(embedder, "close", None)
                if callable(close):
                    close()
    elif args.sweep:
        out("--sweep applies to hybrid mode only.")

    if args.json_path:
        with open(args.json_path, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2, default=list)
        out(f"Wrote {args.json_path}")
    return report


if __name__ == "__main__":
    main(sys.argv[1:])
