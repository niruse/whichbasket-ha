"""Ticked lines that pile up never push an open line off the list: after a restart the list is what it was."""
from __future__ import annotations

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from test_setup import DATA, Site

from custom_components.shopping_compare_web.const import DOMAIN, MAX_ITEMS
from custom_components.shopping_compare_web.coordinator import _bounded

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


async def summaries(hass, status: str) -> list[str]:
    got = await hass.services.async_call("todo", "get_items", {"entity_id": LIST, "status": [status]}, blocking=True,
                                         return_response=True)
    return [i["summary"] for i in got[LIST]["items"]]


def line(n: int, done: bool) -> dict:
    return {"uid": f"u{n}", "key": f"t:line {n}", "name": f"line {n}", "done": done}


def test_the_bounds_keep_open_lines_and_the_newest_ticked_ones():
    small = [line(1, True), line(2, False), line(3, True)]
    assert _bounded(small) == small, "a small list is left as it is"
    items = [line(n, True) for n in range(MAX_ITEMS + 5)] + [line(900, False)]
    items.insert(3, line(901, False))
    kept = _bounded(items)
    assert [i["name"] for i in kept if not i["done"]] == ["line 901", "line 900"], "open lines stay, in their order"
    assert [i["name"] for i in kept if i["done"]] == [f"line {n}" for n in range(5, MAX_ITEMS + 5)]
    crowd = [line(n, False) for n in range(MAX_ITEMS * 2 + 7)]
    assert len(_bounded(crowd)) == MAX_ITEMS * 2, "the list as a whole stays bounded"


async def test_a_new_line_survives_a_restart_after_many_ticked_ones(hass, entry, site):
    coordinator = entry.runtime_data
    ticked = MAX_ITEMS * 2 + 5
    for n in range(ticked):
        await coordinator.async_todo_add(f"old {n}")
        await coordinator.async_todo_update(coordinator.items[-1]["uid"], None, True)
    await hass.services.async_call("todo", "add_item", {"entity_id": LIST, "item": "new"}, blocking=True)
    await hass.async_block_till_done()
    assert await summaries(hass, "needs_action") == ["new"]

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data
    assert [ln["name"] for ln in coordinator.lines()] == ["new"]
    assert await summaries(hass, "needs_action") == ["new"]
    done = await summaries(hass, "completed")
    assert done == [f"old {n}" for n in range(ticked - MAX_ITEMS, ticked)], "the newest ticked lines are kept"
    assert len(coordinator.items) == MAX_ITEMS + 1


async def test_a_small_list_is_the_same_after_a_restart(hass, entry, site):
    coordinator = entry.runtime_data
    for text in ("חלב ×2", "במבה", "עגבניות"):
        await coordinator.async_todo_add(text)
    await coordinator.async_todo_update(coordinator.items[1]["uid"], None, True)
    before = [dict(i) for i in coordinator.items]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.items == before
    assert await summaries(hass, "needs_action") == ["חלב ×2", "עגבניות"]
    assert await summaries(hass, "completed") == ["במבה"]
