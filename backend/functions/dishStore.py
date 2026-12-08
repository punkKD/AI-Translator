"""Caches for the image-translate feature's two structured extraction
types: menu dishes and matched real-world places.

Deliberately NOT built on storage.py's append-only JSONL log or
translationMemory.py's (source_lang, target_lang, context) bucketing --
neither fits here. A dish name translates the same way regardless of
which specific restaurant menu it was scanned from (no "context" setting
applies the way Office/Restaurant does for a spoken phrase), and a place
match is a single current answer to "what is this place", not a growing
log of past phrasings. Simple key -> latest-known-value caches, matching
glossary.py's plain-JSON-file approach rather than storage.py's pattern.

Price is deliberately NOT part of the dish cache key or stored value --
menu prices vary by location and over time, so caching one would be
actively wrong the next time the same dish name is seen on a different
menu. Only the (source_lang, target_lang) -> translated_name mapping and
photo lookup are cached; price is always read fresh off whatever menu is
actually being scanned right now.
"""

import json
import os
import re
import threading
from pathlib import Path
from typing import Optional

from functions.storage import DATA_DIR

DISH_CACHE_PATH = Path(os.getenv("DISH_CACHE_PATH", str(DATA_DIR.parent / "dish_cache.json")))
PLACE_CACHE_PATH = Path(os.getenv("PLACE_CACHE_PATH", str(DATA_DIR.parent / "place_cache.json")))

_lock = threading.Lock()

COURSES = ("Appetizer", "Soup", "Salad", "Main Course", "Alcoholic Drinks", "Drinks", "Dessert", "Others")

# Keyword -> course, checked against the raw section text Cohere extracted
# (e.g. "前菜", "Appetizers", "디저트"). Deliberately small and practical
# rather than exhaustive -- menu section headers are usually one of a
# fairly short list of conventional words across ko/zh/en/ja.
#
# Alcoholic Drinks is checked BEFORE the generic Drinks bucket -- order
# matters here, since a section literally titled "Wine" or "맥주" should
# land in the alcohol-specific bucket, not the first (non-alcoholic)
# drinks match it would otherwise fall into.
_COURSE_KEYWORDS = [
    (("soup", "국", "탕", "汤", "スープ", "汁"), "Soup"),
    (("salad", "샐러드", "沙拉"), "Salad"),
    (("dessert", "sweet", "디저트", "甜品", "甜点"), "Dessert"),
    ((
        "beer", "wine", "soju", "sake", "whiskey", "whisky", "cocktail", "champagne", "liquor", "alcohol",
        "술", "맥주", "소주", "와인", "위스키", "칵테일",
        "酒", "啤酒", "红酒", "白酒",
        "ビール", "ワイン",
    ), "Alcoholic Drinks"),
    (("drink", "beverage", "음료", "饮料", "tea", "coffee", "juice", "soda", "커피", "차", "주스", "咖啡", "茶", "コーヒー"), "Drinks"),
    (("starter", "appetizer", "전채", "前菜", "小菜", "小吃"), "Appetizer"),
    ((
        "main", "entree", "entrée", "메인", "主菜", "主食",
    ), "Main Course"),
]


def normalize_course(raw_section: str, dish_text: str = "") -> str:
    """Maps whatever freeform section text the model extracted onto a
    fixed set of course categories, so the menu-browser page can group
    consistently regardless of how any one menu happened to label its
    sections. Falls back to "Others" -- an honest catch-all for a dish
    that isn't clearly identifiable as any specific course, rather than
    defaulting to "Main Course" for things that may not be a main dish
    at all.

    dish_text (the dish's own name/description) is a SECOND fallback
    signal, checked only when raw_section gives no match at all -- a real
    gap found via testing, not assumed away: many menus have no detected
    section headers whatsoever, and without this, every single dish on
    such a menu would land in one bucket regardless of what it actually
    is. Maps every food_type with a clear, unambiguous course -- soup,
    dessert, and drink categories map directly; fish/beef/pork/chicken/
    seafood/dumpling/noodle/rice/egg are treated as Main Course, since
    those are all clearly a dish someone would eat as a main in the
    absence of other information. "vegetable" is deliberately NOT mapped
    here -- a vegetable dish could just as easily be a side, a salad, or
    a main, and guessing which would be exactly the kind of unfounded
    inference this project avoids elsewhere (dietary tags, allergens).
    """
    text = (raw_section or "").lower()
    for keywords, course in _COURSE_KEYWORDS:
        if any(kw in text for kw in keywords):
            # "Drinks" specifically needs a second look at the dish's own
            # name before being final: a generic section header like
            # "Beverages" doesn't distinguish alcohol from non-alcohol,
            # so a section-level "Drinks" match alone isn't enough to
            # rule out this SPECIFIC dish being alcoholic. Found via
            # testing a realistic mixed menu, not assumed in advance --
            # "Sapporo Beer" under a "Beverages" header was incorrectly
            # landing in Drinks rather than Alcoholic Drinks.
            if course == "Drinks" and dish_text:
                alcohol_keywords = next(kws for kws, c in _COURSE_KEYWORDS if c == "Alcoholic Drinks")
                if any(kw in dish_text.lower() for kw in alcohol_keywords):
                    return "Alcoholic Drinks"
            return course

    if dish_text:
        food_type = classify_food_type(dish_text)
        food_type_to_course = {
            "soup": "Soup",
            "dessert": "Dessert",
            "drink": "Drinks",
            "fish": "Main Course",
            "beef": "Main Course",
            "pork": "Main Course",
            "chicken": "Main Course",
            "seafood": "Main Course",
            "dumpling": "Main Course",
            "noodle": "Main Course",
            "rice": "Main Course",
            "egg": "Main Course",
        }
        if food_type in food_type_to_course:
            return food_type_to_course[food_type]

    return "Others"


# Deliberately conservative and mechanical: only flags what's literally
# spelled out in the dish's own text, never inferred or guessed. This is
# NOT a reliable allergen guarantee -- it's a "here's a visible clue"
# hint, and callers/UI should present it that way, not as authoritative
# dietary/allergy advice.
_DIETARY_KEYWORDS = [
    (("vegan", "비건"), "Vegan"),
    (("vegetarian", "채식"), "Vegetarian"),
    (("pork", "돼지", "豚", "猪"), "Contains pork"),
    (("beef", "소고기", "牛肉"), "Contains beef"),
    (("shrimp", "prawn", "crab", "shellfish", "새우", "게", "虾", "蟹"), "Contains shellfish"),
    (("milk", "cheese", "cream", "dairy", "우유", "치즈", "奶"), "Contains dairy"),
    (("spicy", "매운", "辣"), "Spicy"),
]


def extract_dietary_tags(*texts: str) -> list[str]:
    """Scans the given dish text fields for visible dietary/allergen
    keywords. Returns at most 2 tags (a card only has room to show one or
    two), in the priority order listed above -- allergen-relevant tags
    before "Spicy", which is a flavor note rather than a safety one.
    """
    combined = " ".join(t for t in texts if t).lower()
    found = []
    for keywords, tag in _DIETARY_KEYWORDS:
        if any(kw in combined for kw in keywords) and tag not in found:
            found.append(tag)
        if len(found) >= 2:
            break
    return found


FOOD_TYPES = (
    "seafood", "fish", "beef", "pork", "chicken", "egg", "dumpling",
    "noodle", "rice", "vegetable", "soup", "dessert", "drink", "unknown",
)

# Checked in this ORDER, first match wins -- seafood/dumpling before the
# more generic buckets, since e.g. a shrimp dumpling should read as
# "dumpling" (the more specific, recognizable shape) rather than
# "seafood". Keyword sets span ko/zh/ja/en, matching the languages this
# project's own menus are actually written in.
_FOOD_TYPE_KEYWORDS = [
    (("dumpling", "gyoza", "만두", "餃子", "饺子", "교자"), "dumpling"),
    (("shrimp", "prawn", "crab", "squid", "octopus", "새우", "게", "오징어", "문어", "虾", "蟹", "エビ", "イカ"), "seafood"),
    (("fish", "salmon", "tuna", "생선", "연어", "참치", "鱼", "魚", "さかな"), "fish"),
    (("beef", "steak", "소고기", "牛肉", "牛", "ビーフ"), "beef"),
    (("pork", "bacon", "ham", "돼지", "豚", "猪", "ポーク"), "pork"),
    (("chicken", "닭", "鸡", "鶏", "チキン"), "chicken"),
    (("egg", "계란", "달걀", "鸡蛋", "卵", "たまご"), "egg"),
    (("noodle", "ramen", "udon", "면", "국수", "面", "拉面", "麺", "ラーメン"), "noodle"),
    (("rice", "밥", "飯", "饭", "ご飯", "ライス"), "rice"),
    (("vegetable", "salad", "채소", "야채", "蔬菜", "野菜", "サラダ"), "vegetable"),
    (("soup", "stew", "찌개", "국", "탕", "汤", "汁", "スープ"), "soup"),
    (("dessert", "cake", "ice cream", "디저트", "케이크", "甜品", "デザート"), "dessert"),
    (("drink", "beverage", "juice", "tea", "coffee", "음료", "饮料", "커피", "차", "주스", "咖啡", "茶", "コーヒー", "ドリンク"), "drink"),
]


def classify_food_type(*texts: str) -> str:
    """Best-effort ingredient/dish-type guess (fish, beef, soup, etc.) for
    when no real photo exists -- gives the frontend something more
    meaningful to show than the dish's own first character blown up
    large, which conveys nothing to someone who can't read the source
    script. Mechanical keyword matching, same conservative approach as
    extract_dietary_tags() -- "unknown" (a plain generic icon, no
    specific claim) is the honest answer when nothing matches, not a
    guess dressed up as one.
    """
    combined = " ".join(t for t in texts if t).lower()
    for keywords, food_type in _FOOD_TYPE_KEYWORDS:
        if any(kw in combined for kw in keywords):
            return food_type
    return "unknown"


def _load(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _normalize(text: str) -> str:
    return " ".join(text.strip().lower().split())


def _dish_key(dish_name: str, source_lang: str, target_lang: str) -> str:
    return f"{_normalize(dish_name)}|{source_lang}|{target_lang}"


def get_cached_dish(dish_name: str, source_lang: str, target_lang: str) -> Optional[dict]:
    """Returns the cached dish record if this exact dish name has been
    translated before for this language pair, else None."""
    cache = _load(DISH_CACHE_PATH)
    return cache.get(_dish_key(dish_name, source_lang, target_lang))


def cache_dish(
    dish_name: str,
    source_lang: str,
    target_lang: str,
    translated_name: str,
    photo_url: Optional[str] = None,
    category: Optional[str] = None,
    course: Optional[str] = None,
    dietary_tags: Optional[list[str]] = None,
    menu_source: Optional[str] = None,
    food_type: Optional[str] = None,
) -> None:
    with _lock:
        cache = _load(DISH_CACHE_PATH)
        key = _dish_key(dish_name, source_lang, target_lang)
        existing = cache.get(key, {})
        cache[key] = {
            "original_name": dish_name,
            "source_lang": source_lang,
            "target_lang": target_lang,
            "translated_name": translated_name,
            # Keep a previously-found photo if this call didn't find one
            # itself -- a photo lookup miss on a later scan of the same
            # dish shouldn't erase a photo a previous scan already found.
            "photo_url": photo_url or existing.get("photo_url"),
            "category": category or existing.get("category"),
            "course": course or existing.get("course") or "Others",
            "food_type": food_type or existing.get("food_type") or "unknown",
            "dietary_tags": dietary_tags if dietary_tags is not None else existing.get("dietary_tags", []),
            "menu_source": menu_source or existing.get("menu_source"),
            "times_seen": existing.get("times_seen", 0) + 1,
        }
        _save(DISH_CACHE_PATH, cache)


def list_all_dishes(target_lang: Optional[str] = None) -> list[dict]:
    """Returns every cached dish, optionally filtered to one target
    language -- the menu-browser page groups these by course itself, so
    this deliberately returns a flat list rather than pre-grouping.
    """
    cache = _load(DISH_CACHE_PATH)
    dishes = list(cache.values())
    if target_lang:
        dishes = [d for d in dishes if d.get("target_lang") == target_lang]
    return dishes


def get_cached_place(query: str, country: str) -> Optional[dict]:
    """Returns {"matched_name": ..., "matched_address": ..., "place_id": ...,
    "place_type": ...} if this query has already been resolved to a real
    place before, else None."""
    cache = _load(PLACE_CACHE_PATH)
    key = f"{_normalize(query)}|{_normalize(country)}"
    return cache.get(key)


def cache_place(
    query: str,
    country: str,
    matched_name: str,
    matched_address: str,
    place_id: str,
    place_type: str = "",
) -> None:
    with _lock:
        cache = _load(PLACE_CACHE_PATH)
        key = f"{_normalize(query)}|{_normalize(country)}"
        cache[key] = {
            "matched_name": matched_name,
            "matched_address": matched_address,
            "place_id": place_id,
            "place_type": place_type,
        }
        _save(PLACE_CACHE_PATH, cache)


def clear_dish_cache() -> int:
    """Wipes the permanent, cross-session dish archive entirely. Returns
    the number of entries that were cleared. Deliberately separate from
    the frontend's in-session startNewSession() (which only clears what
    one device is currently showing) -- this is the one that actually
    empties dishStore.json itself, for a genuine "start over completely"
    action.
    """
    with _lock:
        cache = _load(DISH_CACHE_PATH)
        count = len(cache)
        _save(DISH_CACHE_PATH, {})
        return count
