"""A product whose name looks like a quantity ("בירה 6*330", "7 אפ 1.5 ליטר") stays that product: ticking it, changing
how many, and on a followed list."""
from __future__ import annotations

from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from test_setup import DATA, Site, compared  # noqa: F401 - Site is what the fixtures below build

from custom_components.shopping_compare_web.const import DOMAIN
from custom_components.shopping_compare_web.coordinator import parse_summary, qty_of

BEER = {"key": "b:7290000000017", "name": "בירה גולדסטאר 6*330", "chains": ["rami_levy"]}
SEVEN_UP = {"key": "b:7290000000024", "name": "7 אפ 1.5 ליטר", "chains": ["carrefour"]}
PACKS = [BEER, SEVEN_UP, {"key": "b:7290000000031", "name": "טונה בשמן 4x160"},
         {"key": "b:7290000000048", "name": "קוקה קולה 6 X 1.5"}]
LIST = "todo.supermarket_list"


@pytest.fixture
async def site(hass, aioclient_mock):
    return Site(aioclient_mock)


@pytest.fixture
async def entry(hass, site):
    entry = MockConfigEntry(domain=DOMAIN, data=DATA, title="Jerusalem")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def update(hass, uid: str, **change) -> None:
    await hass.services.async_call("todo", "update_item", {"entity_id": LIST, "item": uid, **change}, blocking=True)
    await hass.async_block_till_done()


def test_free_text_is_still_read_for_a_quantity():
    assert parse_summary("חלב ×2") == ("חלב", 2.0)
    assert parse_summary("2 חלב") == ("חלב", 2.0)
    assert parse_summary("2 ליטר חלב") == ("2 ליטר חלב", 1.0)


def test_a_lines_own_name_is_not_read_for_a_quantity():
    assert qty_of("בירה גולדסטאר 6*330", "בירה גולדסטאר 6*330") == 1.0
    assert qty_of(" בירה  גולדסטאר 6*330 ×3 ", "בירה גולדסטאר 6*330") == 3.0
    assert qty_of("Cola 6 X 1.5 x2", "cola 6 x 1.5") == 2.0
    assert qty_of("בירה גולדסטאר 6*330 קר", "בירה גולדסטאר 6*330") is None
    assert qty_of("בירה גולדסטאר", "בירה גולדסטאר 6*330") is None
    assert qty_of("חלב", "") is None
    assert qty_of("חלב ×500", "חלב") == 99.0, "a quantity stays within the list's bounds"


@pytest.mark.parametrize("product", PACKS, ids=lambda p: p["name"])
async def test_ticking_a_pack_keeps_the_product(hass, entry, site, product):
    coordinator = entry.runtime_data
    await coordinator.async_add(product, 1)
    line = coordinator.items[0]
    await update(hass, line["uid"], status="completed")
    assert (line["key"], line["name"], line["qty"], line["done"]) == (product["key"], product["name"], 1.0, True)
    await update(hass, line["uid"], status="needs_action")
    assert (line["key"], line["name"], line["qty"], line["done"]) == (product["key"], product["name"], 1.0, False)
    await compared(hass)
    assert site.compares[-1]["items"] == [{"key": product["key"], "name": product["name"], "qty": 1.0, "choice": {}}]


async def test_a_quantity_after_a_packs_name_is_only_the_quantity(hass, entry, site):
    coordinator = entry.runtime_data
    await coordinator.async_add(BEER, 1)
    line = coordinator.items[0]
    await update(hass, line["uid"], rename="בירה גולדסטאר 6*330 ×2")
    assert (line["key"], line["name"], line["qty"], line["chains"]) == (BEER["key"], BEER["name"], 2.0, ["rami_levy"])
    await update(hass, line["uid"], status="completed")
    assert (line["key"], line["qty"], line["done"]) == (BEER["key"], 2.0, True)
    await update(hass, line["uid"], rename="בירה גולדסטאר 6*330", status="needs_action")
    assert (line["key"], line["name"], line["qty"], line["done"]) == (BEER["key"], BEER["name"], 1.0, False)


async def test_a_real_rename_is_still_free_text(hass, entry, site):
    coordinator = entry.runtime_data
    await coordinator.async_add(BEER, 1)
    line = coordinator.items[0]
    await update(hass, line["uid"], rename="חלב ×3")
    assert (line["key"], line["name"], line["qty"], line["chains"]) == ("t:חלב", "חלב", 3.0, [])
    await update(hass, line["uid"], rename="2 חלב")
    assert (line["key"], line["name"], line["qty"]) == ("t:חלב", "חלב", 2.0)


@pytest.fixture
def shopping_list_in_memory():
    with patch("homeassistant.components.shopping_list.ShoppingData.save"), \
            patch("homeassistant.components.shopping_list.ShoppingData.async_load"):
        yield


@pytest.mark.parametrize("product", PACKS, ids=lambda p: p["name"])
async def test_a_pack_on_a_followed_list_stays_the_product(hass, site, shopping_list_in_memory, product):
    shopping = MockConfigEntry(domain="shopping_list")
    shopping.add_to_hass(hass)
    assert await hass.config_entries.async_setup(shopping.entry_id)
    await hass.async_block_till_done()
    entry = MockConfigEntry(domain=DOMAIN, data={**DATA, "list_source": "todo.shopping_list"}, title="Jerusalem")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data
    await coordinator.async_add(product, 1)
    await hass.async_block_till_done()
    assert [(ln["key"], ln["name"], ln["qty"]) for ln in coordinator.lines()] == [(product["key"], product["name"], 1.0)]

    await coordinator.async_set_qty(coordinator.lines()[0]["uid"], 2)
    await hass.async_block_till_done()
    assert [(ln["key"], ln["name"], ln["qty"]) for ln in coordinator.lines()] == [(product["key"], product["name"], 2.0)]
    items = await hass.services.async_call("todo", "get_items", {"entity_id": "todo.shopping_list"}, blocking=True,
                                           return_response=True)
    assert [i["summary"] for i in items["todo.shopping_list"]["items"]] == [f"{product['name']} ×2"]

    await coordinator.async_set_qty(coordinator.lines()[0]["uid"], 1)
    await hass.async_block_till_done()
    assert [(ln["key"], ln["qty"]) for ln in coordinator.lines()] == [(product["key"], 1.0)]
    await compared(hass)
    assert site.compares[-1]["items"] == [{"key": product["key"], "name": product["name"], "qty": 1.0, "choice": {}}]

    # free text beside it is still read for how many
    await hass.services.async_call("todo", "add_item", {"entity_id": "todo.shopping_list", "item": "2 עגבניות"}, blocking=True)
    await hass.async_block_till_done()
    assert ("t:עגבניות", 2.0) in [(ln["key"], ln["qty"]) for ln in coordinator.lines()]
