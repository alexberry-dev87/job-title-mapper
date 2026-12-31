"""Texts: keys, translation, readings, short forms, views, rewrite steps, splits and casing."""
import hashlib
import re
import unicodedata

from .conditions import Ctx
from .patterns import MAX_TEXT, SLOT, Rx, fill

NAME_WORD = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")
_CASED = re.compile(r"[^\W\d_](?:[^\W\d_]|\d|['\u2019](?=[^\W\d_]))*")
_SIGNS = re.compile(r"[^\W_]+")
_GROUP = re.compile(r"\\([1-9])")
MAX_INPUT = 500


class TextTooLong(Exception):
    """A step left more than the allowed number of characters. The title is held; no pattern runs on the text."""


def join_accents(text):
    """Every key, comparison and hash goes through this first."""
    return unicodedata.normalize("NFC", text or "")


def raw_key(text):
    return " ".join(join_accents(text).lower().split())


def key_hash(text):
    """The hash under which the owner's decision on a held title is stored. The title itself is never stored."""
    return hashlib.sha256(raw_key(text).encode("utf-8")).hexdigest()


def loose_key(key):
    return " ".join(_SIGNS.findall(key.replace("&", " and ")))


def near_key(text):
    """The key of the check for near-identical titles."""
    return " ".join(w for w in _SIGNS.findall(raw_key(text)) if w != "and")


def stands_whole(text, value):
    """Is the value there with no letter, digit or underscore on either side?"""
    return value in text and re.search(r"(?<!\w)" + re.escape(value) + r"(?!\w)", text) is not None


class View:
    """from_subject, by_team, by_level: what it depends on along its whole chain, as the loader worked it out."""

    def __init__(self, row, steps):
        self.id, self.start, self.steps = row["id"], row["from"], [steps[i] for i in row["steps"]]
        self.from_subject, self.by_team, self.by_level = (x in row["depends"] for x in ("subject", "team", "level"))


class Step:
    def __init__(self, row, engine):
        self.row, self.id, self.do = row, row["id"], row["do"]
        self.when, at = None, "reading.json: " + row["id"]
        self.slot = SLOT in row.get("pattern", "")
        self.rx = engine.rx(at + ".pattern", row["pattern"]) if "pattern" in row and not self.slot else None
        self.at = engine.rx(at + ".at", row["at"]) if "at" in row else None
        self.put_back = engine.rx(at + ".put_back", row["put_back"]) if row.get("put_back") else None
        # the replacement as a list of plain texts and group numbers
        self.parts = [int(x) if n % 2 else x for n, x in enumerate(_GROUP.split(row.get("with", "")))]


class Texts:
    def __init__(self, engine):
        self.engine, r = engine, engine.data["reading.json"]
        self.longest = 0
        self.steps = {s["id"]: Step(s, engine) for s in r["steps"]}
        self.views = {v["id"]: View(v, self.steps) for v in r["views"]}
        self.splits = {s["id"]: (engine.rx("reading.json: " + s["id"], s["pattern"]), s["tidy"]) for s in r["splits"]}
        self.do = {"replace": self._replace, "clear": lambda s, t: "", "keep_own_part": self._own, "swap_parts": self._swap,
                   "close_bracket": lambda s, t: t + ")" if t.count("(") > t.count(")") else t}

    def finish(self):
        """The parts that need the tests: conditions of steps, casing and translation. Called once by the engine."""
        e, r = self.engine, self.engine.data["reading.json"]
        for s in self.steps.values():
            s.when = e.conditions.compile(s.row["when"], "reading.json: %s.when" % s.id)
        listed = lambda i: {t for _, _, _, t in e.conditions.term_finders(i)}
        self.upper, self.lower = listed(r["casing"]["upper_list"]), listed(r["casing"]["lower_list"])
        rows = e.data["translations.csv"]
        self.whole = {raw_key(x["source"]): x for x in rows if x["kind"] == "title"}
        self.glossary = sorted(((raw_key(x["source"]), x) for x in rows if x["kind"] == "word"), key=lambda p: (-len(p[0]), p[0]))
        self.markers = [e.rx("reading.json: foreign_markers[%d]" % n, p) for n, p in enumerate(r["foreign_markers"], 1)]
        self.ordinary = {raw_key(x["word"]) for x in e.data["ordinary_words.csv"]}
        self.ordinary |= {w for k, _ in self.glossary for w in NAME_WORD.findall(k)}

    # ------------------------------------------------ steps
    def run(self, steps, text, ctx, words=None):
        """words: the words found in the title, for the steps that hold the slot."""
        for s in steps:
            if s.when is None or s.when(ctx, text):
                text = self.do[s.do](s, text) if not s.slot else self._replace(s, text, words)
                self.longest = max(self.longest, len(text))
                if len(text) > MAX_TEXT:
                    raise TextTooLong(s.id)
        return text

    def _replace(self, s, text, words=None):
        rx = s.rx
        if s.slot:
            rx = Rx("reading.json: %s.pattern" % s.id, fill(s.row["pattern"], words), self.engine.clock)
        out, at, size = [], 0, 0
        for m in rx.finditer(text):
            piece = text[at:m.start()] + "".join((m.group(p) or "") if isinstance(p, int) else p for p in s.parts)
            out.append(piece)
            at, size = m.end(), size + len(piece)
            if size > MAX_TEXT:
                raise TextTooLong(s.id)
        new = "".join(out) + text[at:] if out else text
        if s.row["keep_if_empty"] and not new.strip():
            return text
        return " ".join(new.split()) if s.row["spaces"] else new

    def _own(self, s, text):
        m = s.at.search(text)
        if not m:
            return text
        cut = m.start() if m.group(1) is None else m.end(1)        # the part cut off starts after what was kept
        back = s.put_back.search(text[cut:]) if s.put_back else None
        return text[:m.start()] + (m.group(1) or "") + (s.row["join"] + (back.group(1) or "") if back else "")

    def _swap(self, s, text):
        parts = self.parts(s.row["split"], text)
        return " ".join((parts[1] + " " + parts[0]).split()) if len(parts) == 2 else ""

    def parts(self, split, text):
        rx, tidy = self.splits[split]
        out, at = [], 0
        for m in rx.finditer(text):
            if m.end() > m.start():
                out.append(text[at:m.start()])
                at = m.end()
        out.append(text[at:])
        if tidy:
            out = [p for p in (self.through("flat", p) for p in out) if p]
        return out

    # ------------------------------------------------ views of a text that is not a title of the list
    def through(self, view, text):
        """A text put through a view on its own: an entry of a list, or a part of a title."""
        text = raw_key(text)
        return Ctx(self.engine, text).view(view, text)

    def settle(self, term):
        return self.through("settled", term)

    # ------------------------------------------------ from a title to its readings
    def unknown_words(self, text):
        """The words that are not ordinary, in the order of the text."""
        known = self.ordinary
        return [w for w in NAME_WORD.findall(text) if len(w) > 1 and w not in known
                and any(len(x) > 1 and x not in known for x in w.split("-"))]

    def translate(self, title):
        """(text, language, placed). Not placed: the title is not English and could not be translated."""
        k = raw_key(title)
        if k in self.whole:
            return raw_key(self.whole[k]["english"]), self.whole[k]["language"], True
        marks = [x for w, x in self.glossary if x["marks_language"] == "yes" and stands_whole(k, w)]
        if not marks and not self._marked(k):
            return k, "en", True
        new = k
        if self.glossary:
            words = {w: raw_key(x["english"]) for w, x in self.glossary}
            any_word = r"(?<!\w)(?:%s)(?!\w)" % "|".join(re.escape(w) for w, _ in self.glossary)
            new = " ".join(re.sub(any_word, lambda m: words[m.group()], k).split())
        if len(new) > MAX_TEXT:
            raise TextTooLong("translation")
        if new == k or self._marked(new) or self.unknown_words(new):
            return k, "unknown", False
        return new, marks[0]["language"] if marks else "unknown", True

    def _marked(self, text):
        return any(rx.search(text) for rx in self.markers)

    def reading(self, name, text):
        """One of the four readings of an English title."""
        r = self.engine.data["reading.json"]
        return self._read(text, r["readings"][name]["steps"], r["short_forms"] if r["readings"][name]["spell_out"] else [])

    def _read(self, text, first, then):
        ctx = Ctx(self.engine, text)
        return self.run([self.steps[i] for i in list(first) + list(then)], raw_key(text), ctx)

    def lookup_key(self, title):
        """The key of rulings, placements and exceptions, for a stored title and for a title of a list."""
        r = self.engine.data["reading.json"]
        text = self.reading("in_out", self.translate(title)[0])
        return self._read(text, r["short_forms"] if r["lookup_key"]["spell_out"] else [], r["lookup_key"]["steps"])

    def cased(self, text):
        """The displayed form of a reading."""
        first = [True]

        def cap(m):
            w, start = m.group(), first[0]
            first[0] = False
            if w in self.upper:
                return w.upper()
            return w if w in self.lower and not start else w[0].upper() + w[1:]

        out = _CASED.sub(cap, text)
        for word in self.engine.data["reading.json"]["casing"]["fixed"]:
            out = re.sub(r"(?i)(?<!\w)" + re.escape(word) + r"(?!\w)", lambda m: word, out)
        return out
