"""Sets, their contents and sizes, from the vision model's reply to the
/translate/image response. The replies below are made-up examples."""

import base64
import json
from types import SimpleNamespace

import pytest

import main
from functions import dishStore, imageTextGrabber as grabber


def clean(**fields):
    reply = json.dumps({"category": "menu", "confidence": 0.9, "dishes": [{"original_name": "唐揚げ", **fields}]})
    return grabber._parse_structured_response(reply)["dishes"][0]


# --- set words ---

@pytest.mark.parametrize("text, expected", [
    ("唐揚げ 定 食", {"set": ["定食"]}),
    ("ラ ン チ セ ッ\nト", {"set": ["セット"]}),
    ("ﾗﾝﾁｾｯﾄ", {"set": ["セット"]}),
    ("불고기 정 식 / 택 1", {"set": ["정식"], "choice": ["택1"]}),
    ("午市套餐 包含 米饭", {"set": ["套餐"], "includes": ["包含"]}),
    ("Lunch Set, choice of soup", {"set": ["set"], "choice": ["choice of"]}),
    ("Sunset salad", {}),
    ("", {}),
    (None, {}),
])
def test_find_set_words(text, expected):
    assert grabber.find_set_words(text) == expected


# --- is it a set? ---

def test_nothing_stated_stays_not_stated():
    dish = clean(price="800")
    assert (dish["is_set"], dish["set_items"], dish["price_options"]) == (None, [], [])
    assert dish["price"] == "800"


@pytest.mark.parametrize("fields, expected", [
    ({"is_set": True}, None),  # nothing printed to back it up
    ({"is_set": True, "section": "ランチセット"}, True),
    ({"is_set": True, "set_items": [{"name": "ご飯"}]}, True),
    ({"is_set": "true", "section": "定食"}, True),
    ({"is_set": False}, False),
    ({"is_set": "maybe"}, None),
    ({"is_set": 1, "section": "定食"}, None),
    ({"section": "定食"}, None),  # a set word alone doesn't decide it
])
def test_is_set(fields, expected):
    assert clean(**fields)["is_set"] is expected


@pytest.mark.parametrize("fields, expected", [
    ({"section": "定食"}, ["定食"]),
    ({"description": "セット +300円"}, []),
    ({"description": "セット＋300円"}, []),
    ({"section": "ランチセット", "description": "大盛 +100円"}, ["セット"]),
    ({}, []),
])
def test_set_words_printed_with_the_dish(fields, expected):
    assert clean(**fields)["set_words"] == expected


def test_optional_extra_does_not_back_up_a_set():
    assert clean(is_set=True, description="セット +300円")["is_set"] is None


def test_set_items_keep_only_printed_details():
    dish = clean(set_items=["味噌汁", {"name": "餃子", "quantity": 3}, {"name": ""}, None, {"quantity": "2"}])
    assert dish["set_items"] == [{"name": "味噌汁", "quantity": ""}, {"name": "餃子", "quantity": "3"}]


def test_optional_extra_is_not_a_size():
    dish = clean(price="800", price_options=[{"label": "セット", "price": "+300円"}])
    assert dish["price_options"] == []
    assert dish["price"] == "800"
    assert dish["is_set"] is None
    assert dish["description"] == "セット +300円"


# --- sizes ---

def test_sizes_and_first_price():
    options = [{"label": "小", "price": "980"}, {"label": "大", "price": "1,280"}]
    assert clean(price_options=options)["price"] == "980"
    dish = clean(price="980/1,280", price_options=options)
    assert (dish["price"], dish["price_options"]) == ("980", options)


def test_price_missing_from_sizes_is_kept():
    dish = clean(price="900", price_options=[{"label": "大", "price": "1200"}])
    assert dish["price_options"] == [{"label": "", "price": "900"}, {"label": "大", "price": "1200"}]


@pytest.mark.parametrize("price, expected", [
    ("980/1280", ["980", "1280"]),
    ("980 1280", ["980", "1280"]),
    ("¥980 / ¥1,280", ["980", "1,280"]),
    ("9,000 120,000", ["9,000", "120,000"]),
    ("1 200", []),
    ("1,200", []),
    ("12.50", []),
    ("2 pcs 9.00", []),
])
def test_several_prices_without_sizes(price, expected):
    dish = clean(price=price)
    assert [o["price"] for o in dish["price_options"]] == expected
    assert all(o["label"] == "" for o in dish["price_options"])
    assert dish["price"] == (expected[0] if expected else price)


@pytest.mark.parametrize("bad", [None, "text", 5, {}, [None, 3, "x", {"label": "大"}, {"price": "free"}]])
def test_malformed_options_are_ignored(bad):
    assert clean(price="800", price_options=bad)["price_options"] == []


def test_malformed_dish_list():
    parse = grabber._parse_structured_response
    assert parse('{"category": "menu", "dishes": "none"}')["dishes"] == []
    assert len(parse('{"category": "menu", "dishes": ["x", {"original_name": "唐揚げ"}]}')["dishes"]) == 1


# --- the whole endpoint, with the paid services replaced ---

@pytest.fixture
def scan(monkeypatch):
    dishStore.clear_dish_cache()
    calls = SimpleNamespace(prompts=[], batches=[], photos=[], fail=False)

    def run(dishes, ocr="メニュー"):
        reply = json.dumps({"category": "menu", "confidence": 0.9, "dishes": dishes}, ensure_ascii=False)

        def chat(**kwargs):
            calls.prompts.append(kwargs["messages"][0]["content"][0]["text"])
            return SimpleNamespace(message=SimpleNamespace(content=[SimpleNamespace(text=reply)]))

        def batch(names, *args):
            calls.batches.append(list(names))
            if calls.fail:
                raise RuntimeError("rate limited")
            return {n: f"EN {n}" for n in names}

        monkeypatch.setattr(grabber, "chat_with_retry", chat)
        monkeypatch.setattr(main, "translate_dishes_batch", batch)
        monkeypatch.setattr(main, "extract_full_text", lambda _: ocr)
        monkeypatch.setattr(main, "record_translation", lambda **_: None)
        monkeypatch.setattr(main.enrichment, "find_dish_photo", lambda n: calls.photos.append(n))
        image = base64.b64encode(b"photo").decode()
        return main.translate_image(main.ImageTranslateRequest(image_base64=image, target_lang="en")).dishes

    run.calls = calls
    return run


SET_DISH = {
    "original_name": "から揚げ定食", "price": "980", "currency": "JPY", "is_set": True,
    "set_items": [{"name": "ご飯", "quantity": ""}, {"name": "味噌汁", "quantity": "1"}],
    "price_options": [{"label": "並", "price": "980"}, {"label": "大盛り", "price": "1,180"}, {"label": "L", "price": "1,300"}],
}


def test_endpoint_returns_sets_and_sizes_in_one_batch(scan):
    dish = scan([SET_DISH], ocr="から揚げ 定 食")[0]
    assert dish.is_set is True
    assert dish.set_words == ["定食"]
    assert [(i.original_name, i.translated_name, i.quantity) for i in dish.set_items] == [
        ("ご飯", "EN ご飯", ""), ("味噌汁", "EN 味噌汁", "1")]
    assert [(o.translated_label, o.amount) for o in dish.price_options] == [
        ("EN 並", 980), ("EN 大盛り", 1180), ("L", 1300)]
    assert (dish.price, dish.amount, dish.currency_code) == ("980", 980, "JPY")
    assert scan.calls.batches == [["から揚げ定食", "ご飯", "味噌汁", "並", "大盛り"]]
    assert "定食" in scan.calls.prompts[0].split("Context provided")[0]


def test_only_the_dish_is_cached_and_looked_up(scan):
    scan([SET_DISH])
    assert scan.calls.photos == ["から揚げ定食"]
    cached = dishStore.list_all_dishes()
    assert [d["original_name"] for d in cached] == ["から揚げ定食"]
    assert not {"price", "is_set", "set_items", "price_options"} & set(cached[0])


def test_cached_dish_still_gets_this_menus_set(scan):
    scan([SET_DISH])
    dish = scan([SET_DISH])[0]
    assert dish.translated_name == "EN から揚げ定食"
    assert len(dish.set_items) == 2
    assert scan.calls.batches[1] == ["ご飯", "味噌汁", "並", "大盛り"]


def test_old_style_reply_still_works(scan):
    dish = scan([{"original_name": "から揚げ", "price": "500", "currency": "JPY"}])[0]
    assert (dish.is_set, dish.set_items, dish.price_options) == (None, [], [])
    assert dish.amount == 500


def test_failed_translation_keeps_the_printed_text(scan):
    scan.calls.fail = True
    dish = scan([SET_DISH])[0]
    assert dish.translation_failed
    assert dish.set_items[0].translated_name == "ご飯"


def test_set_contents_count_as_diet_clues_but_are_not_cached(scan):
    dish = scan([{"original_name": "おまかせ定食", "set_items": [{"name": "豚汁"}]}])[0]
    assert dish.dietary_tag == "Contains pork"
    assert dishStore.list_all_dishes()[0]["dietary_tags"] == []
