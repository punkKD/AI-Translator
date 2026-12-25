"""Test setup: throwaway data folders, no real keys, no network."""

import os
import socket
import sys
import tempfile
from pathlib import Path

import pytest

# Set before anything from the app is imported: these are read at import.
_tmp = Path(tempfile.mkdtemp(prefix="kd-tests-"))
os.environ.update({
    "TRANSLATION_LOG_DIR": str(_tmp / "translations"),
    "DISH_CACHE_PATH": str(_tmp / "dish_cache.json"),
    "PLACE_CACHE_PATH": str(_tmp / "place_cache.json"),
    "GLOSSARY_PRIVATE_PATH": str(_tmp / "glossary.json"),
    "GLOSSARY_PUBLIC_PATH": str(_tmp / "glossary.public.json"),
    "COHERE_API_KEY": "test",
    "DEEPL_API_KEY": "",
    "GOOGLE_VISION_API_KEY": "",
    "GOOGLE_PLACES_API_KEY": "",
    "WHISPER_PRELOAD": "0",
})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a test tried to use the network")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
