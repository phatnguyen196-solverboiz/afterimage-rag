"""Run the Afterimage CLI with python -m afterimage."""

import argparse
import json

from .engine import Question, full_replay, load_demo, revise, run_scenario


def dump(result: dict) -> None:
    print(json.dumps(result, indent=2, ensure_ascii=True))


def main() -> int:
    fixture, sections, questions = load_demo()
    parser = argparse.ArgumentParser(description="Inspect and replay evidence-backed answers.")
    sub = parser.add_subparsers(dest="command", required=True)
    ask = sub.add_parser("ask", help="Search the fictional ferry handbook.")
    ask.add_argument("question")
    ask.add_argument("--scenario", choices=fixture["scenarios"])
    replay = sub.add_parser("replay", help="Compare targeted replay with full replay.")
    replay.add_argument("scenario", choices=fixture["scenarios"])
    replay.add_argument("--json", action="store_true")
    benchmark = sub.add_parser("benchmark", help="Check all labeled scenarios.")
    benchmark.add_argument("--json", action="store_true")
    serve = sub.add_parser("serve", help="Open the local browser demo.")
    serve.add_argument("--port", default=8765, type=int)
    args = parser.parse_args()

    if args.command == "serve":
        from .server import serve_demo

        serve_demo(args.port, fixture, sections, questions)
        return 0

    if args.command == "ask":
        if args.scenario:
            sections = revise(sections, fixture["scenarios"][args.scenario])
        answer = full_replay([Question("adhoc", args.question)], sections, fixture["top_k"]).answers["adhoc"]
        payload = answer.public()
        if answer.citation:
            payload["source"] = sections[answer.citation.id].public()
        dump(payload)
        return 0

    if args.command == "replay":
        report = run_scenario(fixture, args.scenario, sections, questions)
        if args.json:
            dump(report)
        else:
            print(report["title"])
            for check in report["checks"]:
                if check["replay_reason"]:
                    print(f'  {check["question"]}  [{check["replay_reason"]}]')
                    print(f'    Before: {check["before"]["text"]}')
                    print(f'    After:  {check["after"]["text"]}')
            print_row(report["id"], report["metrics"])
        return int(not passed(report["metrics"]))

    metrics = {
        scenario: run_scenario(fixture, scenario, sections, questions)["metrics"]
        for scenario in fixture["scenarios"]
    }
    if args.json:
        dump(metrics)
    else:
        print(f'{"Scenario":22} {"Full parity":>11} {"Gold labels":>11} {"Impact":>8} {"Scores":>10} {"Renders":>9}')
        for scenario, result in metrics.items():
            print_row(scenario, result)
        total = sum(row["queries"] for row in metrics.values())
        parity = sum(row["oracle_matches"] for row in metrics.values())
        scores_targeted = sum(row["targeted"]["scores"] for row in metrics.values())
        scores_full = sum(row["full"]["scores"] for row in metrics.values())
        renders_targeted = sum(row["targeted"]["renders"] for row in metrics.values())
        renders_full = sum(row["full"]["renders"] for row in metrics.values())
        print(f"Parity: {parity}/{total} | Scores: {scores_targeted}/{scores_full} | Renders: {renders_targeted}/{renders_full}")
    return int(not all(passed(result) for result in metrics.values()))


def passed(metrics: dict) -> bool:
    count = metrics["queries"]
    return metrics["oracle_matches"] == count and metrics["expected_matches"] == count and metrics["impact_matches"]


def print_row(scenario: str, result: dict) -> None:
    count = result["queries"]
    parity = f'{result["oracle_matches"]}/{count}'
    labels = f'{result["expected_matches"]}/{count}'
    impact = "pass" if result["impact_matches"] else "fail"
    scores = f'{result["targeted"]["scores"]}/{result["full"]["scores"]}'
    renders = f'{result["targeted"]["renders"]}/{result["full"]["renders"]}'
    print(f"{scenario:22} {parity:>11} {labels:>11} {impact:>8} {scores:>10} {renders:>9}")


if __name__ == "__main__":
    raise SystemExit(main())
