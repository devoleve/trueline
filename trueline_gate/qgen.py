"""Build an eval set out of a corpus, with every answer taken from the notes.

Why generate by rule instead of asking a model: a model needs a key, a key costs
money, and a question whose answer the same model wrote is not a test of retrieval.
Every question here is derived from the corpus, so the answer exists in a note
before the question does, and the same folder always produces the same questions.

Six families, each with a deterministic check:
  identifier   a reference number, or a number with a unit, named by the words in
               front of it: "what is the timeout in the note about the queue"
  lexical      the note's most distinctive sentence, asked as "what did I write
               about X and Y". It is the family word overlap already answers, which
               is why it takes a fifth of the set rather than two fifths; see
               tools/question_margin.py
  recency      one subject with two different values in the record; the newest
               note holds the current answer
  supersede    the same subject asked as "what was the X before <the newest value>":
               the question's words point at the newest note and the answer is the
               one before it, so overlap alone picks the wrong note
  counting     how many notes mention X, answered by scanning the corpus, never by
               ranking it
  absent       a question about something the corpus never mentions
"""
from __future__ import annotations

import hashlib
import math
import re
from collections import Counter, defaultdict

TOKEN = re.compile(r"[a-z][a-z0-9'-]{2,}")
REF = re.compile(r"\b[A-Z]{2,8}-\d{2,6}\b")
VALUE = re.compile(r"\b\d+(?:[.,]\d+)?\s?(?:k|ms|s|sec|secs|seconds|min|mins|minutes|hours|gb|mb|%|x)\b|\b\d{2,}\b")
SENT = re.compile(r"(?<=[.!?])\s+")

STOP = set("""the a an and or but if then than that this these those i me my we our you your he she
it its of to in on for with at by from as is are was were be been being do does did have has had
not no so very just about what when where which who how why there their them they can could should
would will may might must also into over under more most some any all each other been being after
before between during while because still only even every""".split())

# Words that make a bad subject for a "what is the current X" question.
WEAK = set("""note notes thing things time times day days week weeks year years work works going get
gets got make makes made take takes took come comes came look looks looked want wants wanted need
needs needed think thinks thought know knows knew say says said see sees saw one two three first
last next good bad better worse best worst more less much many lot lots really quite thing""".split())

GENERIC = set("""morning afternoon evening night day days week weeks month months year years hour hours
minute minutes second seconds one two three four five six seven eight nine ten first second third
last next page pages line lines note notes copy value values figure figures number numbers percent
people person thing things way ways part parts side point points bit lot actually really early late
right left about almost nearly roughly around exactly probably usually maybe often always never""".split())

ABSENT_TERMS = ["sourdough", "beekeeping", "kubernetes", "telescope", "marathon training"]


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _terms(text: str) -> list[str]:
    return [t for t in TOKEN.findall(text.lower()) if t not in STOP and len(t) >= 4]


def _df(docs: list[dict]) -> Counter:
    df: Counter = Counter()
    for d in docs:
        for t in set(_terms(f"{d['title']} {d['text']}")):
            df[t] += 1
    return df


def _rare(df: Counter, lo: int = 1, hi: int = 4, minlen: int = 5) -> list[str]:
    return [t for t, c in df.items() if lo <= c <= hi and len(t) >= minlen and t not in WEAK]


def _anchor(title: str, df: Counter, fallback: str, n: int = 2) -> str:
    """Two rare words from the title, so the question names the note without quoting it."""
    # a title like "2024-05-06 - log-000 pewter gantry" carries ids and dates, and a question
    # anchored on "log-000" names nothing; only words are anchors
    words = [w for w in TOKEN.findall(title.lower()) if w not in STOP and not any(c.isdigit() for c in w)]
    words.sort(key=lambda w: (df.get(w, 0), -len(w)))
    picked = [w for w in words if df.get(w, 0) <= 6][:n]
    if not picked:
        picked = words[:n] or [fallback]
    return " ".join(picked)


def _sentences(text: str) -> list[str]:
    out = []
    for raw in SENT.split(text.replace("\n", " ")):
        s = raw.strip(" -")
        words = s.split()
        if 7 <= len(words) <= 40:
            out.append(s)
    return out


CLAUSE_SPLIT = re.compile(r"[;,]|\s+(?:and|but|so|because|while|which|where|then)\s+")
UNIT_WORDS = set("""ms msec s sec secs second seconds min mins minute minutes hour hours day days
week weeks month months year years gb mb kb tb percent pct records items units copies rows files
requests users people times""".split())


def _clean_number(clause: str, value: str) -> bool:
    """A number that stands on its own, not a piece of a reference or a date.

    VALUE finds "4412" inside "BUG-4412" and "05" inside "2026-05-06", and a question whose
    answer is half a ticket number is not a question about a value. The check is the character
    on either side: a hyphen means the digits belong to a larger token.
    """
    i = clause.find(value)
    if i < 0:
        return False
    if i and clause[i - 1] == "-":
        return False
    rest = clause[i + len(value):i + len(value) + 1]
    return rest != "-"


def _clauses(text: str) -> list[str]:
    """One clause per value: "the budget is 400 rupees and the queue is 20" is two of them.

    A value belongs to the label in front of it inside its own clause. Joining every term in a
    sentence to every value in it is how "the budget" ends up answerable with the queue's depth.
    """
    out = []
    for sentence in SENT.split(text.replace("\n", " ")):
        for part in CLAUSE_SPLIT.split(sentence):
            if part.strip():
                out.append(part.strip())
    return out


def _nounish(word: str, corpus_text: str) -> bool:
    """A word the corpus itself uses as a noun: "the timeout is", "timeout:".

    Without this, "the rearranged too" becomes a question. A label that the corpus
    never treats as a noun is not a thing to ask about.
    """
    w = re.escape(word.lower())
    return bool(re.search(rf"\b(?:the|a|an|my|our|its|their|this|that)\s+{w}\b", corpus_text)
                or re.search(rf"\b{w}\s*(?:of|for|at|:|equals|is|are|was|were)\b", corpus_text))


def _label_before(sentence: str, value: str, corpus_text: str = "") -> str:
    """The noun in front of a number: "the ingest timeout is 30 seconds" -> "ingest timeout".

    Words that start with a capital are dropped, which removes names: "Karthik paid
    84280" is not a question about Karthik, it is a question about an amount.
    """
    idx = sentence.find(value)
    words = re.findall(r"[A-Za-z][A-Za-z-]+", sentence[:idx])[-3:]
    keep = [w for w in words if w.lower() not in STOP and w[0].islower() and len(w) >= 3]
    keep = [w for w in keep if w.lower() not in GENERIC]
    keep = [w for w in keep if not corpus_text or _nounish(w, corpus_text)]
    if not keep:
        return ""
    return keep[-1].lower()


def caps(limit: int) -> dict[str, int]:
    """How many questions to take from each family.

    The floor is what this tool shipped with (8, 8, 6, 8), so a small corpus gets exactly
    the question set it always did. Above that the families fill the limit the caller asked
    for, which is what gives a paired test something to be significant on.
    """
    # The families divide the limit by weight rather than taking a fifth each, because a
    # fifth each caps the set at 61 questions on a 254-note vault: 12% of the notes, so a
    # single note was 4% of the lexical set and a small change could not move either guard.
    # Weights follow what a corpus can supply and what a question can test: lexical is the
    # family word overlap already answers (tools/question_margin.py measures 100% of its
    # questions with the gold note as the top overlap match), so it gives up half its share
    # to supersede, which asks for a value the newest note contradicts.
    # stated gets its own capacity rather than a share taken from the others, because it is the
    # only family that asks for something the note has to contain instead of words it happens to
    # share, and on a corpus where it finds nothing the other families must be exactly what they
    # were. It is generated last for the same reason: a corpus that has no such question keeps
    # every id it had, so a stored baseline stays comparable.
    return {"identifier": max(8, int(limit * 0.10)),
            "lexical": max(8, int(limit * 0.30)),
            "counting": max(8, int(limit * 0.20)),
            "recency": max(6, int(limit * 0.15)),
            "supersede": max(6, int(limit * 0.20)),
            "absent": max(5, int(limit * 0.10)),
            "stated": max(6, int(limit * 0.20))}


def generate(docs: list[dict], limit: int = 40, seed: str = "") -> list[dict]:
    """Return a deterministic question set for this corpus."""
    if not docs:
        return []
    cap = caps(limit)
    df = _df(docs)
    n = len(docs)
    qs: list[dict] = []
    seen: set[str] = set()
    corpus_text = " ".join(f"{d['title']} {d['text']}" for d in docs).lower()
    order = sorted(docs, key=lambda d: hashlib.sha1((seed + d["id"]).encode()).hexdigest())

    def add(family: str, question: str, answer: str, sources: list[str], **extra) -> None:
        qs.append({"id": f"q-{family}-{len(qs) + 1:03d}", "family": family,
                   "question": question, "answer": answer, "sources": sources, **extra})

    # identifier: a reference number, or a number with a unit, named by its label
    per = 0
    for d in order:
        if per >= cap["identifier"]:
            break
        body = d["text"]
        m = REF.search(body)
        if not m:
            continue
        value = m.group(0)  # a reference number, not a bare figure: the label is the word in front
        if df.get(value.lower(), 0) > 3:
            continue
        sent = next((s for s in _sentences(body) if value in s), body)
        label = _label_before(sent, value, corpus_text)
        if not label:
            continue  # no noun in front of the number: the question would name nothing
        anchor = _anchor(d["title"], df, label)
        question = f"What is the {label} in the note about {anchor}?"
        if _norm(question) in seen:
            continue
        seen.add(_norm(question))
        add("identifier", question, value, [d["id"]])
        per += 1

    # lexical: the note's most distinctive sentence
    per = 0
    for d in order:
        if per >= cap["lexical"]:
            break
        best, best_score = None, 0.0
        for s in _sentences(d["text"]):
            terms = _terms(s)
            if len(terms) < 4:
                continue
            score = sum(math.log(1 + n / (1 + df.get(t, 0))) for t in sorted(set(terms))) / math.sqrt(len(terms))
            if score > best_score + 1e-9:
                best, best_score = s, score
        if not best:
            continue
        # tie-break on the term itself. A bare df sort leaves equal-frequency terms in set
        # order, which follows PYTHONHASHSEED and the interpreter build, so the same corpus
        # could produce a different question set, and a different verdict, elsewhere
        anchors = sorted({t for t in _terms(best)}, key=lambda t: (df.get(t, 0), t))[:3]
        if len(anchors) < 2:
            continue
        add("lexical", f"What did I write about {anchors[0]} and {anchors[1]}?", best.strip(), [d["id"]])
        per += 1

    # recency: one subject, two different values, newest wins
    # A note with no date of its own cannot say which value is current, so a subject it
    # states is left out of this family entirely: answering from the dated notes alone would
    # print a "current" value the corpus cannot establish.
    # One pass over every clause that carries a number, shared by the three families that ask
    # about one: recency, supersede and stated. It keeps the clause, because whether a number
    # stands on its own (stated) is a question about the text around it.
    by_term: dict[str, list[tuple[str, str, str, str]]] = defaultdict(list)
    undated_terms: set[str] = set()
    corpus_text = " ".join(f"{d.get('title', '')} {d['text']}" for d in docs).lower()
    for d in docs:
        # the noun check runs against this document, not the whole corpus: a regex over the
        # corpus text once per candidate word is quadratic, and it took a 4,000-note init from
        # seconds to minutes
        own_text = f"{d.get('title', '')} {d['text']}".lower()
        for clause in _clauses(d["text"]):
            for value in VALUE.findall(clause):
                label = _label_before(clause, value, own_text)
                if not label or len(label) < 5 or label in UNIT_WORDS:
                    continue
                if not d.get("date"):
                    undated_terms.add(label)
                by_term[label].append((d.get("date") or "", d["id"], value, clause))
    rec = 0
    recency_terms: set[str] = set()
    for term in sorted(by_term, key=lambda t: hashlib.sha1((seed + t).encode()).hexdigest()):
        if rec >= cap["recency"]:
            break
        if term in undated_terms or term in UNIT_WORDS or term in GENERIC or term in WEAK:
            continue
        if df.get(term, 0) > 3:
            continue      # a label in more than three notes does not name one subject
        # only a word the corpus itself uses as a noun becomes a subject, or the question
        # reads "What is the current filed?" instead of "What is the timeout?"
        if not _nounish(term, corpus_text):
            continue
        rows = sorted(set(by_term[term]))
        if len({v for _, _, v, _ in rows}) < 2 or len({i for _, i, _, _ in rows}) < 2:
            continue
        newest_date, newest_id, newest_value, _ = rows[-1]
        question = f"What is the current {term}?"
        if _norm(question) in seen:
            continue
        seen.add(_norm(question))
        add("recency", question, newest_value, [newest_id], as_of=newest_date or None)
        rec += 1
        recency_terms.add(term)

    # supersede: the question names the newest value, so the newest note is the lexically
    # obvious one and the answer is the value before it. Only the record can say which note
    # came first, so a bag of words picks the wrong note by construction.
    sup = 0
    for term in sorted(by_term, key=lambda t: hashlib.sha1((seed + "s" + t).encode()).hexdigest()):
        if sup >= cap["supersede"]:
            break
        if term in undated_terms:
            continue
        if term in GENERIC or term in WEAK or term in UNIT_WORDS or not _nounish(term, corpus_text):
            continue
        if df.get(term, 0) > 3:
            continue
        rows = sorted(set(by_term[term]))
        if len(rows) < 2:
            continue
        newest_date, newest_id, newest_value, _ = rows[-1]
        earlier = [r for r in rows if r[2] != newest_value]
        if not earlier:
            continue
        prev_date, prev_id, prev_value, _ = earlier[-1]
        if prev_id == newest_id:
            continue  # one note states both values: there is no earlier note to point at
        question = f"What was the {term} before we changed it to {newest_value}?"
        if _norm(question) in seen:
            continue
        seen.add(_norm(question))
        add("supersede", question, prev_value, [prev_id], as_of=prev_date or None)
        sup += 1

    # counting: a term with a real spread of mentions
    lo, hi = 3, max(4, n // 6)
    cands = [t for t, c in df.items() if lo <= c <= hi and len(t) >= 5 and t not in WEAK]
    cands.sort(key=lambda t: hashlib.sha1((seed + "c" + t).encode()).hexdigest())
    for term in cands[:cap["counting"]]:
        count = sum(1 for d in docs if term in f"{d['title']} {d['text']}".lower())
        add("counting", f"How many notes mention {term}?", str(count), [], method="scan the corpus")

    # absent: the corpus never mentions it
    for term in ABSENT_TERMS:
        if len(qs) >= limit:
            break
        if term.lower() in corpus_text:
            continue
        add("absent", f"What did I decide about {term}?", "not in the corpus", [])

    # stated: a field and a subject, where exactly one note states a number for that pair.
    # Every family above asks for words the note shares with the question, so a bag of words
    # answers them, and when several notes share those words the question is a tie no ranking
    # can settle (docs/ceiling.md). This one asks for a value: the notes that discuss the
    # subject without stating a number are the wrong answer rather than a coin flip, so the
    # question is decidable and the answer has to be found rather than matched.
    if len(qs) < limit:
        by_id = {d["id"]: d for d in docs}
        groups: dict[tuple[str, tuple[str, ...]], list[tuple[str, str, str]]] = defaultdict(list)
        for field, rows in by_term.items():
            if field in GENERIC or field in WEAK or field in UNIT_WORDS or len(field) < 4:
                continue
            if df.get(field, 0) < 2:
                continue          # a field nobody else mentions makes the question trivial
            for _, doc_id, value, clause in rows:
                if len(value) < 2 or not _clean_number(clause, value):
                    continue
                d = by_id.get(doc_id)
                if not d:
                    continue
                anchor_text = _anchor(d["title"], df, field)
                anchor = tuple(sorted(anchor_text.split()))
                if len(anchor) < 2 or any(df.get(w, 0) < 2 for w in anchor):
                    continue      # a subject mentioned in one note makes the question trivial
                groups[(field, anchor)].append((doc_id, value, anchor_text))
        st = 0
        for key in sorted(groups, key=lambda k: hashlib.sha1(
                (seed + "v" + k[0] + " ".join(k[1])).encode()).hexdigest()):
            if st >= cap["stated"] or len(qs) >= limit:
                break
            members = groups[key]
            if len({m[0] for m in members}) != 1:
                continue      # more than one note states a number for this pair: a tie again
            doc_id, value, anchor_text = members[0]
            if doc_id not in by_id:
                continue
            field = key[0]
            question = f"What is the {field} in the note about {anchor_text}?"
            if _norm(question) in seen:
                continue
            seen.add(_norm(question))
            add("stated", question, value, [doc_id])
            st += 1

    return qs[:limit]


def split(qs: list[dict], sealed_share: float = 0.25) -> tuple[list[str], list[str], str]:
    """Seal a slice by hash so the split never depends on order or on who is looking."""
    sealed = [q["id"] for q in qs
              if int(hashlib.sha256(q["id"].encode()).hexdigest()[:8], 16) % 5 == 0]
    dev = [q["id"] for q in qs if q["id"] not in sealed]
    if not sealed or len(sealed) > max(1, len(qs) // 2):
        sealed, dev = [], [q["id"] for q in qs]
    digest = hashlib.sha256(json_key(sealed).encode()).hexdigest()[:12]
    return dev, sealed, digest


def json_key(ids: list[str]) -> str:
    import json
    return json.dumps(sorted(ids))
