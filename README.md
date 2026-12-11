# Afterimage RAG

Afterimage shows which saved answers and citations need to change after a handbook revision. Its replay engine checks both previously retrieved sections and new sections that could outrank them. The local dashboard shows the source patch, old and new answer evidence, and the work saved relative to a full replay.

![Afterimage showing a source revision, replay counts, and before-and-after citations](docs/demo.png)

## Run the demo

Use Python 3.10+ from the repository root. The standard library is sufficient.

```bash
python -m afterimage serve
```

Open [the local dashboard](http://127.0.0.1:8765). Start with **Fog threshold revision**. The morning answer changes from 800 to 500 metres. The night answer keeps its text but its second retrieved section acquires a new revision. Select **New night bulletin** to see a previously uncited section enter the retrieval window, or **Unrelated handbook edit** to see every answer reused.

```bash
python -m afterimage ask "What is the morning fog departure limit?"
python -m afterimage ask "What is the morning fog departure limit?" --scenario fog-revision
python -m afterimage replay night-bulletin
python -m afterimage benchmark
python -m unittest discover -s tests -v
```

The benchmark and replay commands accept `--json`. Benchmark exits with status 1 if replay parity, fixture evidence labels, or the expected replay set fails.

## How replay works

1. The sample corpus contains small, authored sections from a fictional ferry handbook. Each section revision is the SHA-256 of its canonical ID, title, and excerpt.
2. A question scores each candidate independently. Shared title tokens count four points and shared excerpt tokens count one. A passage needs at least two different matching tokens. Ranking uses descending score and ascending section ID, so ties are stable. The default reader returns the top passage's exact excerpt, or abstains when no passage qualifies.
3. The answer snapshot stores the ordered top two hits, their hashes, and the actual answer citation. Replay validates the snapshot against the prior corpus, question set, and rank cutoff.
4. Replay scores each inserted or revised section once, then merges those scores with unchanged hits from the snapshot. If the merged top-k reaches the old cutoff, previously uncached sections cannot enter. If the cutoff drops or the ranking runs short, replay scores the unchanged sections it had discarded. When the old ranking was already short, there are no discarded matches to recover. An unchanged ranking reuses the saved answer and its lineage.

With independent scores, the old kth item bounds the rank of every unchanged, previously uncached match. The full replay oracle checks the answer text, the selected citation, and the ordered retrieval scores and hashes for every query. The labeled fixture separately checks expected citation IDs, excerpts, abstentions, and the set of queries that should replay.

## Benchmark

| Scenario | Targeted / full renders | Targeted / full passage scores | Exact full-replay matches |
| --- | ---: | ---: | ---: |
| Fog threshold revision | 2 / 14 | 14 / 252 | 14 / 14 |
| New night bulletin | 2 / 14 | 14 / 266 | 14 / 14 |
| Medical bulletin withdrawn | 1 / 14 | 0 / 238 | 14 / 14 |
| Equal score, different source | 1 / 14 | 14 / 266 | 14 / 14 |
| First source for an open question | 1 / 14 | 14 / 266 | 14 / 14 |
| Unrelated handbook edit | 0 / 14 | 14 / 252 | 14 / 14 |
| **Total** | **7 / 84** | **70 / 1,540** | **84 / 84** |

All 84 before/after pairs also satisfy their labeled evidence checks, and the expected replay set matches across all six scenarios. The benchmark counts scoring and rendering operations from an existing snapshot. Targeted replay performed 95.5% fewer score evaluations and 91.7% fewer renders than full replay on this fixture.

## Scope

This prototype uses text extraction as its answer reader, a small synthetic English corpus, and in-memory snapshots. Lexical overlap is a coarse relevance signal. Corpus-dependent scoring, such as dynamic IDF, can shift the ranks of unchanged rows and needs a different invalidation rule. The saved-question workload is fixed per snapshot.

## Research

- The replay design applies the incremental view maintenance question to saved retrieval results. [Budiu et al., *DBSP: Automatic Incremental View Maintenance for Rich Query Languages*](https://arxiv.org/abs/2203.16684)
- The benchmark tracks evidence separately from answer strings, following the distinction between correctness and citation quality. [Gao et al., *Enabling Large Language Models to Generate Text with Citations*](https://aclanthology.org/2023.emnlp-main.398/)
