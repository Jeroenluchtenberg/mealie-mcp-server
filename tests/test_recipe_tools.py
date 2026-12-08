"""Tests for the recipe-authoring tools (structured ingredients, full create,
patch fields, concise output, image and asset uploads)."""

import json
import logging
import uuid
from copy import deepcopy

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from conftest import OTHER_HOUSEHOLD_ID, OWN_HOUSEHOLD_ID
from mealie.client import MealieApiError
from tools.recipe_tools import _compose_recipe
from tools.slim import slim


async def test_recipe_creation_tool_schema_is_consolidated(server):
    mcp, _ = server
    tools = await mcp.list_tools()
    names = [tool.name for tool in tools]
    assert names.count("create_recipe") == 1
    assert "create_recipe_full" not in names
    schema = next(tool.inputSchema for tool in tools if tool.name == "create_recipe")
    assert schema["required"] == ["name", "instructions"]
    assert set(schema["properties"]) == {
        "name", "description", "org_url", "total_time", "prep_time", "cook_time",
        "perform_time", "recipe_yield", "servings", "image_url", "ingredients",
        "instructions", "tags", "tools", "nutrition", "settings",
    }


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"instructions": []},
        {"instructions": [], "ingredients": []},
        {"instructions": [], "ingredients": None},
    ],
)
async def test_create_recipe_rejects_missing_content(invoke, fetcher, arguments):
    with pytest.raises(ToolError):
        await invoke("create_recipe", name="Empty", **arguments)
    assert fetcher.requests == []


async def test_create_recipe_with_instructions_only(invoke, fetcher):
    result = await invoke("create_recipe", name="Minimal", instructions=["Cook."])
    assert result["name"] == "Minimal"
    assert result["slug"] == fetcher.created_slug
    assert fetcher.requests[0]["json"] == {"name": "Minimal"}
    assert [(r["method"], r["url"]) for r in fetcher.requests] == [
        ("POST", "/api/recipes"),
        ("GET", "/api/recipes/test-recipe"),
        ("PUT", "/api/recipes/test-recipe"),
    ]


async def test_create_recipe_accepts_flat_and_structured(invoke, fetcher):
    await invoke(
        "create_recipe",
        name="Mixed",
        ingredients=[
            "200 g basmati rice",
            {
                "quantity": 2,
                "food": {"id": "f1", "name": "egg"},
                "note": "large",
                "referenceId": "a1000001-0000-4000-8000-000000000001",
            },
        ],
        instructions=[
            "Boil the rice.",
            {
                "text": "Fry the eggs.",
                "title": "Eggs",
                "ingredientReferences": [
                    {"referenceId": "a1000001-0000-4000-8000-000000000001"}
                ],
            },
        ],
    )
    body = fetcher.last("PUT", "/api/recipes/")["json"]
    ings = body["recipeIngredient"]
    steps = body["recipeInstructions"]

    assert ings[0]["originalText"] == "200 g basmati rice"
    assert ings[0]["food"]["id"] == "a0819c33-1a5e-4374-9151-ed85160c0049"
    assert fetcher.last("POST", "/api/parser/ingredients")["json"] == {
        "ingredients": ["200 g basmati rice"],
        "parser": "nlp",
    }
    assert ings[1]["quantity"] == 2
    assert ings[1]["food"] == {
        "id": "f1",
        "name": "egg",
        "description": "",
        "aliases": [],
        "householdsWithIngredientFood": [],
    }
    # already a valid UUID -> passes through unchanged
    assert ings[1]["referenceId"] == "a1000001-0000-4000-8000-000000000001"
    assert steps[0]["ingredientReferences"] == []
    assert steps[1]["title"] == "Eggs"
    assert steps[1]["ingredientReferences"] == [
        {"referenceId": "a1000001-0000-4000-8000-000000000001"}
    ]


async def test_create_recipe_forwards_instruction_summary(invoke, fetcher):
    await invoke(
        "create_recipe",
        name="Summaries",
        ingredients=["200 g basmati rice"],
        instructions=[
            {"text": "Rinse the rice.", "summary": "Prep"},
            {"text": "Boil it.", "summary": "Cook", "title": "On the stove"},
        ],
    )
    steps = fetcher.last("PUT", "/api/recipes/")["json"]["recipeInstructions"]

    assert steps[0]["summary"] == "Prep"
    # summary travels on its own: an omitted title is left out of the payload
    assert "title" not in steps[0]
    assert steps[1]["summary"] == "Cook"
    assert steps[1]["title"] == "On the stove"


async def test_create_recipe_sets_metadata_tags_tools_and_image(invoke, fetcher):
    await invoke(
        "create_recipe",
        name="Full",
        description="A dish",
        org_url="https://example.com/r",
        total_time="30 min",
        prep_time="10 min",
        cook_time="20 min",
        perform_time="15 min",
        recipe_yield="4 Portionen",
        servings=2,
        image_url="https://example.com/img.jpg",
        ingredients=["1 onion"],
        instructions=["Chop the onion."],
        tags=[{"id": "t1", "name": "Quick"}],
        tools=[{"id": "k1", "name": "Pfanne"}],
    )
    body = fetcher.last("PUT", "/api/recipes/")["json"]
    assert body["description"] == "A dish"
    assert body["orgURL"] == "https://example.com/r"
    assert body["totalTime"] == "30 min"
    assert body["prepTime"] == "10 min"
    assert body["cookTime"] == "20 min"
    assert body["performTime"] == "15 min"
    assert body["recipeServings"] == 2
    assert body["recipeYield"] == "4 Portionen"
    assert body["recipeIngredient"][0]["originalText"] == "1 onion"
    # slug derived from the name (Mealie requires it on organizer refs)
    assert body["tags"] == [{"id": "t1", "name": "Quick", "slug": "quick"}]
    assert body["tools"][0]["id"] == "k1"
    assert body["tools"][0]["slug"] == "pfanne"
    # image is scraped server-side after the recipe content is written
    assert fetcher.last("POST", "/image") is not None


async def test_update_recipe_maps_all_fields(invoke, fetcher):
    await invoke(
        "update_recipe",
        slug="test-recipe",
        total_time="35 min",
        prep_time="10 min",
        cook_time="25 min",
        perform_time="20 min",
        servings=4,
        org_url="https://example.com/r",
        recipe_yield="4 Portionen",
        tags=[{"id": "t1", "name": "Quick"}],
        tools=[{"id": "k1", "name": "Pfanne"}],
    )
    body = fetcher.last("PATCH", "/api/recipes/")["json"]
    assert body == {
        "recipeYield": "4 Portionen",
        "recipeServings": 4,
        "totalTime": "35 min",
        "prepTime": "10 min",
        "cookTime": "25 min",
        "performTime": "20 min",
        "orgURL": "https://example.com/r",
        "tags": [{"id": "t1", "name": "Quick", "slug": "quick"}],
        "tools": [{"id": "k1", "name": "Pfanne", "slug": "pfanne"}],
    }


async def test_create_recipe_sets_nutrition(invoke, fetcher):
    await invoke(
        "create_recipe",
        name="Nutritious",
        instructions=["Cook."],
        nutrition={"calories": "450", "proteinContent": 20, "sodiumContent": "310"},
    )
    body = fetcher.last("PUT", "/api/recipes/")["json"]
    # numbers are coerced to the strings Mealie stores; unset keys are omitted
    assert body["nutrition"] == {
        "calories": "450",
        "proteinContent": "20",
        "sodiumContent": "310",
    }


async def test_create_recipe_without_nutrition_sends_empty_object(invoke, fetcher):
    await invoke("create_recipe", name="Plain", ingredients=["1 onion"], instructions=[])
    body = fetcher.last("PUT", "/api/recipes/")["json"]
    assert body["nutrition"] == {}


async def test_update_recipe_sets_nutrition(invoke, fetcher):
    await invoke(
        "update_recipe",
        slug="test-recipe",
        nutrition={"calories": "450", "fatContent": "12"},
    )
    body = fetcher.last("PATCH", "/api/recipes/")["json"]
    assert body == {"nutrition": {"calories": "450", "fatContent": "12"}}


async def test_get_recipe_concise_includes_orgurl_tags_tools(invoke, fetcher):
    fetcher.recipe = {
        **fetcher.recipe,
        "orgURL": "https://example.com/r",
        "tags": [{"id": "t1", "name": "Quick", "slug": "quick"}],
        "tools": [
            {"id": "k1", "name": "Pfanne", "slug": "pfanne", "householdsWithTool": []}
        ],
    }
    out = await invoke("get_recipe", slug="test-recipe", concise=True)
    assert out["orgURL"] == "https://example.com/r"
    assert out["tags"] == ["Quick"]
    assert out["tools"] == ["Pfanne"]


@pytest.mark.parametrize("arguments", [{}, {"concise": False}])
async def test_get_recipe_preserves_full_response(invoke, fetcher, arguments):
    fetcher.recipe["futureField"] = {"nested": [1, None]}
    fetcher.recipe["recipeInstructions"] = [{"text": "Cook."}]
    result = await invoke("get_recipe", slug="test-recipe", **arguments)
    # Only bookkeeping fields are left out; unknown fields still pass through.
    assert result == {**slim(fetcher.recipe), "userRating": None}
    assert result["futureField"] == {"nested": [1, None]}
    assert "createdAt" not in result and "groupId" not in result
    assert [(r["method"], r["url"]) for r in fetcher.requests] == [
        ("GET", "/api/recipes/test-recipe"),
        ("GET", "/api/users/self/ratings"),
    ]


@pytest.mark.parametrize("concise", [False, True])
async def test_get_recipe_surfaces_failures(invoke, fetcher, concise):
    fetcher.fail_on("/api/recipes/test-recipe", 500)
    with pytest.raises(ToolError, match="Error fetching recipe"):
        await invoke("get_recipe", slug="test-recipe", concise=concise)


@pytest.mark.parametrize(
    "arguments,changed,unchanged",
    [
        ({"ingredients": [{"note": "2 onions"}]}, "recipeIngredient", "recipeInstructions"),
        ({"instructions": ["Chop."]}, "recipeInstructions", "recipeIngredient"),
        ({"ingredients": []}, "recipeIngredient", "recipeInstructions"),
        ({"instructions": []}, "recipeInstructions", "recipeIngredient"),
    ],
)
async def test_update_recipe_combines_content_and_metadata(
    invoke, fetcher, arguments, changed, unchanged
):
    fetcher.recipe["recipeIngredient"] = [{"note": "Original"}]
    fetcher.recipe["recipeInstructions"] = [{"text": "Original"}]
    fetcher.recipe["nutrition"] = {"calories": "100", "proteinContent": "20"}
    original = deepcopy(fetcher.recipe)
    result = await invoke(
        "update_recipe",
        slug="test-recipe",
        name="Updated",
        description="New description",
        nutrition={"calories": "200"},
        settings={"showAssets": False},
        **arguments,
    )
    assert result["name"] == "Updated"
    assert result["description"] == "New description"
    assert result[changed] != original[changed]
    assert result[unchanged] == original[unchanged]
    if not next(iter(arguments.values())):
        assert result[changed] == []
    assert result["nutrition"] == {"calories": "200"}
    assert result["settings"] == {**original["settings"], "showAssets": False}
    assert [r["method"] for r in fetcher.requests] == ["GET", "PUT"]


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"ingredients": None, "instructions": None, "description": None},
        {"ingredients": ["2 onions"], "settings": {"showAssets": "invalid"}},
    ],
)
async def test_update_recipe_validates_before_requests(invoke, fetcher, arguments):
    with pytest.raises(ToolError):
        await invoke("update_recipe", slug="test-recipe", **arguments)
    assert fetcher.requests == []


@pytest.mark.parametrize("method", ["GET", "PUT", "PATCH"])
async def test_update_recipe_propagates_failure_without_fallback(
    invoke, fetcher, monkeypatch, method
):
    original_request = fetcher._handle_request

    def fail_method(request_method, url, **kwargs):
        result = original_request(request_method, url, **kwargs)
        if request_method == method:
            raise MealieApiError(500, "Update failed")
        return result

    monkeypatch.setattr(fetcher, "_handle_request", fail_method)
    arguments = {"description": "Updated"} if method == "PATCH" else {"ingredients": []}
    with pytest.raises(ToolError, match="Error updating recipe"):
        await invoke("update_recipe", slug="test-recipe", **arguments)
    assert [r["method"] for r in fetcher.requests] == (
        ["GET", "PUT"] if method == "PUT" else [method]
    )


@pytest.mark.parametrize(
    "file_name,explicit_extension,expected",
    [
        ("photo.jpg", None, "jpg"),
        ("photo.JPEG", None, "jpeg"),
        ("photo with spaces.png", None, "png"),
        ("archive.tar.webp", None, "webp"),
        ("photo.jpg", "png", "png"),
        # a leading dot is accepted and stripped, like Mealie itself does
        ("photo.jpg", ".png", "png"),
    ],
)
async def test_upload_recipe_image_sends_extension_form_field(
    invoke, fetcher, tmp_path, file_name, explicit_extension, expected
):
    """Mealie's PUT /recipes/{slug}/image requires a separate `extension` form
    field; omitting it returns 422 Field required."""
    path = tmp_path / file_name
    path.write_bytes(b"image-bytes")

    kwargs = {} if explicit_extension is None else {"extension": explicit_extension}
    await invoke(
        "upload_recipe_image_file", slug="test-recipe", image_path=str(path), **kwargs
    )

    req = fetcher.last("PUT", "/api/recipes/test-recipe/image")
    assert req["data"] == {"extension": expected}
    assert req["files"]["image"] == (file_name, b"image-bytes")
    assert req["json"] is None


async def test_upload_recipe_image_rejects_missing_file(invoke, fetcher, tmp_path):
    with pytest.raises(ToolError):
        await invoke(
            "upload_recipe_image_file",
            slug="test-recipe",
            image_path=str(tmp_path / "nope.jpg"),
        )
    assert fetcher.last("PUT", "/image") is None


async def test_upload_recipe_image_rejects_file_without_extension(
    invoke, fetcher, tmp_path
):
    path = tmp_path / "photo"
    path.write_bytes(b"image-bytes")

    with pytest.raises(ToolError):
        await invoke(
            "upload_recipe_image_file", slug="test-recipe", image_path=str(path)
        )
    assert fetcher.last("PUT", "/image") is None


async def test_upload_recipe_asset_sends_name_icon_and_extension(
    invoke, fetcher, tmp_path
):
    """POST /recipes/{slug}/assets requires name, icon and extension form fields."""
    path = tmp_path / "nutrition notes.pdf"
    path.write_bytes(b"asset-bytes")

    out = await invoke(
        "upload_recipe_asset_file", slug="test-recipe", asset_path=str(path)
    )

    req = fetcher.last("POST", "/api/recipes/test-recipe/assets")
    assert req["data"] == {
        "name": "nutrition notes",
        "icon": "mdi-file",
        "extension": "pdf",
    }
    assert req["files"]["file"] == ("nutrition notes.pdf", b"asset-bytes")
    assert out["fileName"] == "nutrition notes.pdf"


async def test_upload_recipe_asset_honors_explicit_fields(invoke, fetcher, tmp_path):
    path = tmp_path / "scan.pdf"
    path.write_bytes(b"asset-bytes")

    await invoke(
        "upload_recipe_asset_file",
        slug="test-recipe",
        asset_path=str(path),
        name="Original scan",
        icon="mdi-file-pdf-box",
        extension="PDF",
    )

    req = fetcher.last("POST", "/assets")
    assert req["data"] == {
        "name": "Original scan",
        "icon": "mdi-file-pdf-box",
        "extension": "pdf",
    }


async def test_upload_recipe_asset_rejects_missing_file(invoke, fetcher, tmp_path):
    with pytest.raises(ToolError):
        await invoke(
            "upload_recipe_asset_file",
            slug="test-recipe",
            asset_path=str(tmp_path / "nope.pdf"),
        )
    assert fetcher.last("POST", "/assets") is None


async def test_update_recipe_merges_settings_onto_current(invoke, fetcher):
    await invoke("update_recipe", slug="test-recipe", settings={"showAssets": False})

    body = fetcher.last("PATCH", "/api/recipes/")["json"]
    # Mealie drops toggles omitted from a settings PATCH, so the tool reads the
    # current object and sends it whole -- locked must survive untouched.
    assert body["settings"] == {
        "public": False,
        "showNutrition": True,
        "showAssets": False,
        "landscapeView": False,
        "disableComments": False,
        "locked": True,
    }


async def test_update_recipe_settings_reads_current_first(invoke, fetcher):
    await invoke("update_recipe", slug="test-recipe", settings={"public": True})

    # the merge needs the existing settings, so a GET precedes the PATCH
    methods = [r["method"] for r in fetcher.requests]
    assert methods == ["GET", "PATCH"]


async def test_update_recipe_without_settings_issues_no_extra_get(invoke, fetcher):
    await invoke("update_recipe", slug="test-recipe", description="Just a description")

    assert [r["method"] for r in fetcher.requests] == ["PATCH"]
    assert "settings" not in fetcher.last("PATCH", "/api/recipes/")["json"]


async def test_create_recipe_merges_settings_onto_seeded(invoke, fetcher):
    await invoke(
        "create_recipe", name="Visible", instructions=["Cook."], settings={"showAssets": True}
    )

    body = fetcher.last("PUT", "/api/recipes/")["json"]
    assert body["settings"]["showAssets"] is True
    # the toggles Mealie seeded are preserved rather than reset to model defaults
    assert body["settings"]["locked"] is True
    assert body["settings"]["showNutrition"] is True


async def test_create_recipe_without_settings_preserves_seeded(invoke, fetcher):
    await invoke("create_recipe", name="Plain", instructions=["Cook."])

    body = fetcher.last("PUT", "/api/recipes/")["json"]
    assert body["settings"]["locked"] is True
    assert body["settings"]["showAssets"] is True


@pytest.mark.parametrize(
    "tool_name,arguments,method",
    [
        ("create_recipe", {"name": "Combined recipe", "instructions": ["Cook."]}, "PUT"),
        ("update_recipe", {"slug": "test-recipe"}, "PATCH"),
    ],
)
async def test_nutrition_and_settings_can_be_set_together(
    invoke, fetcher, tool_name, arguments, method
):
    await invoke(
        tool_name,
        **arguments,
        nutrition={"calories": 450, "proteinContent": 20},
        settings={"showNutrition": False},
    )

    body = fetcher.last(method, "/api/recipes/")["json"]
    assert body["nutrition"] == {"calories": "450", "proteinContent": "20"}
    assert body["settings"]["showNutrition"] is False
    assert body["settings"]["locked"] is True
    assert body["settings"]["showAssets"] is True


@pytest.mark.parametrize("tool_name", ["create_recipe", "update_recipe"])
@pytest.mark.parametrize("field", ["food", "unit"])
async def test_authoring_validates_nested_ingredients_before_requests(
    invoke, fetcher, tool_name, field
):
    arguments = {
        "ingredients": [{field: {"id": "a0819c33-1a5e-4374-9151-ed85160c0049"}}],
        "instructions": [],
    }
    arguments.update(
        {"slug": "test-recipe"} if tool_name == "update_recipe" else {"name": "Recipe"}
    )
    with pytest.raises(ToolError):
        await invoke(tool_name, **arguments)
    assert fetcher.requests == []


async def test_shared_composition_keeps_deterministic_instruction_links(invoke, fetcher):
    arguments = {
        "ingredients": [{"note": "Onion", "referenceId": "onion"}],
        "instructions": [
            {"text": "Chop", "ingredientReferences": [{"referenceId": "onion"}]}
        ],
    }
    reference_ids = []
    for tool_name, identifier in (
        ("create_recipe", {"name": "Recipe"}),
        ("update_recipe", {"slug": "test-recipe"}),
    ):
        await invoke(tool_name, **identifier, **arguments)
        written = fetcher.last("PUT")["json"]
        reference_id = written["recipeIngredient"][0]["referenceId"]
        assert uuid.UUID(reference_id).version == 4
        assert written["recipeInstructions"][0]["ingredientReferences"] == [
            {"referenceId": reference_id}
        ]
        reference_ids.append(reference_id)
    assert len(set(reference_ids)) == 1


@pytest.mark.parametrize(
    "arguments",
    [
        {"name": ""},
        {"name": " \t"},
        {"image_url": ""},
        {"image_url": " \t"},
        {"ingredients": [{"food": {"name": 123}}]},
        {"instructions": [{"title": "Missing text"}]},
        {"tags": [{"id": "a0819c33-1a5e-4374-9151-ed85160c0049"}]},
        {"tools": [{"name": "Missing id"}]},
        {"settings": {"showAssets": "not-a-bool"}},
        {"nutrition": {"calories": []}},
        {"servings": float("inf")},
        {"ingredients": [{"quantity": float("inf")}]},
    ],
)
async def test_creation_preflights_all_content(invoke, fetcher, arguments):
    with pytest.raises(ToolError):
        await invoke(
            "create_recipe",
            **{"name": "Recipe", "ingredients": ["1 onion"], "instructions": ["Cook."], **arguments},
        )
    assert fetcher.requests == []


@pytest.mark.parametrize(
    "stage,method,endpoint,occurrence",
    [
        ("fetch", "GET", "/api/recipes/test-recipe", 1),
        ("populate", "PUT", "/api/recipes/test-recipe", 1),
        ("image", "POST", "/api/recipes/test-recipe/image", 1),
        ("fetch_image", "GET", "/api/recipes/test-recipe", 2),
    ],
)
async def test_creation_failures_return_recoverable_progress(
    invoke, fetcher, monkeypatch, caplog, stage, method, endpoint, occurrence
):
    original_request = fetcher._handle_request
    matching_calls = 0

    def fail_stage(request_method, url, **kwargs):
        nonlocal matching_calls
        result = original_request(request_method, url, **kwargs)
        if (request_method, url) == (method, endpoint):
            matching_calls += 1
            if matching_calls == occurrence:
                raise MealieApiError(500, "private-api-response")
        return result

    monkeypatch.setattr(fetcher, "_handle_request", fail_stage)
    caplog.set_level(logging.DEBUG, logger="mealie-mcp")
    with pytest.raises(ToolError) as error:
        await invoke(
            "create_recipe",
            name="private-recipe-name",
            ingredients=["private-ingredient"],
            instructions=["private-step"],
            image_url="https://example.com/private-image",
        )
    # FastMCP prefixes ToolError with the tool name; the recovery object follows.
    message = str(error.value)
    recovery = json.loads(message[message.index("{") :])
    assert recovery["created_slug"] == fetcher.created_slug
    assert recovery["stage"] == stage
    assert sum(
        r["method"] == "POST" and r["url"] == "/api/recipes"
        for r in fetcher.requests
    ) == 1
    assert all(r["method"] != "DELETE" for r in fetcher.requests)
    assert "private-api-response" not in message
    for private in (
        "private-recipe-name",
        "private-ingredient",
        "private-step",
        "private-image",
        "private-api-response",
        fetcher.created_slug,
    ):
        assert private not in caplog.text


async def test_initial_creation_failure_does_not_claim_a_created_recipe(
    invoke, fetcher
):
    fetcher.fail_on("/api/recipes", 500)
    with pytest.raises(ToolError) as error:
        await invoke("create_recipe", name="Recipe", instructions=["Cook."])
    assert "created_slug" not in str(error.value)
    assert len(fetcher.requests) == 1


async def test_basic_creation_failure_exposes_created_slug(invoke, fetcher):
    fetcher.fail_on("/api/recipes/test-recipe", 500)
    with pytest.raises(ToolError) as error:
        await invoke("create_recipe", name="Recipe", instructions=["Cook."])
    message = str(error.value)
    recovery = json.loads(message[message.index("{") :])
    assert recovery["created_slug"] == fetcher.created_slug
    assert recovery["stage"] == "fetch"
    assert [r["method"] for r in fetcher.requests] == ["POST", "GET"]


async def test_import_fetch_failure_exposes_created_slug(invoke, fetcher, monkeypatch):
    monkeypatch.setattr(
        fetcher, "import_recipe_from_url", lambda *args, **kwargs: fetcher.created_slug
    )
    fetcher.fail_on("/api/recipes/test-recipe", 500)
    with pytest.raises(ToolError) as error:
        await invoke("import_recipe_from_url", url="https://example.com/recipe")
    message = str(error.value)
    recovery = json.loads(message[message.index("{") :])
    assert recovery["created_slug"] == fetcher.created_slug
    assert recovery["stage"] == "fetch"
    assert [r["method"] for r in fetcher.requests] == ["GET"]


@pytest.mark.parametrize(
    "tool_name,arguments,method",
    [
        ("create_recipe", {"name": "Recipe", "instructions": ["Cook."]}, "PUT"),
        ("update_recipe", {"slug": "test-recipe"}, "PATCH"),
    ],
)
async def test_authoring_accepts_fractional_servings(
    invoke, fetcher, tool_name, arguments, method
):
    result = await invoke(tool_name, **arguments, servings=2.5)
    assert result["recipeServings"] == 2.5
    assert fetcher.last(method)["json"]["recipeServings"] == 2.5
    assert "created_slug" not in result
    assert "stage" not in result


async def test_concise_recipe_accepts_fractional_and_nullable_response(invoke, fetcher):
    fetcher.recipe.update(
        recipeServings=2.5,
        recipeYieldQuantity=1.5,
        dateAdded=None,
        dateUpdated=None,
        createdAt=None,
        updatedAt=None,
        recipeInstructions=None,
        recipeCategory=None,
        tags=None,
        nutrition=None,
        settings=None,
        assets=None,
        notes=None,
        extras=None,
        comments=None,
    )
    result = await invoke("get_recipe", slug="test-recipe", concise=True)
    assert result["recipeServings"] == 2.5
    assert result["recipeYieldQuantity"] == 1.5
    assert "tags" not in result


@pytest.mark.parametrize("tool_name", ["create_recipe", "update_recipe"])
async def test_authoring_preserves_unmodeled_and_nullable_fetched_fields(
    invoke, fetcher, tool_name
):
    fetcher.recipe.update(
        futureField={"nested": [1, None]},
        recipeServings=2.5,
        recipeYieldQuantity=1.5,
        dateAdded=None,
        recipeCategory=None,
        nutrition=None,
        settings={**fetcher.recipe["settings"], "futureToggle": True},
        tools=[{"id": "t", "name": "Tool", "slug": "tool", "futureField": True}],
    )
    original = deepcopy(fetcher.recipe)
    arguments = {"ingredients": [], "instructions": []}
    if tool_name == "update_recipe":
        arguments["slug"] = "test-recipe"
    else:
        arguments.update(name="Recipe", ingredients=[{"note": "Salt"}])
    await invoke(tool_name, **arguments)
    written = fetcher.last("PUT")["json"]
    for field in (
        "futureField", "recipeServings", "recipeYieldQuantity", "dateAdded",
        "recipeCategory", "nutrition", "settings", "tools",
    ):
        assert written[field] == original[field]
    assert written["recipeIngredient"] == (
        [] if tool_name == "update_recipe" else [{"note": "Salt", "isFood": True, "disableAmount": False}]
    )
    assert written["recipeInstructions"] == []


async def test_creation_none_leaves_content_unchanged_and_empty_lists_clear(
    invoke, fetcher
):
    fetcher.recipe.update(
        recipeIngredient=[{"note": "Keep", "futureField": True}],
        recipeInstructions=None,
        tags=[{"id": "t", "name": "Tag", "slug": "tag"}],
    )
    await invoke(
        "create_recipe", name="Recipe", ingredients=None, instructions=["Cook."], tags=[]
    )
    written = fetcher.last("PUT")["json"]
    assert written["recipeIngredient"] == [{"note": "Keep", "futureField": True}]
    assert written["recipeInstructions"][0]["text"] == "Cook."
    assert written["tags"] == []


PLACEHOLDER_STEP = {
    "id": "placeholder",
    "text": "Recipe steps as well as other fields in the recipe page support markdown syntax.",
    "ingredientReferences": [],
}


async def test_create_recipe_empty_instructions_replace_placeholder_step(
    invoke, fetcher
):
    fetcher.recipe["recipeInstructions"] = [PLACEHOLDER_STEP]
    result = await invoke(
        "create_recipe", name="Recipe", ingredients=[{"note": "Salt"}], instructions=[]
    )
    assert fetcher.last("PUT")["json"]["recipeInstructions"] == []
    assert result["recipeInstructions"] == []


async def test_create_recipe_instructions_replace_placeholder_step(invoke, fetcher):
    fetcher.recipe["recipeInstructions"] = [PLACEHOLDER_STEP]
    await invoke("create_recipe", name="Recipe", instructions=["Cook."])
    steps = fetcher.last("PUT")["json"]["recipeInstructions"]
    assert [step["text"] for step in steps] == ["Cook."]


@pytest.mark.parametrize("tool_name", ["create_recipe", "update_recipe"])
async def test_settings_merge_preserves_unknown_keys_with_nutrition_replacement(
    invoke, fetcher, tool_name
):
    fetcher.recipe["settings"] = {"locked": True, "futureToggle": True}
    fetcher.recipe["nutrition"] = {"calories": "300", "proteinContent": "20"}
    arguments = (
        {"name": "Recipe", "instructions": ["Cook."]}
        if tool_name == "create_recipe"
        else {"slug": "test-recipe"}
    )
    await invoke(
        tool_name, **arguments, settings={"showAssets": False}, nutrition={}
    )
    written = fetcher.last("PUT" if tool_name == "create_recipe" else "PATCH")["json"]
    assert written["settings"] == {
        "locked": True, "futureToggle": True, "showAssets": False,
    }
    assert written["nutrition"] == {}


def test_recipe_composition_is_pure_and_handles_nullable_settings():
    current = {"futureField": {"nested": []}, "settings": None, "nutrition": None}
    changes = {"settings": {"showAssets": False}}
    original = deepcopy(current)
    composed = _compose_recipe(current, changes)
    composed["futureField"]["nested"].append(1)
    composed["settings"]["showAssets"] = True
    assert current == original
    assert changes == {"settings": {"showAssets": False}}
    assert composed["nutrition"] is None


@pytest.mark.parametrize("tool_name", ["create_recipe", "update_recipe"])
async def test_authoring_handles_nullable_current_settings(invoke, fetcher, tool_name):
    fetcher.recipe["settings"] = None
    arguments = (
        {"name": "Recipe", "instructions": ["Cook."]}
        if tool_name == "create_recipe"
        else {"slug": "test-recipe"}
    )
    await invoke(tool_name, **arguments, settings={"showAssets": False})
    written = fetcher.last("PUT" if tool_name == "create_recipe" else "PATCH")["json"]
    assert written["settings"] == {"showAssets": False}


async def test_recipe_logs_exclude_search_content_and_validation_details(
    invoke, fetcher, caplog
):
    caplog.set_level(logging.DEBUG, logger="mealie-mcp")
    await invoke(
        "get_recipes",
        search="private-search",
        tags=["private-tag"],
        categories=["private-category"],
    )
    await invoke(
        "create_recipe",
        name="private-name",
        org_url="https://example.com/private-source",
        instructions=["private-step"],
    )
    await invoke("get_recipe", slug="private-slug")
    with pytest.raises(ToolError):
        await invoke(
            "create_recipe",
            name="private-name",
            ingredients=[{"food": {"id": "private-validation-input"}}],
            instructions=[],
        )
    for private in (
        "private-search", "private-tag", "private-category", "private-name",
        "private-source", "private-slug", "private-validation-input", "private-step",
    ):
        assert private not in caplog.text


def test_recipe_api_upload_logs_exclude_filenames_and_identifiers(fetcher, caplog):
    caplog.set_level(logging.DEBUG, logger="mealie-mcp")
    fetcher.upload_recipe_image("private-slug", b"private-content", "private-file.png")
    fetcher.upload_recipe_asset("private-slug", b"private-content", "private-file.pdf")
    for private in ("private-slug", "private-content", "private-file"):
        assert private not in caplog.text


UNIT_ID = "4009568d-8d6c-4255-ba05-e1b47c91fd3c"
FOOD_ID = "ae1eb329-ae8a-4c26-b580-5999cdc6abb4"


def _dutch_parse(text, quantity, unit=None, food=None, note=""):
    """A Mealie parse result; records without an id are unmatched vocabulary."""
    return {
        "input": text,
        "confidence": {"average": 0.99},
        "ingredient": {
            "quantity": quantity,
            "unit": unit,
            "food": food,
            "note": note,
            "display": text,
            "originalText": text,
            "referenceId": "40d6064b-13c2-4a34-9aa7-189e9f5bad3d",
        },
    }


@pytest.mark.parametrize("tool_name", ["create_recipe", "update_recipe"])
async def test_string_ingredients_resolve_through_parser(invoke, fetcher, tool_name):
    fetcher.responses["POST", "/api/parser/ingredients"] = [
        _dutch_parse(
            "2 el olijfolie",
            2,
            unit={"id": UNIT_ID, "name": "eetlepel", "abbreviation": "el"},
            food={"id": FOOD_ID, "name": "olijfolie", "labelId": "x"},
        ),
        _dutch_parse(
            "1 stengel bleekselderij",
            1,
            food={"id": None, "name": "stengel bleekselderij"},
        ),
        _dutch_parse("0.25 tl zout", 0.25, unit={"id": None, "name": "tl"},
                     food={"id": None, "name": "zout"}, note="fijn"),
    ]
    identifier = (
        {"name": "Soep", "instructions": []}
        if tool_name == "create_recipe"
        else {"slug": "test-recipe"}
    )
    result = await invoke(
        tool_name,
        **identifier,
        ingredients=[
            "2 el olijfolie",
            {"note": "Structured", "quantity": 3},
            "1 stengel bleekselderij",
            "0,25 tl zout",
        ],
    )

    assert fetcher.last("POST", "/api/parser/ingredients")["json"] == {
        "ingredients": ["2 el olijfolie", "1 stengel bleekselderij", "0.25 tl zout"],
        "parser": "nlp",
    }
    written = fetcher.last("PUT", "/api/recipes/")["json"]["recipeIngredient"]
    assert written[0]["quantity"] == 2
    assert written[0]["unit"]["id"] == UNIT_ID
    assert written[0]["food"]["id"] == FOOD_ID
    assert written[0]["originalText"] == "2 el olijfolie"
    assert "note" not in written[0]
    # structured ingredients pass through unchanged
    assert written[1]["note"] == "Structured" and written[1]["quantity"] == 3
    assert written[2]["quantity"] == 1
    assert "food" not in written[2] and "unit" not in written[2]
    assert written[2]["note"] == "stengel bleekselderij"
    assert written[3]["quantity"] == 0.25
    assert written[3]["note"] == "tl zout fijn"
    assert result["unmatched_ingredients"] == [
        {"index": 2, "input": "1 stengel bleekselderij",
         "food": "stengel bleekselderij", "unit": None},
        {"index": 3, "input": "0,25 tl zout", "food": "zout", "unit": "tl"},
    ]


async def test_fully_matched_ingredients_report_nothing_unmatched(invoke, fetcher):
    result = await invoke(
        "create_recipe", name="Recipe", ingredients=["1 onion"], instructions=[]
    )
    assert "unmatched_ingredients" not in result


async def test_structured_only_ingredients_skip_the_parser(invoke, fetcher):
    await invoke(
        "create_recipe", name="Recipe", ingredients=[{"note": "Salt"}], instructions=[]
    )
    assert fetcher.last("POST", "/api/parser/ingredients") is None


@pytest.mark.parametrize("tool_name", ["create_recipe", "update_recipe"])
async def test_ingredient_parse_failure_stops_before_writing(invoke, fetcher, tool_name):
    fetcher.fail_on("/api/parser/ingredients", 500)
    identifier = (
        {"name": "Recipe", "instructions": []}
        if tool_name == "create_recipe"
        else {"slug": "test-recipe"}
    )
    with pytest.raises(ToolError, match="HTTP 500"):
        await invoke(tool_name, **identifier, ingredients=["1 onion"])
    assert [r["url"] for r in fetcher.requests] == ["/api/parser/ingredients"]


async def test_malformed_parse_response_is_rejected(invoke, fetcher):
    fetcher.responses["POST", "/api/parser/ingredients"] = []
    with pytest.raises(ToolError, match="unexpected ingredient parse result"):
        await invoke(
            "create_recipe", name="Recipe", ingredients=["1 onion"], instructions=[]
        )
    assert all(r["method"] != "PUT" for r in fetcher.requests)


# Mealie's pagination envelope uses snake_case keys.
RECIPE_PAGE = {
    "page": 1,
    "per_page": 50,
    "total": 2,
    "total_pages": 1,
    "next": None,
    "previous": None,
    "items": [
        {
            "id": "r1",
            "name": "Stamppot",
            "slug": "stamppot",
            "householdId": OWN_HOUSEHOLD_ID,
            "description": "Winter classic",
            "image": "abc",
            "totalTime": "45 min",
            "tags": [{"id": "t1", "name": "Quick", "slug": "quick"}],
            "recipeCategory": [{"id": "c1", "name": "Dinner", "slug": "dinner"}],
            "tools": [
                {"id": "k1", "name": "Pan", "slug": "pan", "householdsWithTool": []}
            ],
        },
        {
            "id": "r2",
            "name": "Soep",
            "slug": "soep",
            "householdId": OTHER_HOUSEHOLD_ID.upper(),
            "tags": None,
            "totalTime": None,
        },
    ],
}


def _calls(fetcher):
    return [(r["method"], r["url"]) for r in fetcher.requests]


async def test_get_recipes_is_concise_by_default(invoke, fetcher):
    fetcher.responses["GET", "/api/recipes"] = RECIPE_PAGE
    out = await invoke("get_recipes", search="pot", per_page=50, tags=["quick"])
    assert out == {
        "page": 1,
        "perPage": 50,
        "total": 2,
        "totalPages": 1,
        "items": [
            {
                "id": "r1",
                "name": "Stamppot",
                "slug": "stamppot",
                "tags": ["Quick"],
                "totalTime": "45 min",
                "rating": None,
                "userRating": None,
                "household": "luchtenberg",
            },
            {
                "id": "r2",
                "name": "Soep",
                "slug": "soep",
                "tags": [],
                "rating": None,
                "userRating": None,
                "household": "neighbours",
            },
        ],
    }
    request = fetcher.last("GET", url_contains="/api/recipes")
    assert request["params"]["search"] == "pot"
    assert request["params"]["perPage"] == 50
    assert request["params"]["tags"] == ["quick"]
    assert "concise" not in request["params"]


async def test_get_recipes_without_households_is_unfiltered(invoke, fetcher):
    fetcher.responses["GET", "/api/recipes"] = RECIPE_PAGE
    await invoke("get_recipes")
    assert "households" not in fetcher.last("GET", url_contains="/api/recipes")["params"]
    assert _calls(fetcher) == [
        ("GET", "/api/recipes"),
        ("GET", "/api/users/self/ratings"),
        ("GET", "/api/groups/households"),
    ]
    assert fetcher.last("GET", url_contains="/api/groups")["params"] == {"perPage": -1}


async def test_get_recipes_full_response_skips_household_lookup(invoke, fetcher):
    fetcher.responses["GET", "/api/recipes"] = RECIPE_PAGE
    out = await invoke("get_recipes", concise=False)
    expected = deepcopy(RECIPE_PAGE)
    for item in expected["items"]:
        item.update(rating=None, userRating=None)
    assert out == {
        "page": 1,
        "perPage": 50,
        "total": 2,
        "totalPages": 1,
        "items": expected["items"],
    }
    assert _calls(fetcher) == [("GET", "/api/recipes"), ("GET", "/api/users/self/ratings")]


async def test_get_recipes_empty_page_skips_household_lookup(invoke, fetcher):
    fetcher.responses["GET", "/api/recipes"] = {"items": [], "total": 0}
    assert (await invoke("get_recipes"))["items"] == []
    assert _calls(fetcher) == [("GET", "/api/recipes")]


async def test_get_recipes_self_resolves_own_household(invoke, fetcher):
    fetcher.responses["GET", "/api/recipes"] = RECIPE_PAGE
    out = await invoke("get_recipes", households=["self"])
    assert fetcher.last("GET", url_contains="/api/recipes")["params"][
        "households"
    ] == [OWN_HOUSEHOLD_ID]
    assert sorted(_calls(fetcher)) == [
        ("GET", "/api/groups/households"),
        ("GET", "/api/recipes"),
        ("GET", "/api/users/self"),
        ("GET", "/api/users/self/ratings"),
    ]
    assert out["items"][0]["household"] == "luchtenberg"


async def test_get_recipes_self_lookup_skipped_without_self(invoke, fetcher):
    fetcher.responses["GET", "/api/recipes"] = RECIPE_PAGE
    await invoke("get_recipes", households=["neighbours"])
    assert ("GET", "/api/users/self") not in _calls(fetcher)


@pytest.mark.parametrize(
    "value", ["neighbours", "Neighbours", OTHER_HOUSEHOLD_ID, OTHER_HOUSEHOLD_ID.upper()]
)
async def test_get_recipes_accepts_household_slug_and_id(invoke, fetcher, value):
    fetcher.responses["GET", "/api/recipes"] = RECIPE_PAGE
    await invoke("get_recipes", households=[value])
    assert fetcher.last("GET", url_contains="/api/recipes")["params"][
        "households"
    ] == [OTHER_HOUSEHOLD_ID]


async def test_get_recipes_multiple_households_deduplicated(invoke, fetcher):
    fetcher.responses["GET", "/api/recipes"] = RECIPE_PAGE
    await invoke(
        "get_recipes", households=["self", "luchtenberg", OTHER_HOUSEHOLD_ID]
    )
    assert fetcher.last("GET", url_contains="/api/recipes")["params"][
        "households"
    ] == [OWN_HOUSEHOLD_ID, OTHER_HOUSEHOLD_ID]


async def test_get_recipes_unknown_household_errors(invoke, fetcher):
    with pytest.raises(ToolError) as error:
        await invoke("get_recipes", households=["luchtenberg", "nobody"])
    message = str(error.value)
    assert "Unknown household(s): nobody" in message
    assert "luchtenberg, neighbours" in message
    assert not any(r["url"] == "/api/recipes" for r in fetcher.requests)


async def test_get_recipes_household_lookup_happens_once(invoke, fetcher):
    fetcher.responses["GET", "/api/recipes"] = RECIPE_PAGE
    await invoke("get_recipes", households=["self", "neighbours"])
    assert _calls(fetcher).count(("GET", "/api/groups/households")) == 1


async def test_get_recipes_unknown_household_id_in_items_falls_back(invoke, fetcher):
    page = deepcopy(RECIPE_PAGE)
    page["items"][0]["householdId"] = "11111111-1111-4111-8111-111111111111"
    fetcher.responses["GET", "/api/recipes"] = page
    out = await invoke("get_recipes")
    assert out["items"][0]["household"] == "11111111-1111-4111-8111-111111111111"


async def test_get_recipes_rejects_malformed_household_list(invoke, fetcher):
    fetcher.responses["GET", "/api/groups/households"] = {"detail": "nope"}
    with pytest.raises(ToolError, match="unexpected household list"):
        await invoke("get_recipes", households=["self"])


@pytest.mark.parametrize("concise", [False, True])
async def test_get_recipes_surfaces_failures(invoke, fetcher, concise):
    fetcher.fail_on("/api/recipes", 500)
    with pytest.raises(ToolError, match="Error fetching recipes"):
        await invoke("get_recipes", concise=concise)


@pytest.mark.parametrize("url", ["/api/users/self", "/api/groups/households"])
async def test_get_recipes_surfaces_household_lookup_failures(invoke, fetcher, url):
    fetcher.fail_on(url, 500)
    with pytest.raises(ToolError, match="Error fetching recipes"):
        await invoke("get_recipes", households=["self"])


async def test_get_recipes_rejects_invalid_arguments(invoke):
    with pytest.raises(ToolError):
        await invoke("get_recipes", concise="sometimes")
    with pytest.raises(ToolError):
        await invoke("get_recipes", households="self")


async def test_whoami_returns_user_household_and_group(invoke, fetcher):
    out = await invoke("whoami")
    assert out == {
        "username": "tester",
        "household": {
            "id": OWN_HOUSEHOLD_ID,
            "slug": "luchtenberg",
            "name": "Luchtenberg",
        },
        "group": {
            "id": "5f3a1b2c-3d4e-4f5a-8b6c-7d8e9f0a1b03",
            "slug": "home",
            "name": "Home",
        },
    }
    assert _calls(fetcher) == [("GET", "/api/users/self")]


async def test_whoami_surfaces_failures(invoke, fetcher):
    fetcher.fail_on("/api/users/self", 401)
    with pytest.raises(ToolError, match="Error fetching current user.*401"):
        await invoke("whoami")
