"""Speech providers the app knows about.

browser: the browser or phone recognises speech (Web Speech API) and sends the words. This is
    the only provider that works today. The server checks the words and the language.
server:  an engine on this computer. It is listed as unavailable until an engine is installed
    and tested here. The project does not claim offline speech recognition until then.
"""

from __future__ import annotations

import os

from .base import SUPPORTED_LANGS, SpeechError, SpeechProvider, Transcript

MAX_TRANSCRIPT_CHARS = 500
PROVIDER_ENV = "SPEECH_PROVIDER"
DEFAULT_PROVIDER = "browser"
SERVER_REASON = "Offline speech on this computer is not installed yet. Use the browser provider."


class BrowserProvider:
    name = "browser"

    def transcribe(self, text: str | None = None, audio: bytes | None = None,
                   language: str | None = None) -> Transcript:
        if audio is not None:
            raise SpeechError("The browser provider takes text, not audio.")
        cleaned = " ".join((text or "").split())
        if not cleaned:
            raise SpeechError("Nothing was heard. Try again.")
        if len(cleaned) > MAX_TRANSCRIPT_CHARS:
            raise SpeechError("That was too long. Say it in shorter parts.")
        if language is not None and language not in SUPPORTED_LANGS:
            raise SpeechError("That language is not supported yet.")
        return Transcript(text=cleaned, language=language, confidence=None, provider=self.name)


class UnavailableProvider:
    def __init__(self, name: str, reason: str) -> None:
        self.name = name
        self.reason = reason

    def transcribe(self, text: str | None = None, audio: bytes | None = None,
                   language: str | None = None) -> Transcript:
        raise SpeechError(self.reason)


def available_providers() -> list[dict[str, object]]:
    return [
        {"name": "browser", "available": True, "note": "Words recognised in the browser or on the phone."},
        {"name": "server", "available": False, "note": SERVER_REASON},
    ]


def get_provider(name: str | None = None) -> SpeechProvider:
    chosen = (name or os.getenv(PROVIDER_ENV) or DEFAULT_PROVIDER).strip().lower()
    if chosen == "browser":
        return BrowserProvider()
    if chosen == "server":
        return UnavailableProvider("server", SERVER_REASON)
    raise SpeechError(f"Unknown speech provider: {chosen}")