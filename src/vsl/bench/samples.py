"""Benchmark and audit fixtures — **not application content**.

These six KJV passages (public domain) exist so the latency, memory, fidelity,
capture and NDI tools have short, medium and multi-verse layouts to render. They
are deliberately outside :mod:`vsl.presentation`: no shipped surface imports this
module, and the production presentation state starts on ``EMPTY_VERSE``. When a
tool wants a passage on screen it presents one of these explicitly, which is a
test action, not startup content.
"""

from __future__ import annotations

from ..presentation.models import Verse

GENESIS_1_1 = Verse(
    reference="Genesis 1:1",
    text="In the beginning God created the heaven and the earth.",
)

GENESIS_1_2 = Verse(
    reference="Genesis 1:2",
    text=(
        "And the earth was without form, and void; and darkness was upon the face of the deep. "
        "And the Spirit of God moved upon the face of the waters."
    ),
)

GENESIS_1_1_5 = Verse(
    reference="Genesis 1:1-5",
    text=(
        "In the beginning God created the heaven and the earth. "
        "And the earth was without form, and void; and darkness was upon the face of the deep. "
        "And the Spirit of God moved upon the face of the waters. "
        "And God said, Let there be light: and there was light. "
        "And God saw the light, that it was good: and God divided the light from the darkness. "
        "And God called the light Day, and the darkness he called Night. "
        "And the evening and the morning were the first day."
    ),
)

PSALM_23 = Verse(
    reference="Psalm 23:1-4",
    text=(
        "The LORD is my shepherd; I shall not want. "
        "He maketh me to lie down in green pastures: he leadeth me beside the still waters. "
        "He restoreth my soul: he leadeth me in the paths of righteousness for his name's sake. "
        "Yea, though I walk through the valley of the shadow of death, I will fear no evil: "
        "for thou art with me; thy rod and thy staff they comfort me."
    ),
)

JOHN_3_16 = Verse(
    reference="John 3:16",
    text=(
        "For God so loved the world, that he gave his only begotten Son, "
        "that whosoever believeth in him should not perish, but have everlasting life."
    ),
)

ISAIAH_40 = Verse(
    reference="Isaiah 40:28-31",
    text=(
        "Hast thou not known? hast thou not heard, that the everlasting God, the LORD, "
        "the Creator of the ends of the earth, fainteth not, neither is weary? "
        "there is no searching of his understanding. "
        "He giveth power to the faint; and to them that have no might he increaseth strength. "
        "Even the youths shall faint and be weary, and the young men shall utterly fall: "
        "But they that wait upon the LORD shall renew their strength; "
        "they shall mount up with wings as eagles; they shall run, and not be weary; "
        "and they shall walk, and not faint."
    ),
)

#: Passages offered to the bench tools, shortest first.
SAMPLE_VERSES: tuple[Verse, ...] = (
    GENESIS_1_1,
    GENESIS_1_2,
    GENESIS_1_1_5,
    PSALM_23,
    JOHN_3_16,
    ISAIAH_40,
)


def present(controller, index: int) -> None:
    """Put one fixture passage on screen for a measurement run."""

    controller.presentation.present(SAMPLE_VERSES[index])
