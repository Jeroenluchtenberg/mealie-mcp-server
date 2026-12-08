"""Tests for sub-recipes: recipes linked as an ingredient via referencedRecipe."""

import json
from copy import deepcopy

import pytest
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import ValidationError

from conftest import BASE_RECIPE
from mealie.client import MealieApiError
from models.recipe import RecipeIngredientInput

DOUGH = {
    **BASE_RECIPE,
    "id": "44444444-4444-4444-8444-444444444444",
    "name": "Pizza Dough",
    "slug": "pizza-dough",
    "recipeIngredient": [{"quantity": 500, "note": "flour"}],
}
DOUGH_LINK = {"id": DOUGH["id"], "name": "Pizza Dough", "slug": "pizza-dough"}
FLOUR = {"id": "55555555-5555-4555-8555-555555555555", "name": "flour"}
SUB_RECIPE_FIELDS = {"referenced_recipe": "pizza-dough", "quantity": 1}


@pytest.fixture
def with_dough(fetcher):
    fetcher.other_recipes = [deepcopy(DOUGH)]
    return fetcher


def _written_ingredients(fetcher):
    return fetcher.last("PUT", "/api/recipes/")["json"]["recipeIngredient"]


@pytest.mark.parametrize("tool_name", ["create_recipe", "update_recipe"])
async def test_sub_recipe_is_linked_by_slug(invoke, with_dough, tool_name):
    arguments = {"instructions": []} if tool_name == "create_recipe" else {}
    target = {"name": "Pizza"} if tool_name == "create_recipe" else {"slug": "test-recipe"}
    await invoke(
        tool_name,
        **target,
        **arguments,
        ingredients=[
            {"food": FLOUR, "quantity": 2, "referenceId": "flour"},
            SUB_RECIPE_FIELDS,
        ],
    )

    assert with_dough.last("GET", "/api/recipes/pizza-dough") is not None
    plain, linked = _written_ingredients(with_dough)
    assert linked["quantity"] == 1
    assert linked["referencedRecipe"] == DOUGH_LINK
    assert "food" not in linked
    assert "referencedRecipe" not in plain
    assert plain["food"]["id"] == FLOUR["id"]
    assert plain["referenceId"]


async def test_sub_recipe_is_linked_by_id_and_looked_up_once(invoke, with_dough):
    await invoke(
        "update_recipe",
        slug="test-recipe",
        ingredients=[
            {"referenced_recipe": DOUGH["id"], "quantity": 1},
            {"referenced_recipe": "pizza-dough", "quantity": 2, "title": "Base"},
        ],
    )

    lookups = [
        r for r in with_dough.requests
        if r["method"] == "GET" and r["url"] in (
            f"/api/recipes/{DOUGH['id']}", "/api/recipes/pizza-dough"
        )
    ]
    assert len(lookups) == 2  # one per distinct reference
    assert [i["referencedRecipe"] for i in _written_ingredients(with_dough)] == [
        DOUGH_LINK,
        DOUGH_LINK,
    ]


@pytest.mark.parametrize("tool_name", ["create_recipe", "update_recipe"])
async def test_unknown_sub_recipe_is_rejected_before_writing(
    invoke, fetcher, tool_name
):
    fetcher.fail_on("/api/recipes/no-such-recipe", status_code=404)
    target = (
        {"name": "Pizza", "instructions": []}
        if tool_name == "create_recipe"
        else {"slug": "test-recipe"}
    )
    with pytest.raises(ToolError, match="Referenced recipe 'no-such-recipe' was not found"):
        await invoke(
            tool_name,
            **target,
            ingredients=[{"referenced_recipe": "no-such-recipe", "quantity": 1}],
        )

    assert not [r for r in fetcher.requests if r["method"] in ("POST", "PUT", "PATCH")]


async def test_sub_recipe_lookup_failure_is_not_reported_as_missing(invoke, fetcher):
    fetcher.fail_on("/api/recipes/pizza-dough", status_code=500)
    with pytest.raises(ToolError, match=r"HTTP 500"):
        await invoke(
            "update_recipe",
            slug="test-recipe",
            ingredients=[SUB_RECIPE_FIELDS],
        )
    assert fetcher.last("PUT") is None


@pytest.mark.parametrize("reference", ["test-recipe", BASE_RECIPE["id"].upper()])
async def test_self_reference_is_rejected(invoke, fetcher, reference):
    with pytest.raises(ToolError, match="cannot use itself as a sub-recipe"):
        await invoke(
            "update_recipe",
            slug="test-recipe",
            ingredients=[{"referenced_recipe": reference, "quantity": 1}],
        )
    assert fetcher.last("PUT") is None


async def test_circular_reference_surfaces_mealie_message(invoke, with_dough):
    message = "A recipe cannot reference itself, either directly or indirectly"
    original = with_dough._handle_request

    def reject_put(method, url, **kwargs):
        if method == "PUT":
            raise MealieApiError(
                400,
                "Mealie API request failed",
                json.dumps({"detail": {"message": message, "error": True}}),
            )
        return original(method, url, **kwargs)

    with_dough._handle_request = reject_put
    with pytest.raises(ToolError, match=f"Mealie rejected the recipe: {message}"):
        await invoke(
            "update_recipe", slug="test-recipe", ingredients=[SUB_RECIPE_FIELDS]
        )


async def test_bare_400_keeps_generic_message(invoke, with_dough):
    with_dough.fail_on("/api/recipes/test-recipe", status_code=400)
    with pytest.raises(ToolError, match=r"Error updating recipe: .*HTTP 400"):
        await invoke(
            "update_recipe", slug="test-recipe", ingredients=[SUB_RECIPE_FIELDS]
        )


async def test_update_without_sub_recipes_keeps_existing_ingredients(
    invoke, with_dough
):
    existing = [
        {"quantity": 2, "food": FLOUR, "referenceId": "a1b2c3d4-0000-4000-8000-000000000001"},
        {"quantity": 1, "referencedRecipe": {**DOUGH, "recipeIngredient": []}},
    ]
    with_dough.recipe["recipeIngredient"] = deepcopy(existing)

    await invoke("update_recipe", slug="test-recipe", instructions=["Bake."])

    assert _written_ingredients(with_dough) == existing
    assert with_dough.last("GET", "/api/recipes/pizza-dough") is None


@pytest.mark.parametrize("tool_name", ["create_recipe", "update_recipe"])
async def test_ingredients_without_sub_recipe_are_unchanged(
    invoke, fetcher, tool_name
):
    target = (
        {"name": "Pizza", "instructions": []}
        if tool_name == "create_recipe"
        else {"slug": "test-recipe"}
    )
    reference = "a1b2c3d4-0000-4000-8000-000000000001"
    await invoke(
        tool_name,
        **target,
        ingredients=[
            {"food": FLOUR, "quantity": 2, "note": "00", "referenceId": reference}
        ],
    )

    assert _written_ingredients(fetcher) == [
        {
            "quantity": 2,
            "food": {
                **FLOUR,
                "description": "",
                "aliases": [],
                "householdsWithIngredientFood": [],
            },
            "note": "00",
            "isFood": True,
            "disableAmount": False,
            "referenceId": reference,
        }
    ]


@pytest.mark.parametrize("concise", [False, True])
async def test_get_recipe_shows_sub_recipe_links(invoke, fetcher, concise):
    fetcher.recipe["recipeIngredient"] = [
        {"quantity": 2, "food": FLOUR, "note": ""},
        {"quantity": 1, "referencedRecipe": deepcopy(DOUGH), "note": ""},
    ]

    result = await invoke("get_recipe", slug="test-recipe", concise=concise)

    plain, linked = result["recipeIngredient"]
    if concise:
        assert plain == {"qty": 2, "food": "flour", "food_id": FLOUR["id"]}
        assert linked == {
            "qty": 1,
            "referenced_recipe": {"name": "Pizza Dough", "slug": "pizza-dough"},
        }
        return
    assert linked["quantity"] == 1
    assert linked["referencedRecipe"] == DOUGH_LINK
    assert "referencedRecipe" not in plain


def test_ingredient_input_validates_sub_recipe():
    assert RecipeIngredientInput(referenced_recipe="pizza-dough").referenced_recipe == (
        "pizza-dough"
    )
    with pytest.raises(ValidationError, match="cannot be empty"):
        RecipeIngredientInput(referenced_recipe="  ")
    with pytest.raises(ValidationError, match="not both"):
        RecipeIngredientInput(referenced_recipe="pizza-dough", food=FLOUR)


async def test_invalid_sub_recipe_input_makes_no_requests(invoke, fetcher):
    with pytest.raises(ToolError):
        await invoke(
            "update_recipe",
            slug="test-recipe",
            ingredients=[{"referenced_recipe": "pizza-dough", "food": FLOUR}],
        )
    assert fetcher.requests == []
