"""Reading JSON and CSV files strictly. Only the reading is here; writing, staging and the lock come later."""
import csv
import io
import json
import os
import re

MAX_BYTES, MAX_ROWS, MAX_CELL = 5000000, 50000, 2000
CONTROL = re.compile("[\x00-\x1f\x7f\x85\u2028\u2029]")


class FileFault(ValueError):
    """What is wrong with a file, as (place, text) pairs."""

    def __init__(self, *found):
        super().__init__("; ".join("%s: %s" % f for f in found))
        self.found = list(found)


def read_text(path):
    if os.path.islink(path):
        raise FileFault(("", "is a link. Put the file itself here"))
    if os.path.getsize(path) > MAX_BYTES:
        raise FileFault(("", "is over 5 MB"))
    with open(path, "rb") as f:
        try:
            return f.read().decode("utf-8-sig")
        except UnicodeDecodeError:
            raise FileFault(("", "is not UTF-8"))


def read_json(path):
    repeated = []

    def pairs(items):
        out = {}
        for k, v in items:
            if k in out:
                repeated.append((k, "this key is there twice"))
            out[k] = v
        return out

    def no_number(x):
        raise ValueError("%s is no number" % x)

    try:
        out = json.loads(read_text(path), object_pairs_hook=pairs, parse_constant=no_number)
    except (ValueError, RecursionError) as e:
        if isinstance(e, FileFault):
            raise
        raise FileFault(("", "is not valid JSON: %s" % e))
    if repeated:
        raise FileFault(*repeated)
    return out


def read_csv(path, columns):
    """The rows as dicts, each with its line number under the key 0."""
    rows, bad = [], []
    reader = csv.reader(io.StringIO(read_text(path), newline=""), strict=True)
    try:
        columns_found = next(reader, None)
        if columns_found != list(columns):
            raise FileFault(("line 1", "the header must be exactly: " + ",".join(columns)))
        for cells in reader:
            at = "line %d" % reader.line_num
            if len(cells) != len(columns_found) or not any(cells):
                bad.append((at, "is blank or has a wrong number of cells"))
                continue
            for name, c in zip(columns_found, cells):
                if len(c) > MAX_CELL:
                    bad.append((at + ", " + name, "is longer than %d characters" % MAX_CELL))
                elif CONTROL.search(c):
                    bad.append((at + ", " + name, "holds a line break or a control character"))
                elif c != c.strip():
                    bad.append((at + ", " + name, "starts or ends with a space"))
                elif c[:1] in ("=", "+", "-", "@"):
                    bad.append((at + ", " + name, "starts with a sign that a spreadsheet reads as a formula"))
            rows.append(dict(zip(columns_found, cells)))
            rows[-1][0] = reader.line_num
    except csv.Error as e:
        raise FileFault(("line %d" % reader.line_num, "is not valid CSV: %s" % e))
    if len(rows) > MAX_ROWS:
        bad.append(("", "has more than %d rows" % MAX_ROWS))
    if bad:
        raise FileFault(*bad)
    return rows
