"""Names inside titles: the values and words of identity columns, the four checks, releases, the cuts, and one answer for a title
that several rows share. Decisions of the owner on held titles are handed in; nothing is read from a file here.
"""
from collections import namedtuple

from .conditions import Ctx
from .text import MAX_INPUT, NAME_WORD, TextTooLong, raw_key, stands_whole


# text: the title after cleaning. flags: ids of the checks that fired on the title as it came in. passed: may it go on?
Cleaned = namedtuple("Cleaned", "text flags passed ruled_out")


class Identity:
    """What the identity columns of one list hold.

    mapping: {"given_name": header, "family_name": header, "company": header, "identity": [headers]}, as confirmed.
    """

    def __init__(self, names, rows, mapping):
        self.names, self.mapping = names, mapping
        self.columns = [mapping[k] for k in ("given_name", "family_name", "company") if mapping.get(k)] + list(mapping["identity"])
        self.words = set()                       # the single words of all rows
        self.any = set()                         # the whole values of all rows; a name cell of one word is none
        alone = {mapping[k] for k in ("given_name", "family_name") if mapping.get(k)}
        for row in rows:
            for col in self.columns:
                whole, words = names.read_cell(col, row.get(col))
                self.words |= words
                self.any |= {v for v in whole if " " in v} if col in alone else whole
            self.any |= self.joined(row)
        self.any = {v for v in self.any if len(v) >= names.set["any_value_min"]}

    def own(self, row):
        """The whole values of one row, with first and last name joined."""
        out = set()
        for col in self.columns:
            out |= self.names.read_cell(col, row.get(col))[0]
        return out | self.joined(row)

    def joined(self, row):
        both = [raw_key(row.get(self.mapping[k])) for k in ("given_name", "family_name") if self.mapping.get(k)]
        return {" ".join(both)} if len(both) == 2 and all(both) else set()


def _plain(header):
    return "".join(header.lower().replace("_", " ").split())


class Names:
    def __init__(self, engine):
        self.engine, self.set = engine, engine.data["reading.json"]["names"]
        rules = engine.data["column_rules.json"]
        self.readers = [(engine.rx("column_rules.json: value_readers[%d]" % n, r["headers"]), r["read_as"])
                        for n, r in enumerate(rules["value_readers"], 1)]
        self.hosts = [h.lower() for h in rules["profile_hosts"]]
        self.identity_headers, self.never_headers = ([engine.rx("column_rules.json: %s[%d]" % (k, n), p) for n, p in enumerate(rules[k], 1)]
                                                     for k in ("identity_headers", "never_identity_headers"))
        self.role_headers = {k: {_plain(h) for h in rules[k]} for k in ("given_name", "family_name", "company")}
        self.flags = [(f["id"], engine.rx("reading.json: " + f["id"], f["pattern"])) for f in self.set["flags"]]
        self.released = {raw_key(r["title"]) for r in engine.data["exact_titles.csv"] if r["list_id"] == "released"}
        self.cuts = [(g["words"], [engine.texts.steps[i] for i in g["steps"]]) for g in self.set["cuts"]]
        self.kinds = {}

    # ------------------------------------------------ which columns, and one cell
    def roles(self, headers, skip=()):
        """The mapping of identity columns that the headers suggest. skip: headers that have another role already."""
        out, left = {}, [h for h in headers if h and h not in skip]
        for role, accepted in self.role_headers.items():
            out[role] = next((h for h in left if _plain(h) in accepted), None)
        out["identity"] = [h for h in left if h not in out.values() and any(rx.search(_plain(h)) for rx in self.identity_headers)
                           and not any(rx.search(_plain(h)) for rx in self.never_headers)]
        return out

    def kind(self, header):
        if header not in self.kinds:
            self.kinds[header] = next((k for rx, k in self.readers if rx.search(_plain(header))), "text")
        return self.kinds[header]

    def read_cell(self, header, cell):
        """(whole values, single words) of one identity cell."""
        v = raw_key(cell)
        if not v:
            return set(), set()
        kind = self.kind(header)
        if kind != "web":
            return {v}, set(NAME_WORD.findall(v)) if kind == "text" else set()
        for start in ("https://", "http://"):
            if v.startswith(start):
                v = v[len(start):]
                break
        v = (v[4:] if v.startswith("www.") else v).rstrip("/")
        host, path = v.split("/")[0], "/" in v
        if any(host == h or host.endswith("." + h) for h in self.hosts):
            name = v.split("/")[-1] if path else host.split(".")[0]
            whole = {v, name}
        else:
            name = host.split(".")[0]
            whole = {v, host, name}
        return whole - {""}, set(NAME_WORD.findall(name))

    # ------------------------------------------------ words in a title
    def identity_hits(self, text, own, words):
        """What checks 1 and 2 find: name words of the list, and whole values of the title's own row."""
        return self.name_words(text, words) | self.own_values(text, own)

    def name_words(self, text, words):
        known = self.engine.texts.ordinary
        return {w for w in NAME_WORD.findall(text) if len(w) >= self.set["row_word_min"] and w in words and w not in known}

    def own_values(self, text, own):
        known = self.engine.texts.ordinary
        return {v for v in own if len(v) >= self.set["own_value_min"] and v not in known and stands_whole(text, v)}

    # ------------------------------------------------ the checks on a title
    def check(self, text, own, identity, cut=False, read=False):
        """Ids of every check that fires. cut: something was cut from the text. read: the owner wrote it, for a held title."""
        if len(text) > MAX_INPUT:
            return ["title_too_long"]
        out = [i for i, rx in self.flags if rx.search(text)]
        if self.name_words(text, identity.words):
            out.append("name_word")
        if self.own_values(text, own):
            out.append("own_value")
        release = self.engine.texts.whole.get(text, {}).get("release")
        released = read or release == "always" or not cut and (release == "unchanged" or text in self.released)
        if released and any(stands_whole(text, v) for v in identity.any):
            released = False
            out.append("release_lost")
        if not released and self.engine.texts.unknown_words(text):
            out.append("unknown_word")
        return out

    def clean(self, title, own, identity, decision=None):
        """One title for one row. decision: the owner's, for a held title: None, ("out", "") or ("replace", new title)."""
        text = raw_key(title)
        flags = self.check(text, own, identity)
        action, new = decision or (None, "")
        if action == "out":
            return Cleaned("", flags, False, True)
        if action == "replace" and flags:
            new = raw_key(new)
            if len(new) > MAX_INPUT:
                raise ValueError("the replacement of a held title has more than %d characters" % MAX_INPUT)
            return Cleaned(new, flags, not self.check(new, own, identity, read=True), False)
        if not flags:
            return Cleaned(text, flags, True, False)
        if "title_too_long" in flags:
            return Cleaned("", flags, False, False)
        try:
            new = self.cut(title, own, identity.words)
        except TextTooLong:
            return Cleaned("", flags + ["text_too_long"], False, False)
        left = self.check(new, own, identity, cut=new != text)
        return Cleaned(new, flags, bool(new) and not left and "release_lost" not in flags, False)

    @staticmethod
    def best(results, decided=False):
        """One answer for a title that several rows share. results: one for each row, in order. decided: the owner has decided on it."""
        flagged = [r for r in results if r.flags or r.ruled_out]
        if not flagged:
            return results[0]
        return min(flagged, key=lambda r: (r.passed is bool(decided), len(r.text)))          # of equals, the first row

    # ------------------------------------------------ cuts
    def cut(self, title, own=(), words=()):
        """The text after every group of cuts. own: whole values of the row. words: name words of the whole list."""
        text = raw_key(title)
        if len(text) > MAX_INPUT:
            raise TextTooLong("title")
        ctx = Ctx(self.engine, text)
        for kind, steps in self.cuts:
            found = None
            if kind == "unknown":
                found = self.engine.texts.unknown_words(text)
            elif kind == "identity":
                found = self.identity_hits(text, own, words)
            if kind == "none" or found:
                text = self.engine.texts.run(steps, text, ctx, found)
        return text
