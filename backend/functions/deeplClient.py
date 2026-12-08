"""DeepL: the fast translation path.

DeepL is a dedicated translation engine, not a chat model -- it answers
short texts in a fraction of a second and takes up to 50 texts in ONE
request as a plain array, so batching never means stuffing everything into
a single prompt and hoping the model echoes the structure back.

Used for the latency-sensitive, short-text paths: realtime speech turns,
menu dish names, place names. The nuanced text-translate path (translator's
notes, register/subtext) stays on Cohere.

Every function here returns None instead of raising when DeepL isn't
configured, the language isn't supported, the quota is used up, or the
call fails for any reason -- callers then fall back to Cohere, so a DeepL
outage degrades to "slower", never to "broken".

Glossary terms: DeepL's own glossaries are per language pair and need
managing through its API, so instead each matched term is replaced in the
source with its forced translation wrapped in an <x> tag that DeepL is told
never to translate (tag_handling=xml + ignore_tags=x). The surrounding
sentence is still translated naturally around the fixed term.

Config: DEEPL_API_KEY. Free-plan keys end in ":fx" and use the
api-free.deepl.com host; this is picked automatically.
"""

import json
import logging
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html import escape, unescape

from functions.glossary import find_matches, _term_spans

logger = logging.getLogger(__name__)

DEEPL_API_KEY = os.getenv("DEEPL_API_KEY", "").strip()
_HOST = "https://api-free.deepl.com" if DEEPL_API_KEY.endswith(":fx") else "https://api.deepl.com"
_HTTP_TIMEOUT = 8
MAX_TEXTS_PER_REQUEST = 50  # DeepL's documented per-request limit
MAX_PARALLEL_REQUESTS = 4

# DeepL wants a regional variant for a few TARGET languages.
_TARGET_VARIANTS = {"en": "EN-US", "pt": "PT-PT", "zh": "ZH-HANS"}

# (source, target) pairs DeepL rejected as unsupported -- not retried for
# the life of the process, so an unsupported language doesn't cost a
# failed round-trip on every utterance before falling back.
_unsupported: set[tuple[str, str]] = set()

# After DeepL reports the monthly quota is used up (HTTP 456), skip it for
# an hour instead of failing a round-trip before every Cohere fallback.
_QUOTA_BACKOFF_S = 3600
_quota_exhausted_until = 0.0


def is_configured() -> bool:
    return bool(DEEPL_API_KEY)


def _target_code(lang: str) -> str:
    lang = (lang or "").lower()
    return _TARGET_VARIANTS.get(lang, lang.upper())


def _source_code(lang: str) -> str | None:
    lang = (lang or "").lower()
    if not lang or lang in ("auto", "unknown"):
        return None  # let DeepL detect
    return lang.split("-")[0].upper()


def _protect_glossary_terms(text: str, source_lang: str, target_lang: str, context: str) -> str:
    """XML-escapes text and swaps each glossary term for <x>forced</x>."""
    matches = find_matches(text, source_lang, target_lang, context) if source_lang else []
    if not matches:
        return escape(text, quote=False)

    # Longest term first; a span already covered by a longer term is skipped.
    spans: list[tuple[int, int, str]] = []
    for m in sorted(matches, key=lambda m: len(m["term"]), reverse=True):
        for start, end in _term_spans(m["term"], text):
            if not any(s <= start < e or s < end <= e for s, e, _ in spans):
                spans.append((start, end, m["forced_translation"]))
    spans.sort()

    out, pos = [], 0
    for start, end, forced in spans:
        out.append(escape(text[pos:start], quote=False))
        out.append(f"<x>{escape(forced, quote=False)}</x>")
        pos = end
    out.append(escape(text[pos:], quote=False))
    return "".join(out)


def _restore(text: str) -> str:
    return unescape(re.sub(r"</?x>", "", text)).strip()


# "prefer_" variants: DeepL applies the register where the target language
# supports it and silently ignores it elsewhere (a plain "more" would make
# the whole request fail for e.g. English).
_FORMALITY = {"formal": "prefer_more", "casual": "prefer_less"}


def _request(texts: list[str], source: str | None, target: str, context: str | None,
             formality: str | None = None) -> list[str] | None:
    body = {
        "text": texts,
        "target_lang": target,
        "tag_handling": "xml",
        "ignore_tags": ["x"],
    }
    if source:
        body["source_lang"] = source
    if _FORMALITY.get(formality or ""):
        body["formality"] = _FORMALITY[formality]
    if context:
        body["context"] = context  # guides the translation; not translated or billed

    req = urllib.request.Request(
        f"{_HOST}/v2/translate",
        data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": f"DeepL-Auth-Key {DEEPL_API_KEY}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=_HTTP_TIMEOUT) as res:
            data = json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        global _quota_exhausted_until
        if e.code == 400:
            _unsupported.add((source or "", target))
        elif e.code == 456:
            _quota_exhausted_until = time.time() + _QUOTA_BACKOFF_S
        # 456 = monthly quota used up, 429 = too many requests.
        logger.warning("DeepL request failed (HTTP %s); falling back to Cohere", e.code)
        return None
    except Exception as e:  # network error, timeout, bad JSON
        logger.warning("DeepL request failed (%s); falling back to Cohere", e)
        return None

    translations = data.get("translations") or []
    if len(translations) != len(texts):
        return None
    return [_restore(t.get("text", "")) for t in translations]


def translate_texts(
    texts: list[str],
    source_lang: str,
    target_lang: str,
    context: str = "General",
    hint: str | None = None,
    formality: str | None = None,
) -> list[str] | None:
    """Translates every text, in order. Splits into DeepL's 50-text
    requests and sends those in parallel. Returns None if ANY part fails,
    so the caller can fall back for the whole set consistently.

    hint: extra guidance for DeepL's context parameter (e.g. "dish names
    from a restaurant menu"), combined with the user's setting.
    """
    if not is_configured() or not texts or time.time() < _quota_exhausted_until:
        return None

    source = _source_code(source_lang)
    target = _target_code(target_lang)
    if (source or "", target) in _unsupported:
        return None
    if source and source.lower() == target.split("-")[0].lower():
        return list(texts)  # already in the target language

    context_parts = [p for p in (hint, None if context in ("", "General") else f"Setting: {context}") if p]
    deepl_context = ". ".join(context_parts) or None

    prepared = [_protect_glossary_terms(t, source_lang, target_lang, context) for t in texts]
    chunks = [prepared[i:i + MAX_TEXTS_PER_REQUEST] for i in range(0, len(prepared), MAX_TEXTS_PER_REQUEST)]

    if len(chunks) == 1:
        results = [_request(chunks[0], source, target, deepl_context, formality)]
    else:
        with ThreadPoolExecutor(max_workers=min(MAX_PARALLEL_REQUESTS, len(chunks))) as pool:
            results = list(pool.map(lambda c: _request(c, source, target, deepl_context, formality), chunks))

    if any(r is None for r in results):
        return None
    return [t for chunk in results for t in chunk]


def translate_text(text: str, source_lang: str, target_lang: str, context: str = "General",
                   hint: str | None = None, formality: str | None = None) -> str | None:
    result = translate_texts([text], source_lang, target_lang, context, hint, formality)
    return result[0] if result else None


# --------------------------------------------------------------- documents --
# DeepL translates whole files and keeps their layout. Free plan: each
# document counts as at least 50,000 characters against the 500,000/month
# quota, so roughly 10 documents a month.
DOCUMENT_TYPES = {".docx", ".pptx", ".xlsx", ".pdf", ".txt", ".html", ".htm", ".srt", ".xlf", ".xliff"}
_DOCUMENT_TIMEOUT_S = 180


class DocumentError(Exception):
    """Raised with a message that's safe to show the user."""


def _multipart(fields: dict, file_field: str, filename: str, content: bytes) -> tuple[bytes, str]:
    boundary = f"----kd{int(time.time() * 1000)}"
    parts = []
    for name, value in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    safe_name = filename.replace('"', "")
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; filename="{safe_name}"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n".encode() + content + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def _document_call(path: str, data: bytes | None = None, content_type: str | None = None,
                   form: dict | None = None) -> bytes:
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        content_type = "application/x-www-form-urlencoded"
    headers = {"Authorization": f"DeepL-Auth-Key {DEEPL_API_KEY}"}
    if content_type:
        headers["Content-Type"] = content_type
    req = urllib.request.Request(f"{_HOST}{path}", data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            return res.read()
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = json.loads(e.read().decode("utf-8")).get("message", "")
        except Exception:
            pass
        if e.code == 456:
            raise DocumentError("DeepL's monthly quota is used up.") from e
        if e.code == 413:
            raise DocumentError("That file is too large for DeepL.") from e
        raise DocumentError(f"DeepL couldn't translate this file ({detail or f'HTTP {e.code}'}).") from e
    except urllib.error.URLError as e:
        raise DocumentError("Couldn't reach DeepL.") from e


def translate_document(filename: str, content: bytes, source_lang: str, target_lang: str,
                       formality: str | None = None) -> bytes:
    """Upload, wait for DeepL to finish, and return the translated file."""
    if not is_configured():
        raise DocumentError("Document translation needs a DeepL API key (DEEPL_API_KEY).")
    ext = os.path.splitext(filename.lower())[1]
    if ext not in DOCUMENT_TYPES:
        raise DocumentError(f"Unsupported file type. Use one of: {', '.join(sorted(DOCUMENT_TYPES))}.")

    fields = {"target_lang": _target_code(target_lang)}
    source = _source_code(source_lang)
    if source:
        fields["source_lang"] = source
    if _FORMALITY.get(formality or ""):
        fields["formality"] = _FORMALITY[formality]
    body, content_type = _multipart(fields, "file", filename, content)
    started = json.loads(_document_call("/v2/document", body, content_type))
    handle = {"document_key": started["document_key"]}
    doc_path = f"/v2/document/{started['document_id']}"

    deadline = time.time() + _DOCUMENT_TIMEOUT_S
    while True:
        status = json.loads(_document_call(doc_path, form=handle))
        state = status.get("status")
        if state == "done":
            return _document_call(f"{doc_path}/result", form=handle)
        if state == "error":
            raise DocumentError(f"DeepL couldn't translate this file ({status.get('error_message', 'unknown error')}).")
        if time.time() > deadline:
            raise DocumentError("DeepL is taking too long with this file. Try again later.")
        time.sleep(min(max(float(status.get("seconds_remaining") or 1), 1), 5))
