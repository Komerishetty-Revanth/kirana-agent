"""Speech providers and the benchmark that measures how well spoken words are read.

A provider turns speech into text. It never changes stock. Whatever provider produced the
text, it goes through the same parser and the same confirm step.
"""

from .base import SUPPORTED_LANGS, SpeechError, SpeechProvider, Transcript
from .providers import available_providers, get_provider

__all__ = [
    "SUPPORTED_LANGS",
    "SpeechError",
    "SpeechProvider",
    "Transcript",
    "available_providers",
    "get_provider",
]