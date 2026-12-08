"""Compact tool output: slimmed objects, flattened ingredients, and compact
shopping lists and meal plans, plus rejection of undeclared arguments."""

import json
from copy import deepcopy

import pytest
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError

from conftest import BASE_RECIPE, OWN_HOUSEHOLD_ID
from mealie_payloads import (
    GROUND_BEEF,
    LABELS,
    LIST_ID,
    MEALPLAN_PAGE,
    SHOPPING_LIST,
    SHOPPING_LIST_SUMMARY,
    SPICE_MIX,
    TACO_RECIPE,
    mealplan_entry,
)
from tools import register_ai_import_tools
from tools.slim import concise_ingredient, slim

LISTS = "/api/households/shopping/lists"
ITEMS = "/api/households/shopping/items"
MEALPLANS = "/api/households/mealplans"


def _size(value):
    return len(json.dumps(value, ensure_ascii=False))


def _keys(value):
    """Every dict key anywhere in a JSON value."""
    if isinstance(value, list):
        return set().union(*(_keys(item) for item in value)) if value else set()
    if isinstance(value, dict):
        return set(value).union(*(_keys(item) for item in value.values()))
    return set()


# --- slim ---------------------------------------------------------------------


def test_slim_drops_bookkeeping_and_reduces_labels():
    food = {
        "id": "f-1",
        "name": "rundergehakt",
        "description": "",
        "extras": {},
        "aliases": [],
        "labelId": "l-1",
        "label": {"name": "Vlees", "color": "#E53935", "groupId": "g-1", "id": "l-1"},
        "householdsWithIngredientFood": ["h-1"],
        "createdAt": "2026-01-01",
        "updatedAt": "2026-01-01",
    }
    assert slim(food) == {
        "id": "f-1",
        "name": "rundergehakt",
        "labelId": "l-1",
        "label": "Vlees",
    }


def test_slim_keeps_filled_user_fields_and_recurses():
    value = {
        "groupId": "g-1",
        "description": "Huisgemaakt",
        "extras": {"bron": "oma"},
        "aliases": [{"name": "gehakt"}],
        "label": None,
        "items": [{"food": {"label": {"name": "Vlees", "color": "#fff"}, "createdAt": "x"}}],
        "quantity": 0,
        "note": "",
    }
    assert slim(value) == {
        "description": "Huisgemaakt",
        "extras": {"bron": "oma"},
        "aliases": [{"name": "gehakt"}],
        "label": None,
        "items": [{"food": {"label": "Vlees"}}],
        "quantity": 0,
        "note": "",
    }


def test_slim_does_not_mutate_its_input():
    original = deepcopy(TACO_RECIPE)
    slim(original)
    assert original == TACO_RECIPE


# --- concise get_recipe ---------------------------------------------------------


def test_concise_ingredient_flattens_a_line():
    line = TACO_RECIPE["recipeIngredient"][1]
    assert _size(line) > 1000
    assert concise_ingredient(line) == {
        "qty": 500,
        "unit": "gram",
        "food": "rundergehakt",
        "food_id": GROUND_BEEF["id"],
    }


async def test_concise_recipe_flattens_every_ingredient(invoke, fetcher):
    fetcher.recipe = deepcopy(TACO_RECIPE)
    out = await invoke("get_recipe", slug="taco-vulling", concise=True)
    lines = out["recipeIngredient"]
    assert lines[0] == {"title": "Vulling"}
    assert lines[1] == {
        "qty": 500,
        "unit": "gram",
        "food": "rundergehakt",
        "food_id": GROUND_BEEF["id"],
    }
    assert lines[2]["note"] == "gesnipperd"
    # The sub-recipe line keeps its amount and a compact link only.
    assert lines[14] == {
        "qty": 2,
        "unit": "eetlepel",
        "referenced_recipe": {"name": "Tacokruiden", "slug": "tacokruiden"},
    }
    # An unparsed line keeps its text.
    assert lines[15] == {"note": "zout en peper naar smaak"}
    assert out["id"] == TACO_RECIPE["id"]
    assert out["tags"] == ["Mexicaans"]
    assert out["tools"] == ["Koekenpan"]
    assert out["rating"] == 4
    assert "recipeInstructions" not in out


async def test_concise_recipe_size_regression(invoke, fetcher):
    fetcher.recipe = deepcopy(TACO_RECIPE)
    full = _size(TACO_RECIPE)
    out = await invoke("get_recipe", slug="taco-vulling", concise=True)
    assert full > 20_000
    assert _size(out) < 2_000


async def test_full_recipe_is_slimmed_but_complete(invoke, fetcher):
    fetcher.recipe = deepcopy(TACO_RECIPE)
    out = await invoke("get_recipe", slug="taco-vulling")
    assert {"createdAt", "updatedAt", "groupId", "color", "householdsWithIngredientFood"}.isdisjoint(
        _keys(out)
    )
    beef = out["recipeIngredient"][1]
    assert beef["food"] == {"id": GROUND_BEEF["id"], "name": "rundergehakt", "pluralName": None,
                            "labelId": GROUND_BEEF["labelId"], "label": "Vlees"}
    assert out["recipeIngredient"][14]["referencedRecipe"] == {
        "id": SPICE_MIX["id"], "name": "Tacokruiden", "slug": "tacokruiden"
    }
    assert [step["text"] for step in out["recipeInstructions"]][0].startswith("Bak")
    assert out["nutrition"] == {"calories": "650"}
    assert out["settings"] == BASE_RECIPE["settings"]


# --- get_recipes include_foods ----------------------------------------------------


@pytest.fixture
def taco_catalogue(fetcher):
    summary = {
        key: deepcopy(TACO_RECIPE[key])
        for key in ("id", "name", "slug", "householdId", "tags", "totalTime", "rating")
    }
    spice = {
        key: deepcopy(SPICE_MIX[key]) for key in ("id", "name", "slug", "householdId")
    }
    fetcher.recipe_catalogue = [summary, {**spice, "householdId": OWN_HOUSEHOLD_ID}]
    fetcher.other_recipes = [deepcopy(TACO_RECIPE), deepcopy(SPICE_MIX)]
    return fetcher


async def test_get_recipes_include_foods(invoke, taco_catalogue):
    out = await invoke("get_recipes", include_foods=True)
    taco, spice = out["items"]
    assert taco["name"] == "Taco vulling"
    assert taco["foods"] == [
        "rundergehakt", "ui", "knoflookteen", "rode paprika", "zwarte bonen", "mais",
        "tomatenpuree", "olijfolie", "geraspte kaas", "taco shells", "avocado",
        "limoen", "zure room",
    ]
    assert taco["sub_recipes"] == ["tacokruiden"]
    assert spice["foods"] == ["komijn", "paprikapoeder", "chilipoeder", "oregano"]
    assert "sub_recipes" not in spice
    reads = [r["url"] for r in taco_catalogue.requests if r["url"].startswith("/api/recipes/")]
    assert reads == ["/api/recipes/taco-vulling", "/api/recipes/tacokruiden"]


async def test_get_recipes_without_include_foods_reads_no_recipes(invoke, taco_catalogue):
    out = await invoke("get_recipes")
    assert all("foods" not in item for item in out["items"])
    assert not [r for r in taco_catalogue.requests if r["url"].startswith("/api/recipes/")]


async def test_get_recipes_include_foods_works_with_full_summaries(invoke, taco_catalogue):
    out = await invoke("get_recipes", include_foods=True, concise=False)
    assert out["items"][0]["foods"][0] == "rundergehakt"
    assert "createdAt" not in _keys(out)


async def test_get_recipes_include_foods_surfaces_failures(invoke, taco_catalogue):
    taco_catalogue.fail_on("/api/recipes/taco-vulling", 500)
    with pytest.raises(ToolError, match="Error fetching recipes"):
        await invoke("get_recipes", include_foods=True)


# --- shopping lists -------------------------------------------------------------


COMPACT_LIST_KEYS = {"id", "name", "recipes", "item_count", "items"}


def _check_compact_list(out):
    assert set(out) == COMPACT_LIST_KEYS
    assert out["id"] == LIST_ID
    assert out["recipes"] == [{"id": TACO_RECIPE["id"], "name": "Taco vulling", "quantity": 1}]
    assert out["item_count"] == len(SHOPPING_LIST["listItems"])
    assert out["items"][0] == {
        "id": SHOPPING_LIST["listItems"][0]["id"],
        "display": "500 g rundergehakt",
        "checked": True,
    }
    assert _size(out) < 2_000


@pytest.mark.parametrize(
    "tool,arguments,method,url",
    [
        ("create_shopping_list", {"name": "Weekboodschappen"}, "POST", LISTS),
        ("get_shopping_list", {"list_id": LIST_ID}, "GET", f"{LISTS}/{LIST_ID}"),
        (
            "add_recipe_to_shopping_list",
            {"list_id": LIST_ID, "recipe_id": TACO_RECIPE["id"]},
            "POST",
            f"{LISTS}/{LIST_ID}/recipe/{TACO_RECIPE['id']}",
        ),
        (
            "remove_recipe_from_shopping_list",
            {"list_id": LIST_ID, "recipe_id": TACO_RECIPE["id"]},
            "POST",
            f"{LISTS}/{LIST_ID}/recipe/{TACO_RECIPE['id']}/delete",
        ),
    ],
)
async def test_shopping_list_tools_are_compact_by_default(
    invoke, fetcher, tool, arguments, method, url
):
    fetcher.responses[method, url] = deepcopy(SHOPPING_LIST)
    assert _size(SHOPPING_LIST) > 50_000
    _check_compact_list(await invoke(tool, **arguments))
    verbose = await invoke(tool, **arguments, verbose=True)
    assert verbose == SHOPPING_LIST


async def test_get_shopping_lists_is_compact_by_default(invoke, fetcher):
    page = {"page": 1, "per_page": 50, "total": 1, "total_pages": 1,
            "items": [deepcopy(SHOPPING_LIST_SUMMARY)]}
    fetcher.responses["GET", LISTS] = page
    out = await invoke("get_shopping_lists")
    assert out["items"] == [
        {
            "id": LIST_ID,
            "name": "Weekboodschappen",
            "recipes": [{"id": TACO_RECIPE["id"], "name": "Taco vulling", "quantity": 1}],
        }
    ]
    assert _size(out) < 500
    verbose = await invoke("get_shopping_lists", verbose=True)
    assert verbose["items"] == [SHOPPING_LIST_SUMMARY]


async def test_rename_shopping_list_writes_full_list_and_returns_compact(invoke, fetcher):
    fetcher.responses["GET", f"{LISTS}/{LIST_ID}"] = deepcopy(SHOPPING_LIST)
    out = await invoke("update_shopping_list", list_id=LIST_ID, name="Nieuw")
    body = fetcher.last("PUT")["json"]
    # The write still carries Mealie's full list, label settings included.
    assert body["labelSettings"] == SHOPPING_LIST["labelSettings"]
    assert body["listItems"] == SHOPPING_LIST["listItems"]
    assert body["name"] == "Nieuw"
    assert set(out) == COMPACT_LIST_KEYS and out["name"] == "Nieuw"


async def test_shopping_item_update_writes_full_item_and_returns_slim(invoke, fetcher):
    item = deepcopy(SHOPPING_LIST["listItems"][1])
    fetcher.responses["GET", f"{ITEMS}/{item['id']}"] = item
    fetcher.responses["PUT", f"{ITEMS}/{item['id']}"] = {**item, "checked": True}
    out = await invoke("update_shopping_list_item", item_id=item["id"], checked=True)
    body = fetcher.last("PUT")["json"]
    assert body["label"] == LABELS[2]
    assert body["food"] == item["food"]
    assert body["createdAt"] == item["createdAt"]
    assert body["checked"] is True
    assert out["label"] == "Vlees"
    assert "createdAt" not in _keys(out)


async def test_shopping_list_items_are_slimmed(invoke, fetcher):
    fetcher.responses["GET", ITEMS] = {
        "page": 1, "per_page": 50, "total": 2, "total_pages": 1,
        "items": deepcopy(SHOPPING_LIST["listItems"][:2]),
    }
    out = await invoke("get_shopping_list_items")
    assert out["items"][0]["label"] == "Vlees"
    assert {"createdAt", "groupId", "color", "householdsWithIngredientFood"}.isdisjoint(
        _keys(out)
    )


# --- meal plans -----------------------------------------------------------------


COMPACT_ENTRY = {
    "id": 100,
    "date": "2026-12-07",
    "entry_type": "dinner",
    "recipe_id": TACO_RECIPE["id"],
    "name": "Taco vulling",
    "slug": "taco-vulling",
}


async def test_get_all_mealplans_is_compact_by_default(invoke, fetcher):
    fetcher.responses["GET", MEALPLANS] = deepcopy(MEALPLAN_PAGE)
    out = await invoke("get_all_mealplans")
    assert out["items"][0] == COMPACT_ENTRY
    assert len(out["items"]) == 7
    assert out["total"] == 7
    assert _size(out) < 1_500
    verbose = await invoke("get_all_mealplans", verbose=True)
    assert verbose["items"] == MEALPLAN_PAGE["items"]


async def test_mealplan_without_recipe_uses_title_and_keeps_note(invoke, fetcher):
    entry = {**mealplan_entry(0, "2026-12-07"), "recipe": None, "recipeId": None,
             "title": "Uit eten", "text": "Bij de Griek"}
    fetcher.responses["GET", f"{MEALPLANS}/today"] = [entry]
    assert await invoke("get_todays_mealplan") == [
        {**COMPACT_ENTRY, "recipe_id": None, "name": "Uit eten", "slug": None,
         "text": "Bij de Griek"}
    ]
    assert await invoke("get_todays_mealplan", verbose=True) == [entry]


async def test_malformed_todays_mealplan_is_rejected(invoke, fetcher):
    fetcher.responses["GET", f"{MEALPLANS}/today"] = {"detail": "nope"}
    with pytest.raises(ToolError, match="unexpected meal plan list"):
        await invoke("get_todays_mealplan")


async def test_create_mealplan_returns_compact_entry(invoke, fetcher):
    fetcher.responses["POST", MEALPLANS] = mealplan_entry(0, "2026-12-07")
    out = await invoke("create_mealplan", date="2026-12-07", recipe_id=TACO_RECIPE["id"],
                       entry_type="dinner")
    assert out == COMPACT_ENTRY


async def test_update_mealplan_writes_full_entry_and_returns_compact(invoke, fetcher):
    current = mealplan_entry(0, "2026-12-07")
    fetcher.responses["GET", f"{MEALPLANS}/100"] = current
    fetcher.responses["PUT", f"{MEALPLANS}/100"] = {**current, "date": "2026-12-08"}
    out = await invoke("update_mealplan", entry_id="100", date="2026-12-08")
    body = fetcher.last("PUT")["json"]
    assert body["groupId"] == current["groupId"]
    assert body["userId"] == current["userId"]
    assert body["date"] == "2026-12-08"
    assert out == {**COMPACT_ENTRY, "date": "2026-12-08"}


# --- write paths keep full objects ------------------------------------------------


async def test_update_recipe_writes_full_ingredient_objects(invoke, fetcher):
    fetcher.recipe = deepcopy(TACO_RECIPE)
    await invoke("update_recipe", slug="taco-vulling", instructions=["Alles bakken."])
    body = fetcher.last("PUT", "/api/recipes/")["json"]
    assert body["recipeIngredient"] == TACO_RECIPE["recipeIngredient"]
    assert body["recipeIngredient"][1]["food"]["label"] == LABELS[2]
    assert body["createdAt"] == TACO_RECIPE["createdAt"]


# --- unknown arguments ------------------------------------------------------------


async def test_unknown_argument_is_rejected_with_valid_names(invoke, fetcher):
    with pytest.raises(ToolError) as error:
        await invoke("get_recipe", slug="taco-vulling", summary=True)
    message = str(error.value)
    assert "Unknown argument for get_recipe: summary" in message
    assert "Valid parameters: slug, concise" in message
    assert fetcher.requests == []


async def test_several_unknown_arguments_are_listed(invoke):
    with pytest.raises(ToolError, match="Unknown arguments for get_recipes: limit, query"):
        await invoke("get_recipes", query="taco", limit=5)


async def test_every_tool_rejects_unknown_arguments(server, invoke):
    mcp, fetcher = server
    tools = await mcp.list_tools()
    for tool in tools:
        assert tool.inputSchema.get("additionalProperties") is False, tool.name
        with pytest.raises(ToolError, match=f"Unknown argument for {tool.name}: bogus"):
            await invoke(tool.name, bogus=1)
    assert fetcher.requests == []


async def test_registered_ai_import_tool_rejects_unknown_arguments(fetcher):
    mcp = FastMCP("test")
    register_ai_import_tools(mcp, fetcher)
    with pytest.raises(ToolError, match="Valid parameters: content, url"):
        await mcp.call_tool("import_recipe_with_ai", {"content": "x", "text": "y"})
    assert fetcher.requests == []


async def test_aliased_arguments_stay_valid(invoke, fetcher):
    fetcher.responses["POST", f"{ITEMS}/create-bulk"] = {
        "createdItems": [], "updatedItems": [], "deletedItems": []
    }
    await invoke(
        "create_shopping_list_items_bulk",
        items=[{"shoppingListId": LIST_ID, "note": "Brood"}],
    )
    assert fetcher.last("POST")["json"][0]["shoppingListId"] == LIST_ID
