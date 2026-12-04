"""Font fallback resolution."""

from __future__ import annotations

from vsl.themes.fonts import resolve_family

AVAILABLE = ["Figtree", "Georgia", "Segoe UI", "DejaVu Sans"]


def test_installed_family_is_kept() -> None:
    assert resolve_family("Georgia", AVAILABLE) == "Georgia"


def test_case_insensitive_match_returns_platform_casing() -> None:
    assert resolve_family("georgia", AVAILABLE) == "Georgia"


def test_missing_family_falls_back_deterministically() -> None:
    assert resolve_family("Comic Papyrus", AVAILABLE) == "Figtree"


def test_empty_family_falls_back() -> None:
    assert resolve_family("", AVAILABLE) == "Figtree"


def test_fallback_chain_skips_missing_candidates() -> None:
    available = ["Arial", "DejaVu Sans"]
    assert resolve_family("Nope", available) == "DejaVu Sans"


def test_unknown_platform_still_returns_something() -> None:
    assert resolve_family("Nope", ["SomeFont"]) == "SomeFont"
