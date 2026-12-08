"""Shrink Mealie objects before they are returned to the model.

Mealie nests full unit, food, and label records into every ingredient and
shopping-list item, with timestamps, group ids, colours, and aliases a model
never needs. These helpers only shape tool output; write paths keep reading
and sending Mealie's full objects.
"""

from typing import Any, Dict, List, Optional

# Bookkeeping fields no tool takes as input.
DROPPED_KEYS = frozenset(
    {"createdAt", "updatedAt", "groupId", "color", "householdsWithIngredientFood"}
)
# Dropped only when empty, because a filled one carries user data.
DROPPED_WHEN_EMPTY = frozenset({"extras", "description", "aliases"})


def slim(value: Any) -> Any:
    """Drop bookkeeping fields recursively and reduce labels to their name.

    Removes createdAt, updatedAt, groupId, color, and
    householdsWithIngredientFood everywhere; extras, description, and aliases
    only when empty. A nested ``label`` object becomes its name.
    """
    if isinstance(value, list):
        return [slim(item) for item in value]
    if not isinstance(value, dict):
        return value
    slimmed = {}
    for key, item in value.items():
        if key in DROPPED_KEYS:
            continue
        if key in DROPPED_WHEN_EMPTY and item in (None, "", {}, []):
            continue
        if key == "label" and isinstance(item, dict):
            slimmed[key] = item.get("name")
            continue
        slimmed[key] = slim(item)
    return slimmed


def _number(value: Any) -> Any:
    """500.0 reads as 500; other values pass through."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _name(value: Any) -> Optional[str]:
    return value.get("name") if isinstance(value, dict) else None


def concise_ingredient(ingredient: Dict[str, Any]) -> Dict[str, Any]:
    """Flatten an ingredient line to qty, unit, food, food_id, and note.

    Empty values are left out. A sub-recipe line carries referenced_recipe
    ({name, slug}) instead of a food, and a section heading keeps its title.
    A line Mealie never parsed keeps its text in note.
    """
    line: Dict[str, Any] = {}
    if ingredient.get("title"):
        line["title"] = ingredient["title"]
    if ingredient.get("quantity"):
        line["qty"] = _number(ingredient["quantity"])
    unit = _name(ingredient.get("unit"))
    if unit:
        line["unit"] = unit
    food = ingredient.get("food")
    if _name(food):
        line["food"] = food["name"]
        if food.get("id"):
            line["food_id"] = food["id"]
    linked = ingredient.get("referencedRecipe")
    if isinstance(linked, dict):
        line["referenced_recipe"] = {
            "name": linked.get("name"),
            "slug": linked.get("slug"),
        }
    note = ingredient.get("note")
    if not note and not (unit or "food" in line or "referenced_recipe" in line):
        # Unparsed lines only have their text in display or originalText.
        note = ingredient.get("display") or ingredient.get("originalText")
    if note:
        line["note"] = note
    return line


def _display(item: Dict[str, Any]) -> str:
    return item.get("display") or item.get("note") or _name(item.get("food")) or ""


def compact_shopping_list(shopping_list: Dict[str, Any]) -> Dict[str, Any]:
    """Reduce a shopping list to id, name, its recipes, and its items' text.

    Label settings and the embedded recipe and item records are dropped.
    item_count and items appear when Mealie returned the list's items (list
    summaries do not); each item keeps its id, display text, and checked.
    """
    compact: Dict[str, Any] = {
        "id": shopping_list.get("id"),
        "name": shopping_list.get("name"),
    }
    recipes = []
    for reference in shopping_list.get("recipeReferences") or []:
        if not isinstance(reference, dict):
            continue
        recipe = reference.get("recipe") if isinstance(reference.get("recipe"), dict) else {}
        recipes.append(
            {
                "id": reference.get("recipeId") or recipe.get("id"),
                "name": recipe.get("name"),
                "quantity": _number(reference.get("recipeQuantity")),
            }
        )
    compact["recipes"] = recipes
    items = shopping_list.get("listItems")
    if isinstance(items, list):
        items = [item for item in items if isinstance(item, dict)]
        compact["item_count"] = len(items)
        compact["items"] = [
            {
                "id": item.get("id"),
                "display": _display(item),
                "checked": bool(item.get("checked")),
            }
            for item in items
        ]
    return compact


def compact_mealplan_entry(entry: Dict[str, Any]) -> Dict[str, Any]:
    """Reduce a meal plan entry to id, date, entry_type, and its recipe link.

    name is the recipe's name, or the entry title when no recipe is linked;
    text appears only when the entry has a note.
    """
    recipe = entry.get("recipe") if isinstance(entry.get("recipe"), dict) else {}
    compact = {
        "id": entry.get("id"),
        "date": entry.get("date"),
        "entry_type": entry.get("entryType"),
        "recipe_id": entry.get("recipeId") or recipe.get("id"),
        "name": recipe.get("name") or entry.get("title"),
        "slug": recipe.get("slug"),
    }
    if entry.get("text"):
        compact["text"] = entry["text"]
    return compact


def compact_mealplan_entries(entries: Any) -> List[Dict[str, Any]]:
    if not isinstance(entries, list):
        raise ValueError("Mealie returned an unexpected meal plan list")
    return [compact_mealplan_entry(entry) for entry in entries if isinstance(entry, dict)]
