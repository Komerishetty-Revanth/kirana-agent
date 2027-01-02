"""The speech provider interface.

A transcript is text plus where it came from. Confidence is kept when the engine gives one;
the browser provider does not, so it is None there and nothing is guessed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

SUPPORTED_LANGS = ("en", "hi", "te")


class SpeechError(Exception):
    """A provider cannot produce a transcript. The message is safe to show the user."""


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str | None
    confidence: float | None
    provider: str


class SpeechProvider(Protocol):
    name: str

    def transcribe(self, text: str | None = None, audio: bytes | None = None,
                   language: str | None = None) -> Transcript:
        """Return the words that were heard. Raise SpeechError when nothing usable came back."""
        ...