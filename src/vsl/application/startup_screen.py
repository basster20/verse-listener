"""Randomised, contrast-aware startup wallpaper selection.

The startup surface must feel finished before the speech engine is ready.  This
module owns the small amount of state that makes that possible and exposes it to
QML as one Qt object:

* discover every supported image in ``assets/backgrounds/startup`` (no
  individual wallpaper name is compiled into the application);
* validate the files cheaply at thumbnail size, so corrupt or unreadable
  candidates never reach the screen;
* choose one wallpaper for this launch, avoiding the previous launch's choice
  when another valid candidate exists;
* analyse only the selected image, at preview resolution, to choose a text
  colour and a restrained local scrim that satisfy WCAG contrast targets;
* cache the analysis beside the last selection, keyed by the file fingerprint.

The screen is an overlay owned by the existing operator window.  There is no
second window, controller, process or timer in this module.
"""

from __future__ import annotations

import json
import math
import os
import random
import time
from pathlib import Path
from typing import Iterable

from PySide6.QtCore import Property, QObject, QSize, Qt, Signal, Slot
from PySide6.QtGui import QImage, QImageReader

SCHEMA_VERSION = 2
TREATMENT_VERSION = 2
SUPPORTED_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".webp", ".bmp"})

# The regions are fractions of the cover-cropped 16:9/4:3/16:10 frame.  They
# correspond to the QML composition: brand upper-left, headline and supporting
# sentence lower-left, loading indicator along the bottom.
TEXT_REGIONS = {
    "brand": (0.045, 0.035, 0.330, 0.145),
    "headline": (0.050, 0.450, 0.585, 0.735),
    "supporting": (0.050, 0.700, 0.500, 0.825),
    "status": (0.045, 0.835, 0.455, 0.955),
}
TARGETS = {
    "brand": 3.0,
    "headline": 3.0,
    "supporting": 4.5,
    "status": 4.5,
}
ANALYSIS_ASPECTS = ((16, 9), (4, 3))
ANALYSIS_WIDTH = 360
SCALED_VALIDATION_WIDTH = 64

LIGHT_TEXT = {
    "primary": "#FFF8EF",
    "secondary": "#F0E2CE",
}
DARK_TEXT = {
    "primary": "#1B1410",
    "secondary": "#3C2B20",
}
DARK_SCRIM = "#0B0908"
LIGHT_SCRIM = "#FFF8EF"
ACCENT_CANDIDATES = {
    "light": ("#FF6600", "#FF8A3D", "#FFB067"),
    "dark": ("#FF6600", "#D95300", "#A83A00", "#8A2E00"),
}
FALLBACK_SCRIM = "#0B0908"
FALLBACK_TREATMENT = {
    "version": TREATMENT_VERSION,
    "text_tone": "light",
    "overlay_tone": "dark",
    "overlay_alpha": 0.38,
    "primary": "#FFF8EF",
    "secondary": "#F0E2CE",
    "accent": "#FF6600",
    "accent_text": "#1A120B",
    "scrim": "#610B0908",
    "scrim_soft": "#360B0908",
    "scrim_transparent": "#000B0908",
    "tint": "#0F0B0908",
    "contrast": {
        "brand": 17.64,
        "headline": 17.64,
        "supporting": 14.58,
        "status": 14.58,
        "accent": 6.33,
    },
}

_CHANNEL_LUT = tuple(
    (value / 255.0) / 12.92
    if (value / 255.0) <= 0.04045
    else (((value / 255.0) + 0.055) / 1.055) ** 2.4
    for value in range(256)
)


def relative_luminance(colour: str) -> float:
    """Return WCAG relative luminance for an ``#RRGGBB`` colour."""

    red, green, blue = _rgb(colour)
    channels = []
    for value in (red, green, blue):
        channel = value / 255.0
        channels.append(
            channel / 12.92
            if channel <= 0.04045
            else ((channel + 0.055) / 1.055) ** 2.4
        )
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast_ratio(foreground: str, background: str) -> float:
    """Return the WCAG contrast ratio between two opaque colours."""

    first = relative_luminance(foreground)
    second = relative_luminance(background)
    lighter, darker = max(first, second), min(first, second)
    return (lighter + 0.05) / (darker + 0.05)


def _rgb(colour: str) -> tuple[int, int, int]:
    value = str(colour or "").strip().lstrip("#")
    if len(value) == 8:
        value = value[2:]
    if len(value) != 6:
        raise ValueError(f"expected #RRGGBB or #AARRGGBB, got {colour!r}")
    return tuple(int(value[index:index + 2], 16) for index in (0, 2, 4))


def _argb(colour: str, alpha: float) -> str:
    red, green, blue = _rgb(colour)
    alpha_byte = max(0, min(255, int(round(alpha * 255))))
    return f"#{alpha_byte:02X}{red:02X}{green:02X}{blue:02X}"


def _cover_crop(image: QImage, width: int, height: int) -> QImage:
    """Crop a thumbnail to the requested aspect without stretching it."""

    target = width / height
    current = image.width() / image.height()
    if abs(current - target) < 0.001:
        return image
    if current > target:
        crop_width = max(1, int(round(image.height() * target)))
        left = max(0, (image.width() - crop_width) // 2)
        return image.copy(left, 0, crop_width, image.height())
    crop_height = max(1, int(round(image.width() / target)))
    top = max(0, (image.height() - crop_height) // 2)
    return image.copy(0, top, image.width(), crop_height)


def _read_thumbnail(path: Path, width: int) -> QImage:
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if not size.isValid() or size.width() <= 0 or size.height() <= 0:
        raise ValueError("image dimensions are unavailable")
    scaled_width = max(1, min(width, size.width()))
    scaled_height = max(1, int(round(size.height() * scaled_width / size.width())))
    reader.setScaledSize(QSize(scaled_width, scaled_height))
    image = reader.read()
    if image.isNull():
        raise ValueError(reader.errorString() or "image could not be decoded")
    return image.convertToFormat(QImage.Format_RGB32)


def _validate_image(path: Path) -> bool:
    """Decode a tiny version so corrupt files are ignored without full decoding."""

    try:
        image = _read_thumbnail(path, SCALED_VALIDATION_WIDTH)
    except (OSError, ValueError):
        return False
    return not image.isNull() and image.width() > 0 and image.height() > 0


def _region_samples(image: QImage) -> dict[str, list[tuple[int, int, int]]]:
    width, height = image.width(), image.height()
    step = max(1, int(round(min(width, height) / 110.0)))
    line_stride = image.bytesPerLine()
    pixels = image.constBits().tobytes()
    samples: dict[str, list[tuple[int, int, int]]] = {}
    for name, (left, top, right, bottom) in TEXT_REGIONS.items():
        x0, x1 = int(left * width), int(right * width)
        y0, y1 = int(top * height), int(bottom * height)
        rows: list[tuple[int, int, int]] = []
        for y in range(max(0, y0), min(height, y1), step):
            row = y * line_stride
            for x in range(max(0, x0), min(width, x1), step):
                offset = row + x * 4
                rows.append((pixels[offset + 2], pixels[offset + 1], pixels[offset]))
        samples[name] = rows
    return samples


def _composited_luminances(
    samples: Iterable[tuple[int, int, int]], overlay: str, alpha: float
) -> list[float]:
    overlay_r, overlay_g, overlay_b = _rgb(overlay)
    keep = 1.0 - alpha
    overlay_r *= alpha
    overlay_g *= alpha
    overlay_b *= alpha
    luminances: list[float] = []
    for red, green, blue in samples:
        blended_r = int(red * keep + overlay_r + 0.5)
        blended_g = int(green * keep + overlay_g + 0.5)
        blended_b = int(blue * keep + overlay_b + 0.5)
        luminances.append(
            0.2126 * _CHANNEL_LUT[blended_r]
            + 0.7152 * _CHANNEL_LUT[blended_g]
            + 0.0722 * _CHANNEL_LUT[blended_b]
        )
    luminances.sort()
    return luminances


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    index = max(0, min(len(values) - 1, int(round(fraction * (len(values) - 1)))))
    return values[index]


def _contrast_from_luminance(foreground: float, background: float) -> float:
    lighter, darker = max(foreground, background), min(foreground, background)
    return (lighter + 0.05) / (darker + 0.05)


def _analyse_samples(
    samples_by_aspect: dict[str, dict[str, list[tuple[int, int, int]]]],
) -> dict:
    """Pick the text tone and the lowest scrim alpha that clears every target."""

    alphas = (0.0, 0.16, 0.30, 0.44, 0.56, 0.68, 0.76)
    best: dict | None = None
    for text_tone, text_colours, scrim in (
        ("light", LIGHT_TEXT, DARK_SCRIM),
        ("dark", DARK_TEXT, LIGHT_SCRIM),
    ):
        foreground_primary = relative_luminance(text_colours["primary"])
        foreground_secondary = relative_luminance(text_colours["secondary"])
        for alpha in alphas:
            region_values: dict[str, tuple[float, float]] = {}
            for regions in samples_by_aspect.values():
                for name, samples in regions.items():
                    values = _composited_luminances(samples, scrim, alpha)
                    low = _percentile(values, 0.10)
                    high = _percentile(values, 0.90)
                    previous = region_values.get(name)
                    region_values[name] = (
                        min(low, previous[0]) if previous else low,
                        max(high, previous[1]) if previous else high,
                    )
            # For light text the brightest part of the region is the worst case;
            # for dark text the darkest part is.
            contrast = {
                name: _contrast_from_luminance(
                    foreground_primary,
                    high if text_tone == "light" else low,
                )
                for name, (low, high) in region_values.items()
            }
            contrast_supporting = min(
                _contrast_from_luminance(
                    foreground_secondary, high if text_tone == "light" else low
                )
                for low, high in region_values.values()
            )
            accent_candidates = ACCENT_CANDIDATES[text_tone]
            accent = accent_candidates[0]
            accent_contrast = 0.0
            for candidate in accent_candidates:
                foreground_accent = relative_luminance(candidate)
                candidate_contrast = min(
                    _contrast_from_luminance(
                        foreground_accent, high if text_tone == "light" else low
                    )
                    for low, high in region_values.values()
                )
                if candidate_contrast >= 3.0:
                    accent = candidate
                    accent_contrast = candidate_contrast
                    break
                if candidate_contrast > accent_contrast:
                    accent_contrast = candidate_contrast
            score = min(
                contrast["brand"] / TARGETS["brand"],
                contrast["headline"] / TARGETS["headline"],
                contrast_supporting / TARGETS["supporting"],
                contrast["status"] / TARGETS["status"],
                accent_contrast / 3.0,
            )
            candidate = {
                "text_tone": text_tone,
                "overlay_tone": "dark" if text_tone == "light" else "light",
                "overlay_alpha": alpha,
                "scrim": scrim,
                "accent": accent,
                "score": score,
                "meets": (
                    contrast["brand"] >= TARGETS["brand"]
                    and contrast["headline"] >= TARGETS["headline"]
                    and contrast_supporting >= TARGETS["supporting"]
                    and contrast["status"] >= TARGETS["status"]
                    and accent_contrast >= 3.0
                ),
                "contrast": {
                    "brand": contrast["brand"],
                    "headline": contrast["headline"],
                    "supporting": contrast_supporting,
                    "status": contrast["status"],
                    "accent": accent_contrast,
                },
            }
            if best is None:
                best = candidate
                continue
            # Prefer the smallest scrim that passes.  If neither passes, prefer
            # the treatment with the strongest worst-case contrast.
            if candidate["meets"] != best["meets"]:
                if candidate["meets"]:
                    best = candidate
                continue
            if candidate["meets"]:
                if (candidate["overlay_alpha"], -candidate["score"]) < (
                    best["overlay_alpha"], -best["score"]
                ):
                    best = candidate
            elif candidate["score"] > best["score"]:
                best = candidate
    assert best is not None
    alpha = float(best["overlay_alpha"])
    text = LIGHT_TEXT if best["text_tone"] == "light" else DARK_TEXT
    accent = best["accent"]
    accent_text = (
        "#1A120B"
        if contrast_ratio("#1A120B", accent) >= contrast_ratio("#FFFFFF", accent)
        else "#FFFFFF"
    )
    return {
        "version": TREATMENT_VERSION,
        "text_tone": best["text_tone"],
        "overlay_tone": best["overlay_tone"],
        "overlay_alpha": alpha,
        "primary": text["primary"],
        "secondary": text["secondary"],
        "accent": accent,
        "accent_text": accent_text,
        "scrim": _argb(best["scrim"], alpha),
        "scrim_soft": _argb(best["scrim"], alpha * 0.58),
        "scrim_transparent": _argb(best["scrim"], 0.0),
        "tint": _argb(best["scrim"], min(0.12, alpha * 0.22)),
        "contrast": {key: round(value, 2) for key, value in best["contrast"].items()},
    }


def _analyse_image(path: Path) -> tuple[dict, int, int]:
    decode_started = time.perf_counter_ns()
    image = _read_thumbnail(path, ANALYSIS_WIDTH)
    decode_ms = int((time.perf_counter_ns() - decode_started) / 1_000_000)
    analysis_started = time.perf_counter_ns()
    samples_by_aspect: dict[str, dict[str, list[tuple[int, int, int]]]] = {}
    for width, height in ANALYSIS_ASPECTS:
        cropped = _cover_crop(image, width, height)
        samples_by_aspect[f"{width}:{height}"] = _region_samples(cropped)
    treatment = _analyse_samples(samples_by_aspect)
    analysis_ms = int((time.perf_counter_ns() - analysis_started) / 1_000_000)
    return treatment, decode_ms, analysis_ms


class StartupScreen(QObject):
    """The single QML-facing startup wallpaper model."""

    changed = Signal()

    def __init__(
        self,
        wallpaper_dir: Path,
        preference_path: Path,
        parent: QObject | None = None,
        *,
        rng: random.Random | None = None,
    ) -> None:
        super().__init__(parent)
        self._wallpaper_dir = Path(wallpaper_dir)
        self._preference_path = Path(preference_path)
        self._rng = rng or random.SystemRandom()
        self._created_ns = time.perf_counter_ns()
        self._state: dict = {}
        self._wallpaper: Path | None = None
        self._wallpaper_name = ""
        self._wallpaper_source = ""
        self._fallback = True
        self._wallpaper_count = 0
        self._treatment = dict(FALLBACK_TREATMENT)
        self._cache_hit = False
        self._analysis_failed = False
        self._last_error = ""
        self._discovery_ms = 0
        self._selection_ms = 0
        self._decode_ms = 0
        self._analysis_ms = 0
        self._first_frame_ms = -1
        self._wallpaper_decoded_ms = -1
        self._load_state()
        self._discover_select_and_analyse()

    # ------------------------------------------------------------- properties

    @Property(str, notify=changed)
    def wallpaperSource(self) -> str:
        return self._wallpaper_source

    @Property(str, notify=changed)
    def wallpaperName(self) -> str:
        return self._wallpaper_name

    @Property(bool, notify=changed)
    def fallback(self) -> bool:
        return self._fallback

    @Property(int, notify=changed)
    def wallpaperCount(self) -> int:
        return self._wallpaper_count

    @Property(str, notify=changed)
    def brandColor(self) -> str:
        return self._treatment["primary"]

    @Property(str, notify=changed)
    def headlineColor(self) -> str:
        return self._treatment["primary"]

    @Property(str, notify=changed)
    def supportingColor(self) -> str:
        return self._treatment["secondary"]

    @Property(str, notify=changed)
    def statusColor(self) -> str:
        return self._treatment["secondary"]

    @Property(str, notify=changed)
    def accentColor(self) -> str:
        return self._treatment["accent"]

    @Property(str, notify=changed)
    def accentTextColor(self) -> str:
        return self._treatment["accent_text"]

    @Property(str, notify=changed)
    def scrimColor(self) -> str:
        return self._treatment["scrim_soft"]

    @Property(str, notify=changed)
    def scrimStrongColor(self) -> str:
        return self._treatment["scrim"]

    @Property(str, notify=changed)
    def scrimTransparentColor(self) -> str:
        return self._treatment["scrim_transparent"]

    @Property(str, notify=changed)
    def tintColor(self) -> str:
        return self._treatment["tint"]

    @Property(str, notify=changed)
    def textTone(self) -> str:
        return self._treatment["text_tone"]

    @Property(float, notify=changed)
    def overlayAlpha(self) -> float:
        return float(self._treatment["overlay_alpha"])

    @Property(dict, notify=changed)
    def contrast(self) -> dict:
        return dict(self._treatment["contrast"])

    @Property(bool, notify=changed)
    def cacheHit(self) -> bool:
        return self._cache_hit

    @Property(bool, notify=changed)
    def analysisFailed(self) -> bool:
        return self._analysis_failed

    @Property(str, notify=changed)
    def lastError(self) -> str:
        return self._last_error

    @Property(int, notify=changed)
    def discoveryMs(self) -> int:
        return self._discovery_ms

    @Property(int, notify=changed)
    def selectionMs(self) -> int:
        return self._selection_ms

    @Property(int, notify=changed)
    def decodeMs(self) -> int:
        return self._decode_ms

    @Property(int, notify=changed)
    def analysisMs(self) -> int:
        return self._analysis_ms

    @Property(int, notify=changed)
    def firstFrameMs(self) -> int:
        return self._first_frame_ms

    @Property(int, notify=changed)
    def wallpaperDecodedMs(self) -> int:
        return self._wallpaper_decoded_ms

    @Property(str, constant=True)
    def preferencePath(self) -> str:
        return str(self._preference_path)

    # --------------------------------------------------------------- actions

    @Slot()
    def markFirstFrame(self) -> None:
        """Record the first frame Qt actually swapped, once."""

        if self._first_frame_ms >= 0:
            return
        self._first_frame_ms = int(
            (time.perf_counter_ns() - self._created_ns) / 1_000_000
        )
        self.changed.emit()

    @Slot()
    def noteWallpaperDecoded(self) -> None:
        """Record when QML finished decoding the selected wallpaper."""

        if self._wallpaper_decoded_ms >= 0:
            return
        self._wallpaper_decoded_ms = int(
            (time.perf_counter_ns() - self._created_ns) / 1_000_000
        )
        self.changed.emit()

    @Slot()
    def refresh(self) -> None:
        """Re-run discovery and selection (useful after an asset change)."""

        self._load_state()
        self._discover_select_and_analyse()

    def flush(self) -> None:
        self._save_state()

    # ------------------------------------------------------------- internals

    def _load_state(self) -> None:
        self._state = {
            "schema_version": SCHEMA_VERSION,
            "last_wallpaper": "",
            "treatments": {},
        }
        try:
            raw = json.loads(self._preference_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
            self._last_error = f"Startup preferences could not be read: {error}"
            return
        if not isinstance(raw, dict):
            return
        last = raw.get("last_wallpaper")
        if isinstance(last, str):
            self._state["last_wallpaper"] = last
        treatments = raw.get("treatments")
        version = raw.get("schema_version", 1)
        if isinstance(treatments, dict) and isinstance(version, int) and version >= 2:
            self._state["treatments"] = {
                str(key): value for key, value in treatments.items()
                if isinstance(value, dict)
            }

    def _save_state(self) -> None:
        try:
            self._preference_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self._preference_path.with_name(
                self._preference_path.name + ".tmp"
            )
            payload = {
                "schema_version": SCHEMA_VERSION,
                "last_wallpaper": self._state.get("last_wallpaper", ""),
                "treatments": self._state.get("treatments", {}),
            }
            with temporary.open("w", encoding="utf-8", newline="\n") as handle:
                json.dump(payload, handle, indent=2, sort_keys=True)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self._preference_path)
        except OSError as error:
            self._last_error = f"Startup preferences could not be saved: {error}"

    def _discover(self) -> list[dict]:
        found: list[dict] = []
        if not self._wallpaper_dir.is_dir():
            return found
        for path in sorted(self._wallpaper_dir.rglob("*")):
            if not path.is_file() or path.name.startswith("."):
                continue
            if path.suffix.lower() not in SUPPORTED_SUFFIXES:
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            if not _validate_image(path):
                continue
            found.append({
                "name": path.relative_to(self._wallpaper_dir).as_posix(),
                "path": path,
                "fingerprint": f"{stat.st_size}:{stat.st_mtime_ns}",
            })
        return found

    def _discover_select_and_analyse(self) -> None:
        started = time.perf_counter_ns()
        candidates = self._discover()
        self._wallpaper_count = len(candidates)
        self._discovery_ms = int((time.perf_counter_ns() - started) / 1_000_000)
        if not candidates:
            self._apply_fallback("No usable startup wallpaper was found.")
            self.changed.emit()
            return

        last = str(self._state.get("last_wallpaper") or "")
        pool = candidates
        if len(candidates) > 1 and last:
            pool = [item for item in candidates if item["name"] != last]
            if not pool:
                pool = candidates
        selection_started = time.perf_counter_ns()
        chosen = self._rng.choice(pool)
        self._selection_ms = int(
            (time.perf_counter_ns() - selection_started) / 1_000_000
        )
        self._wallpaper = chosen["path"]
        self._wallpaper_name = chosen["name"]
        self._wallpaper_source = chosen["path"].as_uri()
        self._fallback = False
        self._cache_hit = False
        self._analysis_failed = False
        self._state["last_wallpaper"] = chosen["name"]
        cached = self._state.get("treatments", {}).get(chosen["name"])
        if (
            isinstance(cached, dict)
            and cached.get("fingerprint") == chosen["fingerprint"]
            and isinstance(cached.get("treatment"), dict)
        ):
            treatment = cached["treatment"]
            if self._valid_treatment(treatment):
                self._treatment = dict(treatment)
                self._cache_hit = True
                self._save_state()
                self.changed.emit()
                return

        try:
            treatment, decode_ms, analysis_ms = _analyse_image(chosen["path"])
        except (OSError, ValueError, RuntimeError) as error:
            self._analysis_failed = True
            self._last_error = f"Wallpaper contrast analysis failed: {error}"
            treatment = dict(FALLBACK_TREATMENT)
            decode_ms = 0
            analysis_ms = 0
        self._decode_ms = decode_ms
        self._treatment = treatment
        self._analysis_ms = analysis_ms
        if not self._analysis_failed:
            self._state.setdefault("treatments", {})[chosen["name"]] = {
                "fingerprint": chosen["fingerprint"],
                "treatment": treatment,
            }
        self._save_state()
        self.changed.emit()

    def _apply_fallback(self, reason: str) -> None:
        self._wallpaper = None
        self._wallpaper_name = ""
        self._wallpaper_source = ""
        self._fallback = True
        self._cache_hit = False
        self._analysis_failed = False
        self._last_error = reason
        self._treatment = dict(FALLBACK_TREATMENT)
        self._decode_ms = 0
        self._analysis_ms = 0

    @staticmethod
    def _valid_treatment(treatment: dict) -> bool:
        required = (
            "version", "text_tone", "overlay_tone", "overlay_alpha", "primary",
            "secondary", "accent", "accent_text", "scrim", "scrim_soft",
            "scrim_transparent", "tint", "contrast",
        )
        if any(key not in treatment for key in required):
            return False
        if treatment.get("version") != TREATMENT_VERSION:
            return False
        try:
            float(treatment["overlay_alpha"])
            for colour in (
                treatment["primary"], treatment["secondary"],
                treatment["accent"], treatment["accent_text"], treatment["scrim"],
                treatment["scrim_soft"], treatment["scrim_transparent"],
                treatment["tint"],
            ):
                _rgb(colour)
            float(treatment["contrast"]["headline"])
        except (TypeError, ValueError, KeyError):
            return False
        return True
