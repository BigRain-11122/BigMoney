"""The one line a tail-only harness still shows (r1545).

`smoke_test.py` keeps the LAST line of a leg's output (`splitlines()[-1]`, clipped to
80 chars).  A check that prints `[check] N/M OK` last and its reasons above therefore
survives as a count with no noun: r1544c spent a whole round unable to say WHICH two
fields of `etf_book_cut_order_gap` had drifted, even though `--check` had printed
them -- the harness had thrown the reasons away.

So the summary line itself has to carry the names of the legs that failed, while
staying byte-identical (`[check] N/M OK`) when the face is green: other readers and
greps already match on that shape.
"""

MAX_NAMES = 3
MAX_WIDTH = 80


def summary_line(fails, total, tag="check", limit=MAX_NAMES, word="OK",
                 width=MAX_WIDTH):
    """`[check] 6/8 OK` when clean; `[check] 6/8 OK | FAILED: a; b` otherwise.

    `fails` are short names (no values, no prose).  The 80-char window is enforced
    HERE, not left to callers: r2621 caught `etf_book_cut_order_gap`'s red at 81
    chars (three names plus `(+1 more)`), one over the clip -- so the harness would
    have thrown the whole reason list away again.  Names are dropped from the tail
    until the line fits; the dropped ones are counted in the `(+N more)` suffix.
    """
    head = "[%s] %d/%d %s" % (tag, total - len(fails), total, word)
    if not fails:
        return head

    def render(shown):
        if not shown:
            return head + " | FAILED: (+%d)" % len(fails)
        extra = "" if len(fails) <= len(shown) else " (+%d more)" % (len(fails) - len(shown))
        return head + " | FAILED: " + "; ".join(shown) + extra

    shown = list(fails[:limit])
    line = render(shown)
    while len(line) > width and shown:
        shown = shown[:-1]
        line = render(shown)
    return line


def selftest():
    fails = []

    def leg(ok, msg):
        if not ok:
            fails.append(msg)

    leg(summary_line([], 8) == "[check] 8/8 OK", "clean line changed shape")
    one = summary_line(["field verdict"], 8)
    leg(one == "[check] 7/8 OK | FAILED: field verdict", "one fail: %r" % one)
    two = summary_line(["field verdict", "consumer list"], 8)
    leg("field verdict" in two and "consumer list" in two, "two fails: %r" % two)
    leg(len(two) <= 80, "two fails overflow the 80-char tail window: %d" % len(two))
    many = summary_line(["a", "b", "c", "d", "e"], 8)
    leg(many.endswith("(+2 more)"), "cap: %r" % many)
    # r2621: the window is the helper's promise, not the caller's. A red whose names
    # are long enough to overflow must still fit, and must still name the first fail.
    long_red = summary_line(["field verdict", "field cut_cny", "upstream receipt",
                             "sizing provenance"], 9)
    leg(len(long_red) <= MAX_WIDTH, "long red is %d chars: %r" % (len(long_red), long_red))
    leg("field verdict" in long_red and "cut_cny" in long_red, "long red lost its names: %r" % long_red)
    leg(long_red.endswith("more)"), "long red lost the drop count: %r" % long_red)
    huge = summary_line(["x" * 60] * 3, 9)
    leg(len(huge) <= MAX_WIDTH, "huge names overflow: %d" % len(huge))
    leg("(+3)" in huge, "huge names lost the count: %r" % huge)
    leg(summary_line(["x"], 6, tag="selftest").startswith("[selftest] 5/6 OK"),
        "tag not honoured")
    for f in fails:
        print("  FAIL " + f)
    print(summary_line(fails, 6, "selftest"))
    return 0 if not fails else 1


if __name__ == "__main__":
    import sys
    sys.exit(selftest())
