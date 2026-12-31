"""Patterns: what one may hold, the runaway test at loading, and the time limit during a run.

Run as a script, this file is the child process that does the runaway test. It uses the standard library only.
"""
import atexit
import json
import os
import re
import signal
import string
import subprocess
import sys
import time
import unicodedata

MAX_PATTERN = 1000        # characters
MAX_WITH = 200            # characters of a replacement
MAX_TEXT = 1000           # characters of any text a pattern runs on
SECONDS = 5               # computing time for one pattern, at loading and on one text during a run
SLOT = "{{words}}"
SAMPLE_WORDS = ("aba", "abab", "cd-e")      # made up; the first is the start of the second

_GROUP = re.compile(r"\(\?(?::|=|!|<=|<!|P<[a-z_]\w*>)")
_REPEAT = re.compile(r"[*+?]|\{\d*,?\d*\}")
_KINDS = {"w": "a", "D": "a", "S": "a", "d": "1", "s": " ", "W": "-"}
_FIXED = ("a", "a ", "at", "a-", "a/", "a, ", "(a", "1", " ", "\u00e9")
_ENDS = "!#~%;@_"


class PatternFault(ValueError):
    """The pattern may not be used. The text says why."""


class PatternTooSlow(RuntimeError):
    """A pattern ran over the limit during a run. Holds the id of the pattern and never the text."""


# ---------------------------------------------------------------- reading a pattern from left to right
def tokens(p):
    """[(kind, value)]: letter (a plain character), mark (an escaped one), set (a character class), kind (such as \\w), other."""
    out, i = [], 0
    while i < len(p):
        c = p[i]
        if c == "\\":
            n = p[i + 1:i + 2]
            if n.isdigit():
                raise PatternFault("holds a back-reference")
            if n in _KINDS and n:
                out.append(("kind", n))
            elif n in ("b", "B", "A", "Z"):
                out.append(("other", n))
            elif n in ("x", "u") and re.fullmatch(r"[0-9a-fA-F]+", p[i + 2:i + 2 + (2 if n == "x" else 4)]):
                size = 2 if n == "x" else 4
                out.append(("mark", chr(int(p[i + 2:i + 2 + size], 16))))
                i += size
            else:
                out.append(("mark", {"t": "\t", "n": "\n", "r": "\r"}.get(n, n)))
            i += 2
        elif c == "[":
            j = i + 1
            if p[j:j + 1] == "^":
                j += 1
            if p[j:j + 1] == "]":
                j += 1
            while j < len(p) and p[j] != "]":
                j += 2 if p[j] == "\\" else 1
            out.append(("set", p[i:j + 1]))
            i = j + 1
        elif c == "(" and p[i + 1:i + 2] == "?":
            m = _GROUP.match(p, i)
            if not m:
                raise PatternFault("holds a flag, a back-reference, a condition or another special group that is not allowed")
            out.append(("other", m.group()))
            i = m.end()
        else:
            m = _REPEAT.match(p, i)
            if m and m.group() != "{}" and out:
                i = m.end()
                if p[i:i + 1] == "+":
                    raise PatternFault("holds a repeat followed by '+', which older versions of Python do not know")
                if p[i:i + 1] == "?":
                    i += 1
                out.append(("repeat", m.group()))
            else:
                out.append(("other" if c in "^$()|." else "letter", c))
                i += 1
    return out


def check(p):
    """Refuse a pattern that breaks a written rule. Returns the compiled pattern, with sample words in the slot."""
    if not p:
        raise PatternFault("is empty")
    if len(p) > MAX_PATTERN:
        raise PatternFault("has more than %d characters" % MAX_PATTERN)
    if unicodedata.normalize("NFC", p) != p:
        raise PatternFault("holds a letter and its accent as two characters, which could never match")
    q = fill(p, SAMPLE_WORDS)
    for kind, v in tokens(q):
        if kind == "set":
            v = re.sub(r"\\.", "", v)
        if kind in ("letter", "mark", "set") and v != v.lower():
            raise PatternFault("holds a capital letter, which could never match text in lower case")
    try:
        return re.compile(q)
    except (re.error, OverflowError) as e:
        raise PatternFault("does not compile: %s" % e)


def choice(words):
    """The words as one bracketed choice: longest first, then in alphabetical order, special characters made safe."""
    return "(?:%s)" % "|".join(re.escape(w) for w in sorted(set(words), key=lambda w: (-len(w), w)))


def fill(p, words):
    return p.replace(SLOT, choice(words)) if SLOT in p else p


# ---------------------------------------------------------------- the test texts
def _first_accepted(cls):
    rx = re.compile(cls)
    marks = [chr(n) for n in range(33, 127) if not chr(n).isalnum() and chr(n) != "-"]
    for c in string.ascii_lowercase + string.digits + " -" + "".join(marks):
        if rx.match(c):
            return c
    return ""


def own_pieces(p):
    """The pieces made from the pattern itself: its signs, every ordered pair of them, and its runs of letters."""
    signs, runs, run = [], [], ""
    for kind, v in tokens(p) + [("other", "")]:
        if kind == "letter" and v.isalpha():
            run += v
        elif run:
            runs.append(run[:20])
            run = ""
        sign = {"letter": v, "mark": v, "kind": _KINDS.get(v, "")}.get(kind, "")
        if kind == "set":
            sign = _first_accepted(v)
        elif kind == "other" and v == ".":
            sign = "a"
        if sign:
            signs.append(sign)
    signs = list(dict.fromkeys(signs))[:12]
    return signs + [a + b for a in signs for b in signs if a != b] + list(dict.fromkeys(runs))[:20]


def end_sign(p):
    return next((c for c in _ENDS if c not in p), "`")


def _texts(piece, size, end):
    t = (piece * (size // len(piece) + 1))[:size]
    return t, t[:-1] + end


def sample_texts(p):
    """[(piece, text)] in the fixed order. The longest text of the piece that takes most time is added while measuring."""
    end, out = end_sign(p), []
    for pieces, sizes in ((_FIXED, (30, 200, 1000)), (own_pieces(p), (30, 200))):
        for piece in pieces:
            for size in sizes:
                out += [(piece, t) for t in _texts(piece, size, end)]
    return out


# ---------------------------------------------------------------- the runaway test, in a child process
class _Over(Exception):
    pass


def _measure(p):
    """Seconds of computing time on all test texts, or None if the limit is passed."""
    def over(*_):
        raise _Over()

    signal.signal(signal.SIGPROF, over)
    rx, start = re.compile(p), time.process_time()
    signal.setitimer(signal.ITIMER_PROF, SECONDS)
    try:
        picked, worst = "", -1.0
        for piece, text in sample_texts(p):
            t = time.process_time()
            for _ in rx.finditer(text):
                pass
            t = time.process_time() - t
            if t > worst:
                picked, worst = piece, t
        for text in _texts(picked, MAX_TEXT, end_sign(p)):
            for _ in rx.finditer(text):
                pass
        return time.process_time() - start
    except _Over:
        return None
    finally:
        signal.setitimer(signal.ITIMER_PROF, 0)


def runaway_test(patterns, known=None):
    """{pattern: seconds, or None for a runaway}. known: results from before, on this Python and this file."""
    known = {} if known is None else known
    todo = [p for p in dict.fromkeys(patterns) if p not in known]
    n = min(len(todo), os.cpu_count() or 1)
    jobs = []
    for i in range(n):
        part = todo[i::n]
        job = subprocess.Popen([sys.executable, "-I", "-B", os.path.abspath(__file__)], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, universal_newlines=True)
        job.stdin.write(json.dumps(part))
        job.stdin.close()
        jobs.append((part, job))
    for part, job in jobs:
        got = json.loads(job.stdout.read() or "[]")
        job.stdout.close()
        if job.wait() or len(got) != len(part):
            raise RuntimeError("the test of the patterns did not finish")
        known.update(zip(part, got))
    return {p: known[p] for p in patterns}


# ---------------------------------------------------------------- the limit during a run
class Clock:
    """One timer for the process. It ticks once for each second of computing time. If the same match call is still
    running after five ticks, the run stops with the id of the pattern."""

    def __init__(self):
        self.calls, self.seen, self.still, self.busy, self.now = 0, -1, 0, False, ""
        self.spent = None          # a dict here makes it add up the time for each pattern

    def start(self):
        signal.signal(signal.SIGPROF, self._tick)
        signal.setitimer(signal.ITIMER_PROF, 1, 1)
        atexit.register(self.stop)     # a tick while Python shuts down would end the process with a false exit code

    def stop(self):
        signal.setitimer(signal.ITIMER_PROF, 0)

    def _tick(self, *_):
        self.still = self.still + 1 if self.busy and self.calls == self.seen else 0
        self.seen = self.calls
        if self.still >= SECONDS:
            self.still = 0
            raise PatternTooSlow("the pattern %s needed more than %d seconds on one text" % (self.now, SECONDS))


class Rx:
    """A compiled pattern with an id. Every match call goes through the clock."""
    __slots__ = ("id", "rx", "clock")

    def __init__(self, id, pattern, clock):
        self.id, self.rx, self.clock = id, re.compile(pattern), clock

    def _call(self, fn, arg):
        c = self.clock
        c.now, c.busy = self.id, True
        c.calls += 1
        start = time.perf_counter() if c.spent is not None else 0
        try:
            return fn(arg)
        finally:
            c.busy = False
            if c.spent is not None:
                c.spent[self.id] = c.spent.get(self.id, 0) + time.perf_counter() - start

    def search(self, text):
        return self._call(self.rx.search, text)

    def finditer(self, text):
        it = self.rx.finditer(text)
        while True:
            m = self._call(lambda i: next(i, None), it)
            if m is None:
                return
            yield m


if __name__ == "__main__":
    print(json.dumps([_measure(p) for p in json.loads(sys.stdin.read())]))
