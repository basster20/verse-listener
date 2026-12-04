"""Chapter-anchored continuous Scripture follow.

The existing navigation service remains the authoritative cursor and the
existing presentation service remains the only publisher.  This package only
parses reading declarations and aligns transcript text against the declared
chapter.
"""

from .declarations import ReadingDeclaration, has_reading_intent, parse_declaration
from .engine import ChapterFollow

__all__ = [
    "ChapterFollow",
    "ReadingDeclaration",
    "has_reading_intent",
    "parse_declaration",
]
