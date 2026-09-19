#!/usr/bin/env python3
"""Word alignment over the accumulated translation corpus, via IBM Model 1.

This is the actual statistical algorithm classic phrase-based machine
translation (pre-neural, pre-2016) was built on -- Brown et al., 1993,
"The Mathematics of Statistical Machine Translation". It's well-established,
not something improvised for this project: given many (source, target)
sentence pairs, it learns which words in each language tend to correspond
to each other, using expectation-maximization.

Run it manually, or on a schedule (cron / a scheduled Docker exec) as your
corpus grows:

    python scripts/align_corpus.py --source-lang ko --target-lang en

Output is a JSON lexicon: for each source word, its most likely target
translations with a learned probability. This is useful on its own (a
reference for consistent terminology, a consistency-checking tool) even
before any future model-training ambition -- and it needs volume to mean
anything. With only
a handful of sentence pairs the numbers are noise; expect this to become
genuinely informative somewhere in the low thousands of pairs for a given
language pair + context bucket. Below that, treat the output as a preview
of the mechanism, not a usable lexicon yet.

IBM Model 1, briefly:
  Given many sentence pairs (E, F), learn t(f | e) -- the probability that
  target word f is the translation of source word e -- by iterating:
    E-step: for each sentence pair, split the "credit" for producing each
            target word among all source words in that sentence,
            proportional to their current t(f|e).
    M-step: recompute each t(f|e) as its accumulated credit over the whole
            corpus, normalized.
  Repeated for a fixed number of iterations, this provably converges to a
  local optimum of the alignment likelihood. A NULL token is included on
  the source side so target words with no real source counterpart (common
  with function words that don't translate 1:1) have somewhere to attach.
"""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from functions.storage import iter_records  # noqa: E402
from functions.tokenize import tokenize, split_sentences  # noqa: E402

NULL_TOKEN = "\u2205"  # ∅, placeholder source "word" for unaligned target words


def load_corpus(source_lang: str, target_lang: str, context: str | None) -> list[tuple[list[str], list[str]]]:
    """Read matching records from the stored log, split into sentence pairs
    where possible, and tokenize both sides.

    A stored record's source_text and translated_text are each split into
    sentences (functions/tokenize.py's split_sentences). When both sides
    produce the SAME number of sentences, they're zipped positionally --
    sentence 1 of the source paired with sentence 1 of the translation, and
    so on -- giving IBM Model 1 tighter, less noisy pairs than one giant
    paragraph-as-a-sentence would.

    When the counts DON'T match -- a translator merged two sentences into
    one, split one into two, or anything else that breaks a clean 1:1
    correspondence -- this falls back to using the WHOLE text as a single
    pair, rather than guessing a positional alignment that could easily be
    wrong (sentence 3 on one side lining up with sentence 4 on the other
    after a merge earlier in the text, for instance). A wrong guess here
    would feed the EM algorithm confidently incorrect co-occurrence data,
    which is worse than the coarser but honest whole-text fallback.
    """
    pairs = []
    for record in iter_records():
        if record.get("source_lang") != source_lang:
            continue
        if record.get("target_lang") != target_lang:
            continue
        if context and record.get("context") != context:
            continue

        source_text = record.get("source_text", "")
        target_text = record.get("translated_text", "")

        source_sentences = split_sentences(source_text)
        target_sentences = split_sentences(target_text)

        if source_sentences and len(source_sentences) == len(target_sentences):
            sentence_pairs = list(zip(source_sentences, target_sentences))
        else:
            sentence_pairs = [(source_text, target_text)]

        for s_text, t_text in sentence_pairs:
            source_tokens = tokenize(s_text, source_lang)
            target_tokens = tokenize(t_text, target_lang)
            if source_tokens and target_tokens:
                pairs.append(([NULL_TOKEN, *source_tokens], target_tokens))

    return pairs


def train_ibm_model1(
    corpus: list[tuple[list[str], list[str]]],
    iterations: int = 15,
) -> dict[str, dict[str, float]]:
    """Returns t[e][f] = P(target word f | source word e)."""
    # Initialize uniformly over each source word's observed target vocabulary.
    translation_prob: dict[str, dict[str, float]] = defaultdict(dict)
    vocab_per_source: dict[str, set] = defaultdict(set)

    for source_tokens, target_tokens in corpus:
        for e in source_tokens:
            vocab_per_source[e].update(target_tokens)

    for e, targets in vocab_per_source.items():
        uniform = 1.0 / len(targets)
        for f in targets:
            translation_prob[e][f] = uniform

    for iteration in range(iterations):
        count = defaultdict(lambda: defaultdict(float))
        total_for_source = defaultdict(float)

        for source_tokens, target_tokens in corpus:
            for f in target_tokens:
                denom = sum(translation_prob[e].get(f, 0.0) for e in source_tokens)
                if denom == 0:
                    continue
                for e in source_tokens:
                    tef = translation_prob[e].get(f, 0.0)
                    if tef == 0:
                        continue
                    delta = tef / denom
                    count[e][f] += delta
                    total_for_source[e] += delta

        for e, f_counts in count.items():
            total = total_for_source[e]
            if total == 0:
                continue
            for f, c in f_counts.items():
                translation_prob[e][f] = c / total

        print(f"  iteration {iteration + 1}/{iterations} done", file=sys.stderr)

    return translation_prob


def build_lexicon(
    translation_prob: dict[str, dict[str, float]],
    top_n: int = 5,
    min_prob: float = 0.05,
) -> dict[str, list[dict]]:
    """Collapse the full probability table into a readable top-N lexicon."""
    lexicon = {}
    for source_word, targets in translation_prob.items():
        if source_word == NULL_TOKEN:
            continue
        ranked = sorted(targets.items(), key=lambda kv: kv[1], reverse=True)
        entries = [
            {"word": target_word, "probability": round(prob, 4)}
            for target_word, prob in ranked
            if prob >= min_prob
        ][:top_n]
        if entries:
            lexicon[source_word] = entries
    return lexicon


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source-lang", required=True, help="e.g. ko")
    parser.add_argument("--target-lang", required=True, help="e.g. en")
    parser.add_argument("--context", default=None, help="Restrict to one setting, e.g. Restaurant")
    parser.add_argument("--iterations", type=int, default=15)
    parser.add_argument("--top-n", type=int, default=5)
    parser.add_argument("--min-prob", type=float, default=0.05)
    parser.add_argument("--out", default=None, help="Output path (default: stdout)")
    args = parser.parse_args()

    corpus = load_corpus(args.source_lang, args.target_lang, args.context)
    print(f"Loaded {len(corpus)} sentence pairs for {args.source_lang}->{args.target_lang}"
          + (f" [{args.context}]" if args.context else ""), file=sys.stderr)

    if len(corpus) < 50:
        print(
            "WARNING: fewer than 50 sentence pairs. IBM Model 1 needs volume to learn "
            "meaningful correspondences -- treat this output as a mechanism preview, "
            "not a usable lexicon yet.",
            file=sys.stderr,
        )

    if not corpus:
        print("No data to align. Exiting.", file=sys.stderr)
        return

    translation_prob = train_ibm_model1(corpus, iterations=args.iterations)
    lexicon = build_lexicon(translation_prob, top_n=args.top_n, min_prob=args.min_prob)

    output = json.dumps(lexicon, ensure_ascii=False, indent=2)

    if args.out:
        Path(args.out).write_text(output, encoding="utf-8")
        print(f"Wrote lexicon to {args.out}", file=sys.stderr)
    else:
        print(output)


if __name__ == "__main__":
    main()
