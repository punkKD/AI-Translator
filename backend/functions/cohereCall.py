import os
import time
import random
import threading
import cohere

co = cohere.ClientV2(os.getenv("COHERE_API_KEY"))

# Trial keys are limited to 20 calls/minute (Cohere's own error message
# names this explicitly). A single menu scan with several new dishes can
# burst past that on its own -- one vision call plus one translate_speech
# call per new dish, back-to-back with no spacing -- so every Cohere call
# in this app goes through here rather than calling co.chat() directly.
#
# Retries are capped, not infinite: every failed 429 retry still counts
# against the same quota, so retrying aggressively forever would make an
# already-rate-limited situation worse, not better. After max_retries is
# exhausted, this re-raises -- callers (like the menu-scan loop in
# main.py) are responsible for deciding what "one dish's translation
# permanently failed" should mean for the rest of the request, since that
# answer differs by call site.
MAX_RETRIES = 3

# Caps how many Cohere calls run at the same moment across the whole app
# (parallel menu chunks + a realtime session + a text translation can all
# overlap). Held only while a call is in flight -- never while sleeping
# between retries.
MAX_CONCURRENT_CALLS = int(os.getenv("COHERE_MAX_CONCURRENT", "4"))
_concurrency = threading.BoundedSemaphore(MAX_CONCURRENT_CALLS)
BASE_DELAY_SECONDS = 4  # a bit over 60s/20 calls ≈ 3s, with headroom


def chat_with_retry(**kwargs):
    """Drop-in replacement for co.chat(**kwargs) that retries on a 429
    with exponential backoff, up to MAX_RETRIES times, before giving up
    and re-raising the original error.
    """
    last_error = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            with _concurrency:
                return co.chat(**kwargs)
        except cohere.errors.TooManyRequestsError as e:
            last_error = e
            if attempt == MAX_RETRIES:
                break
            wait_seconds = BASE_DELAY_SECONDS * (2 ** attempt) + random.uniform(0, 1)
            time.sleep(wait_seconds)
    raise last_error