"""Java: the top-level types of a file.

An Android app is often part Java, part Kotlin, and the two share packages and imports. So
Java has no reader of its own: the Kotlin reader (kotlin.py) takes both, and asks here what
a Java line declares. As in Kotlin, a class is the unit: its members are not declarations.
"""

import re

from thennow.lang.layout import Head

EXTS = (".java",)
_HEAD = re.compile(
    r"^\s*((?:@[\w.]+(?:\([^()]*\))?\s+)*)"
    r"((?:(?:public|protected|private|abstract|final|static|sealed|non-sealed|strictfp)\s+)*)"
    r"(class|interface|enum|record|@interface)\b\s*(\w+)(.*)")


def parse(line: str, index: int) -> Head | None:
    m = _HEAD.match(line)
    if m is None:
        return None
    return Head(index, m.group(3), m.group(4), m.group(1) + m.group(2), m.group(5))
