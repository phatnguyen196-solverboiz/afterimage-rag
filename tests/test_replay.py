import random
import unittest

from afterimage.engine import (
    Question,
    Section,
    full_replay,
    index,
    load_demo,
    run_scenario,
    targeted_replay,
)


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.questions = [Question("q", "When does the dock gate close?")]

    def verify(self, before, after, k=1):
        old = full_replay(self.questions, before, k)
        targeted = targeted_replay(self.questions, before, after, old, k)
        rebuilt = full_replay(self.questions, after, k)
        self.assertEqual(targeted.answers, rebuilt.answers)
        return old, targeted

    def test_gold_citations_and_impact_across_scenarios(self):
        fixture, before, questions = load_demo()
        for scenario in fixture["scenarios"]:
            with self.subTest(scenario=scenario):
                metrics = run_scenario(fixture, scenario, before, questions)["metrics"]
                self.assertEqual(metrics["queries"], metrics["oracle_matches"])
                self.assertEqual(metrics["queries"], metrics["expected_matches"])
                self.assertTrue(metrics["impact_matches"])
                self.assertLess(metrics["targeted"]["renders"], metrics["full"]["renders"])

    def test_selected_deletion_backfills_an_uncached_match(self):
        before = index([
            Section("a", "Dock gate", "Dock gate closes before sunset."),
            Section("b", "Gate operator", "The dock gate closes before rain."),
        ])
        old, new = self.verify(before, {"b": before["b"]})
        self.assertEqual("a", old.answers["q"].citation.id)
        self.assertEqual("b", new.answers["q"].citation.id)

    def test_entrant_with_a_winning_tie_invalidates_retrieval(self):
        before = index([Section("z", "Dock gate", "The dock gate closes at noon.")])
        after = before | index([Section("a", "Dock gate", "The dock gate closes at sunset.")])
        _, new = self.verify(before, after)
        self.assertEqual("a", new.answers["q"].citation.id)
        self.assertIn("New contender", new.reasons["q"])

    def test_multiple_edits_merge_with_cached_hits_without_rescoring_stable_rows(self):
        before = index([
            Section("b", "Dock gate", "The dock gate closes at noon."),
            Section("c", "Gate operator", "The dock gate closes at sunset."),
            Section("d", "Dock bulletin", "The dock gate is open today."),
        ])
        after = before | index([
            Section("a", "Dock gate", "The dock gate closes at dusk."),
            Section("b", "Dock gate", "The dock gate closes at midnight."),
        ])
        _, new = self.verify(before, after, k=2)
        self.assertEqual([match.id for match in new.answers["q"].retrieved], ["a", "b"])
        self.assertEqual(new.work.scores, 2)

    def test_falling_below_old_cutoff_backfills_without_scoring_edits_twice(self):
        before = index([
            Section("a", "Dock gate", "The dock gate closes at noon."),
            Section("b", "Gate operator", "The dock gate closes at sunset."),
            Section("c", "Dock bulletin", "The dock gate is open today."),
        ])
        after = before | index([Section("a", "Staff", "Updates posted on the dock gate.")])
        _, new = self.verify(before, after)
        self.assertEqual(new.answers["q"].citation.id, "b")
        self.assertEqual(new.work.scores, 3)

    def test_entrant_with_a_losing_tie_reuses_snapshot(self):
        before = index([Section("a", "Dock gate", "The dock gate closes at noon.")])
        after = before | index([Section("z", "Dock gate", "The dock gate closes at sunset.")])
        old, new = self.verify(before, after)
        self.assertEqual({}, new.reasons)
        self.assertEqual(0, new.work.renders)
        self.assertIs(old.answers["q"], new.answers["q"])

    def test_title_edit_changes_citation_revision_even_when_excerpt_is_identical(self):
        before = index([Section("a", "Dock gate revision", "The dock gate closes at noon.")])
        after = index([Section("a", "Dock gate notice", before["a"].excerpt)])
        old, new = self.verify(before, after)
        self.assertEqual(old.answers["q"].text, new.answers["q"].text)
        self.assertNotEqual(old.answers["q"].citation.revision, new.answers["q"].citation.revision)
        self.assertEqual(64, len(new.answers["q"].citation.revision))
        self.assertEqual(after["a"].revision, Section("a", after["a"].title, after["a"].excerpt).revision)

    def test_rejects_snapshot_for_other_queries_corpus_or_k(self):
        before = index([Section("a", "Dock gate", "The dock gate closes at noon.")])
        old = full_replay(self.questions, before, 1)
        with self.assertRaisesRegex(ValueError, "different"):
            targeted_replay([Question("q", "Where is the cafe?")], before, before, old, 1)
        with self.assertRaisesRegex(ValueError, "different"):
            targeted_replay(self.questions, {}, before, old, 1)
        with self.assertRaisesRegex(ValueError, "different"):
            targeted_replay(self.questions, before, before, old, 2)

    def test_zero_change_does_not_score_or_render(self):
        before = index([Section("a", "Dock gate", "The dock gate closes at noon.")])
        _, new = self.verify(before, before.copy())
        self.assertEqual(0, new.work.scores)
        self.assertEqual(0, new.work.renders)

    def test_seeded_mutation_sequences_match_full_replay(self):
        rng = random.Random(813)
        vocab = ["dock", "gate", "noon", "bridge", "crew", "ice", "rose", "cafe"]
        questions = [Question(str(i), " ".join(rng.sample(vocab, 4))) for i in range(12)]

        def section(key):
            return Section(str(key), " ".join(rng.sample(vocab, 3)), " ".join(rng.sample(vocab, 5)))

        for k in [1, 2, 5]:
            before = index(section(key) for key in range(10))
            snapshot = full_replay(questions, before, k)
            for _ in range(35):
                after = before.copy()
                for key in rng.sample(range(12), 4):
                    if rng.choice([True, False]):
                        after[str(key)] = section(key)
                    else:
                        after.pop(str(key), None)
                snapshot = targeted_replay(questions, before, after, snapshot, k)
                self.assertEqual(full_replay(questions, after, k).answers, snapshot.answers)
                before = after


if __name__ == "__main__":
    unittest.main()
