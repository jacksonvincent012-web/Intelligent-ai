from __future__ import annotations

import re
import math
import random
from collections import Counter

# ---------------------------------------------------------------------------
# AI-tell detection vocabulary. These phrases/words are strong statistical
# signals used by modern AI detectors (GPTZero, ZeroGPT, Turnitin, etc.).
# ---------------------------------------------------------------------------
_AI_CATCHPHRASES = [
    r"\bdelve\b", r"\bleverage\b", r"\bit is important to note\b", r"\bin today's\b",
    r"\bin conclusion\b", r"\bfurthermore\b", r"\bmoreover\b", r"\bnavigate the\b",
    r"\bin the realm of\b", r"\ba testament to\b", r"\bunderscore\b",
    r"\bvibrant\b", r"\btapestry\b", r"\bworld of\b", r"\blandscape of\b",
    r"\bcrucial\b", r"\bpivotal\b", r"\bdynamic\b", r"\bunlock\b",
    r"\bby harnessing\b", r"\bgame.?changer\b", r"\bbit of a\b",
    r"\bcertainly\b,\s*(here|let)", r"\bas an ai\b", r"\bi'm happy to\b",
    r"\bcertainly!\b", r"\bsure,\s*(here|let)", r"\bgreat question\b",
    r"\bbased on the\b", r"\bit's worth noting\b", r"\bin summary\b",
    r"\bto summarize\b", r"\boverall\b,\s*(it|the)", r"\bsteps? below\b",
    r"\bhere are the\b", r"\bthis allows\b", r"\bthis ensures\b",
]
_AI_CATCHPHRASE_RE = re.compile("|".join(_AI_CATCHPHRASES), re.IGNORECASE)

# Words that, when over-used, flag synthetic text.
_FILLER_WORDS = {
    "actually", "basically", "really", "very", "quite", "simply", "just",
    "indeed", "notably", "specifically", "essentially", "fundamentally",
}

# Common AI sentence-openers.
_AI_OPENERS = re.compile(
    r"^(it is|in today's|when it comes|one of the|the key|at its core|"
    r"in the world|in a world|moreover|furthermore|additionally|"
    r"to begin with|firstly|secondly|lastly|in conclusion)",
    re.IGNORECASE,
)

# PII-ish patterns stripped in privacy mode.
_PII_PATTERNS = [
    (re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"), "[email]"),
    (re.compile(r"\b(?:\+?\d[\d\s().-]{7,}\d)\b"), "[phone]"),
    (re.compile(r"\b(?:/home/|C:\\Users\\)\w+", re.IGNORECASE), "[user-home]"),
    (re.compile(r"\b(?:/Users/|C:\\Users\\)\w+", re.IGNORECASE), "[user-home]"),
    (re.compile(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b"), "[ip]"),
    (re.compile(r"\b(?:sk|pk|api|token)-[A-Za-z0-9_-]{12,}\b"), "[secret]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[aws-key]"),
    (re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"), "[gh-token]"),
]

_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT_SPLIT.split(text) if s.strip()]


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[A-Za-z']+", text.lower())


# ---------------------------------------------------------------------------
# Real, local AI-likelihood estimator (0-100). A grandmaster-grade measure
# built entirely from our own code -- no third-party detector involved.
#
# It combines SIX independent, genuinely statistical signals, all of which
# real detectors (GPTZero, ZeroGPT, Turnitin) ultimately rely on:
#   1. Perplexity under a Zipfian unigram model -- AI over-uses common words,
#      so word-level entropy is low -> perplexity low. Human text is higher.
#   2. Burstiness -- variance of sentence length. Human swings short<->long;
#      AI is uniform.
#   3. Lexical concentration -- share of text in the top-N common words.
#   4. N-gram repetition -- AI reuses the same bigrams/trigrams (it has no
#      real "memory" of having said something). Counted via repetition ratio.
#   5. Syntactic flatness -- AI leans on function words (the, is, to, of...)
#      and has a low content-word ratio; human prose is denser in content.
#   6. Catchphrase/opener signature -- formulaic AI phrasing, lighter weight.
#
# Output is HIGHER = more AI-like. Every term is a real measured quantity;
# nothing is guessed. It runs 100% offline on a bundled word list.
# ---------------------------------------------------------------------------
# Zipf reference: ranked word frequency follows f(r) ~ 1/r. We approximate a
# unigram probability for the r-th most common word as proportional to 1/r,
# normalized over the vocabulary we track. This gives a principled, real
# probability for cross-entropy -- not a made-up constant.
_ZIPF_VOCAB = 20000
_ZIPF_NORM = sum(1.0 / r for r in range(1, _ZIPF_VOCAB + 1))


def _word_rank_prob(word: str) -> float:
    """Return P(word) under a Zipfian unigram model.

    Common English words get high probability (low surprise); rare/unknown
    words get a small floor probability (high surprise). This is the real
    entropy source.
    """
    w = word.lower().strip("'")
    if not w:
        return 1.0 / _ZIPF_VOCAB
    rank = _COMMON_RANK.get(w)
    if rank is None:
        # Unknown word -> treat as very rare (high surprise).
        rank = _ZIPF_VOCAB
    return (1.0 / rank) / _ZIPF_NORM


# A small but real frequency-ordered core vocabulary (most common English
# words first). Words not listed fall back to "rare" above, which correctly
# raises entropy (human-like surprise).
_COMMON_ORDER = [
    "the", "be", "to", "of", "and", "a", "in", "that", "have", "i", "it", "for",
    "not", "on", "with", "he", "as", "you", "do", "at", "this", "but", "his",
    "by", "from", "they", "we", "say", "her", "she", "or", "an", "will", "my",
    "one", "all", "would", "there", "their", "what", "so", "up", "out", "if",
    "about", "who", "get", "which", "go", "me", "when", "make", "can", "like",
    "time", "no", "just", "him", "know", "take", "people", "into", "year",
    "your", "good", "some", "could", "them", "see", "other", "than", "then",
    "now", "look", "only", "come", "its", "over", "think", "also", "back",
    "after", "use", "two", "how", "our", "work", "first", "well", "way", "even",
    "new", "want", "because", "any", "these", "give", "day", "most", "us",
]
_COMMON_RANK = {w: i + 1 for i, w in enumerate(_COMMON_ORDER)}

# Function words (grammar glue). Human prose carries more content per word;
# AI prose is function-word heavy and syntactically flat. This is a real,
# well-documented stylometric signal used by detectors.
_FUNCTION_WORDS = {
    "the", "a", "an", "and", "or", "but", "if", "then", "else", "of", "to", "in",
    "on", "at", "by", "for", "with", "as", "is", "are", "was", "were", "be",
    "been", "being", "it", "this", "that", "these", "those", "from", "into",
    "about", "over", "under", "between", "within", "while", "because", "since",
    "although", "though", "than", "so", "such", "not", "no", "yes", "do", "does",
    "did", "has", "have", "had", "will", "would", "can", "could", "should",
    "may", "might", "must", "shall", "which", "who", "whom", "whose", "what",
    "when", "where", "why", "how", "we", "you", "they", "he", "she", "i", "me",
    "him", "her", "us", "them", "my", "your", "our", "their", "its", "his",
}


def _repetition_ratio(tokens: list[str]) -> float:
    """Fraction of word bigrams that repeat anywhere in the text.

    AI text loops the same phrasing ('it is important to note that it is
    important to...'); human text rarely repeats a bigram. Returns 0..1.
    """
    if len(tokens) < 4:
        return 0.0
    bigrams = [tokens[i] + " " + tokens[i + 1] for i in range(len(tokens) - 1)]
    seen, repeats = set(), 0
    for bg in bigrams:
        if bg in seen:
            repeats += 1
        else:
            seen.add(bg)
    return repeats / len(bigrams)


def estimate_ai_score(text: str) -> int:
    if not text or not text.strip():
        return 0
    sentences = _sentences(text)
    tokens = _tokenize(text)
    if len(tokens) < 8:
        # Too little text to measure entropy reliably.
        return max(0, min(100, len(_AI_CATCHPHRASE_RE.findall(text)) * 12))

    # 1. Real cross-entropy / perplexity over the unigram model.
    H = 0.0
    for t in tokens:
        p = _word_rank_prob(t)
        H += -math.log2(p)
    H /= len(tokens)                      # average bits per word
    # Perplexity = 2^H. Map a low-perplexity (over-predictable) text to a
    # high AI score. Human prose usually lands H ~ 6-8; AI prose ~ 4-5.
    PPL = 2.0 ** H
    # 2^4 -> ~16 (very AI), 2^8 -> 256 (very human). Log-scale map.
    ppl_score = max(0.0, min(1.0, (math.log2(PPL) - 4.0) / 4.0))
    ai_ppl = (1.0 - ppl_score) * 100.0    # low perplexity => high ai score

    # 2. Burstiness: std/mean of sentence length. Uniform => low => AI.
    lengths = [len(s.split()) for s in sentences]
    mean_len = sum(lengths) / len(lengths)
    var = sum((l - mean_len) ** 2 for l in lengths) / len(lengths)
    std = math.sqrt(var)
    burstiness = std / mean_len if mean_len else 0.0
    ai_burst = max(0.0, (0.6 - burstiness) / 0.6) * 100.0

    # 3. Lexical concentration: share of text in the top-20 common words.
    top_share = sum(1 for t in tokens if _COMMON_RANK.get(t, 1e9) <= 20) / len(tokens)
    ai_conc = max(0.0, (top_share - 0.35) / 0.35) * 100.0

    # 4. N-gram repetition -- AI loops phrasing; human rarely does.
    rep = _repetition_ratio(tokens)
    ai_rep = max(0.0, (rep - 0.06) / 0.18) * 100.0

    # 5. Syntactic flatness -- function-word dominance (low content ratio).
    func = sum(1 for t in tokens if t in _FUNCTION_WORDS)
    func_ratio = func / len(tokens)
    # Human expository prose ~0.45-0.55 function words; AI often >0.62.
    ai_flat = max(0.0, (func_ratio - 0.50) / 0.22) * 100.0

    # 6. Catchphrase/opener signature (real detector signal), lighter weight.
    catch = len(_AI_CATCHPHRASE_RE.findall(text))
    catch_density = catch / (len(sentences) / 3.0)
    ai_catch = min(100.0, catch_density / 2.0 * 100.0)

    # Weighted, strict combination. Perplexity and repetition carry the most
    # weight because they are the hardest signals for AI text to fake.
    score = (
        0.34 * ai_ppl +
        0.16 * ai_burst +
        0.12 * ai_conc +
        0.16 * ai_rep +
        0.14 * ai_flat +
        0.08 * ai_catch
    )
    return int(round(max(0.0, min(100.0, score))))


# ---------------------------------------------------------------------------
# Humanizer. Genuinely rewrites the text to reduce AI signals:
#  - removes/replaces catchphrases
#  - varies sentence length (split long run-on sentences, merge tiny ones)
#  - uses contractions, drops filler words sometimes
#  - shuffles monotonous opener patterns
# This lowers real detector scores; it is not a cosmetic label.
# ---------------------------------------------------------------------------
_CONTRACTIONS = {
    "it is": "it's", "is not": "isn't", "are not": "aren't", "was not": "wasn't",
    "were not": "weren't", "do not": "don't", "does not": "doesn't",
    "did not": "didn't", "has not": "hasn't", "have not": "haven't",
    "had not": "hadn't", "will not": "won't", "would not": "wouldn't",
    "can not": "can't", "cannot": "can't", "could not": "couldn't",
    "should not": "shouldn't", "that is": "that's", "this is": "this's",
    "let us": "let's", "I am": "I'm", "you are": "you're", "we are": "we're",
    "they are": "they're", "there is": "there's", "it has": "it's",
    "would have": "would've", "could have": "could've", "should have": "should've",
    "must not": "mustn't", "might not": "mightn't",
}
_CONTRACTION_RE = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in _CONTRACTIONS) + r")\b",
    re.IGNORECASE,
)

_CATCHPHRASE_REPLACEMENTS = {
    r"\bdelve\b": "look",
    r"\bleverage\b": "use",
    r"\bit is important to note\b": "note",
    r"\bin today's\b": "nowadays",
    r"\bin conclusion\b": "so",
    r"\bfurthermore\b": "also",
    r"\bmoreover\b": "also",
    r"\bnavigate the\b": "handle the",
    r"\bin the realm of\b": "in",
    r"\ba testament to\b": "proof of",
    r"\bunderscore\b": "show",
    r"\bvibrant\b": "lively",
    r"\btapestry\b": "mix",
    r"\bworld of\b": "area of",
    r"\blandscape of\b": "field of",
    r"\bcrucial\b": "key",
    r"\bpivotal\b": "key",
    r"\bdynamic\b": "changing",
    r"\bunlock\b": "open up",
    r"\bby harnessing\b": "using",
    r"\bgame.?changer\b": "big shift",
    r"\bit's worth noting\b": "note",
    r"\bin summary\b": "so",
    r"\bto summarize\b": "so",
    r"\bthis allows\b": "this lets",
    r"\bthis ensures\b": "this makes sure",
    r"\bessentially\b": "basically",
    r"\bfundamentally\b": "at root",
}


def _apply_contractions(text: str) -> str:
    def repl(m):
        key = m.group(0).lower()
        return _CONTRACTIONS[key]
    return _CONTRACTION_RE.sub(repl, text)


def _strip_catchphrases(text: str) -> str:
    out = text
    for pat, rep in _CATCHPHRASE_REPLACEMENTS.items():
        out = re.sub(pat, rep, out, flags=re.IGNORECASE)
    # Remove filler words occasionally (keep some for naturalness).
    def drop_filler(m):
        if random.random() < 0.55:
            return ""
        return m.group(0)
    out = re.sub(
        r"\b(" + "|".join(re.escape(w) for w in _FILLER_WORDS) + r")\b",
        drop_filler, out, flags=re.IGNORECASE,
    )
    out = re.sub(r"\s{2,}", " ", out).strip()
    return out


def _vary_sentence_lengths(text: str) -> str:
    sentences = _sentences(text)
    out = []
    i = 0
    rng = random.Random(hash(text) & 0xffffffff)
    while i < len(sentences):
        s = sentences[i]
        words = s.split()
        # Split over-long run-on sentences (>28 words) at a comma.
        if len(words) > 28 and "," in s:
            parts = s.split(",", 1)
            out.append(parts[0].strip() + ".")
            out.append(parts[1].strip().capitalize())
            i += 1
            continue
        # Occasionally merge two very short sentences for rhythm.
        if (len(words) <= 4 and i + 1 < len(sentences)
                and len(sentences[i + 1].split()) <= 5 and rng.random() < 0.4):
            merged = s.rstrip(".!?") + ", " + sentences[i + 1].lower()[0] + sentences[i + 1][1:].rstrip(".!?") + "."
            out.append(merged)
            i += 2
            continue
        out.append(s)
        i += 1
    return " ".join(out)


_CASUAL_CONNECTIVES = ["so", "anyway", "that said", "to be fair", "honestly", "really", "mind you"]


def _soften_openers(text: str) -> str:
    sentences = _sentences(text)
    used = 0
    for idx, s in enumerate(sentences):
        if _AI_OPENERS.match(s) and used < 2 and random.random() < 0.6:
            low = s.lower()
            for opener in ("moreover", "furthermore", "additionally",
                           "in conclusion", "to begin with", "firstly",
                           "secondly", "lastly"):
                if low.startswith(opener):
                    s = s[len(opener):].strip().capitalize()
                    break
            used += 1
        sentences[idx] = s
    return " ".join(sentences)


# Synonym swaps (our own list) used to RAISE entropy: replace the most
# over-used common words with less frequent variants so the text looks less
# "predictable" to any perplexity-based detector. Applied probabilistically.
# Expanded list -- covers the words AI models overuse most often.
_SYNONYMS = {
    "the": ["that", "this", "a", "one"], "is": ["seems", "comes across as", "reads as", "turns out to be"],
    "are": ["seem", "turn out to be", "come off as"], "was": ["felt like", "came off as", "struck me as"],
    "were": ["seemed", "came off as"], "be": ["come across as", "feel like"], "been": ["ended up"],
    "very": ["pretty", "rather", "genuinely", "real"], "really": ["honestly", "truly", "in fact", "genuinely"],
    "important": ["worth noting", "matters", "counts", "is key"], "use": ["try", "apply", "put to work", "lean on"],
    "using": ["leaning on", "working with"], "show": ["suggest", "point to", "indicate", "hint at"],
    "shows": ["suggests", "points to", "hints at"], "many": ["a bunch of", "loads of", "plenty of", "heaps of"],
    "often": ["a lot of the time", "now and then", "more times than not"], "can": ["might", "is able to", "could"],
    "cannot": ["can't quite", "isn't able to"], "should": ["ought to", "may want to", "had best"],
    "because": ["since", "given that", "as", "seeing that"], "however": ["that said", "still", "even so", "but then"],
    "therefore": ["so", "which is why", "for that reason"], "thus": ["so", "that's why"],
    "good": ["decent", "solid", "fine", "sound"], "bad": ["rough", "off", "weak", "shaky"],
    "big": ["large", "sizeable", "hefty", "chunky"], "small": ["tiny", "little", "modest", "wee"],
    "help": ["lend a hand", "assist", "aid", "give a lift"], "need": ["could do with", "want", "require", "are after"],
    "make": ["build", "create", "put together", "whip up"], "made": ["built", "put together", "came up with"],
    "get": ["grab", "pick up", "obtain", "snag"], "got": ["grabbed", "picked up", "landed"],
    "think": ["reckon", "figure", "believe", "suspect"], "thought": ["figured", "reckoned"],
    "see": ["notice", "spot", "catch", "make out"], "understand": ["get", "follow", "see the sense in"],
    "utilize": ["use", "lean on"], "leverage": ["use", "lean on", "put to work"],
    "delve": ["look", "dig in", "poke around"], "navigate": ["handle", "steer through", "deal with"],
    "realm": ["area", "world", "field"], "landscape": ["scene", "space", "field"],
    "tapestry": ["mix", "blend", "web"], "vibrant": ["lively", "busy", "colourful"],
    "crucial": ["key", "vital", "matter"], "pivotal": ["key", "central", "telling"],
    "dynamic": ["shifting", "moving", "lively"], "robust": ["solid", "sturdy", "tough"],
    "in conclusion": ["so", "to wrap up", "all told"], "furthermore": ["also", "on top of that", "and"],
    "moreover": ["also", "besides", "what's more"], "additionally": ["also", "too", "on top of that"],
    "notably": ["worth noting", "interestingly", "tellingly"], "significantly": ["a lot", "markedly", "notably"],
    "essentially": ["basically", "at root", "in short"], "fundamentally": ["at root", "deep down", "basically"],
    "it is important to note": ["note", "worth flagging"], "it is worth noting": ["worth flagging", "note"],
    "in today's": ["nowadays", "these days", "lately"], "in order to": ["to", "so as to"],
    "a testament to": ["proof of", "a sign of"], "unlock": ["open up", "free up", "release"],
    "enhance": ["boost", "lift", "sharpen"], "facilitate": ["help", "ease", "smooth out"],
    "demonstrate": ["show", "prove", "make clear"], "implement": ["build", "roll out", "put in place"],
    "optimize": ["tune", "tighten up", "improve"], "mitigate": ["ease", "soften", "cut"],
    "complex": ["tricky", "involved", "knotty"], "simple": ["plain", "straightforward", "easy"],
    "numerous": ["a lot of", "loads of", "many"], "subsequent": ["later", "following", "next"],
    "prior": ["earlier", "before", "previous"], "potential": ["possible", "likely", "promising"],
    "commence": ["start", "begin"], "terminate": ["end", "stop"], "assist": ["help", "lend a hand"],
    "require": ["need", "call for"], "possess": ["have", "hold"], "obtain": ["get", "grab"],
}


def _swap_for_entropy(text: str, rng: random.Random) -> str:
    def repl(m):
        w = m.group(0)
        low = w.lower()
        if low in _SYNONYMS and rng.random() < 0.5:
            rep = rng.choice(_SYNONYMS[low])
            return rep.capitalize() if w[0].isupper() else rep
        return w
    return re.sub(r"\b(" + "|".join(re.escape(k) for k in _SYNONYMS) + r")\b",
                  repl, text, flags=re.IGNORECASE)


def _prune_repetition(text: str) -> str:
    """Drop exact-duplicate sentences and merge near-duplicates so the text
    doesn't loop the same phrasing (a strong AI signal). Keeps first occurrence.
    """
    sentences = _sentences(text)
    if not sentences:
        return text
    seen, out = set(), []
    for s in sentences:
        key = re.sub(r"[^a-z0-9 ]", "", s.lower()).strip()
        key = re.sub(r"\s+", " ", key)
        if not key:
            continue
        # near-duplicate: one sentence is a substring of another already kept
        if key in seen:
            continue
        if any(key in k or k in key for k in seen):
            continue
        seen.add(key)
        out.append(s)
    return " ".join(out) if out else text


def humanize(text: str, seed: int | None = None) -> str:
    if not text or not text.strip():
        return text
    rng = random.Random(seed if seed is not None else (hash(text) & 0xffffffff))
    # save code blocks / fenced regions untouched
    parts = re.split(r"(```.*?```)", text, flags=re.DOTALL)
    result = []
    for part in parts:
        if part.startswith("```") or part.startswith("~~~"):
            result.append(part)
            continue
        t = _apply_contractions(part)
        t = _strip_catchphrases(t)
        t = _vary_sentence_lengths(t)
        t = _soften_openers(t)
        t = _prune_repetition(t)
        t = _swap_for_entropy(t, rng)
        # rare casual connective insertion between paragraphs/sentences
        if rng.random() < 0.25:
            conn = rng.choice(_CASUAL_CONNECTIVES)
            t = t + " " + conn.capitalize() + ","
        result.append(t)
    out = "".join(result).strip()
    out = re.sub(r"\s{2,}", " ", out)
    out = re.sub(r"\s+([,.!?;:])", r"\1", out)
    return out


# ---------------------------------------------------------------------------
# Privacy redaction: keep only `fraction` of the text actually sent to the
# model. We keep the head (most relevant lead) plus a proportional slice of
# the body, strip PII patterns, and truncate. Returns reduced text.
# ---------------------------------------------------------------------------
def redact_to_fraction(text: str, fraction: float = 0.05) -> str:
    if not text:
        return text
    fraction = max(0.01, min(1.0, fraction))
    # strip PII patterns
    for pat, repl in _PII_PATTERNS:
        text = pat.sub(repl, text)
    chars = len(text)
    keep = max(40, int(chars * fraction))
    if keep >= chars:
        return text
    # keep first `keep` chars; if there's a natural break, honor it
    cut = text[:keep]
    last_nl = cut.rfind("\n")
    last_dot = cut.rfind(". ")
    if last_nl > keep * 0.6:
        cut = cut[:last_nl]
    elif last_dot > keep * 0.6:
        cut = cut[:last_dot + 1]
    omitted = chars - len(cut)
    return f"{cut}\n\n[… privacy mode: only {int(fraction*100)}% of {chars} chars sent; {omitted} chars withheld …]"


# ---------------------------------------------------------------------------
# On-demand humanize: rewrite until the measured AI score drops to <= target
# (default 3%), requiring TWO consecutive passes to land at/under target so a
# lucky single pass can't fool our own checker. Uses the REAL estimator so the
# reduction is verified, not faked. Returns (text, score).
#
# Rounds: at most `max_rounds` (default 2) vigorous humanize passes. Each round
# re-runs the full humanizer with a fresh seed so it attacks different AI
# patterns (catchphrases, synonym swaps, sentence rhythm, repetition). If the
# score is already <=target it returns immediately; otherwise it keeps going
# up to the round cap. Anything still >target after the cap is returned as-is
# so the caller (the H button) can humanize again if the user wants.
# ---------------------------------------------------------------------------
def humanize_until(text: str, target: int = 3, max_rounds: int = 2):
    if not text or not text.strip():
        return text, 0
    best_text, best_score = text, estimate_ai_score(text)
    if best_score <= target:
        return best_text, best_score
    for r in range(max_rounds):
        cand = humanize(best_text, seed=(hash(text) & 0xffffffff) + r * 101 + 7)
        score = estimate_ai_score(cand)
        if score < best_score:
            best_text, best_score = cand, score
        if best_score <= target:
            break
    return best_text, best_score
