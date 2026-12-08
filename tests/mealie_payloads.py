"""Realistic Mealie payloads for response-size tests.

Shaped like what Mealie 2.x returns: every ingredient line and shopping-list
item embeds the full unit, food, and label records, and a sub-recipe line
embeds the whole linked recipe.
"""

from copy import deepcopy

from conftest import BASE_RECIPE, OWN_HOUSEHOLD_ID, OTHER_HOUSEHOLD_ID

GROUP_ID = "5f3a1b2c-3d4e-4f5a-8b6c-7d8e9f0a1b03"
STAMP = {"createdAt": "2026-08-03T02:15:22.603088Z", "updatedAt": "2026-08-03T02:15:22.603092Z"}

LABEL_NAMES = [
    "Groente", "Fruit", "Vlees", "Vis", "Zuivel", "Kaas", "Brood", "Pasta & rijst",
    "Conserven", "Kruiden", "Sauzen", "Bakken", "Ontbijt", "Snacks", "Dranken",
    "Diepvries", "Huishouden", "Verzorging", "Baby", "Overig",
]
LABELS = [
    {
        "name": name,
        "color": "#E53935",
        "groupId": GROUP_ID,
        "id": f"{index:08d}-1a1a-4b4b-8c8c-0d0d0d0d0d0d",
    }
    for index, name in enumerate(LABEL_NAMES)
]


def unit(index, name, abbreviation):
    return {
        "id": f"{index:08d}-2b2b-4c4c-8d8d-1e1e1e1e1e1e",
        "name": name,
        "pluralName": f"{name}s",
        "description": "",
        "extras": {},
        "fraction": True,
        "abbreviation": abbreviation,
        "pluralAbbreviation": abbreviation,
        "useAbbreviation": True,
        "aliases": [],
        **STAMP,
    }


def food(index, name, label=2):
    return {
        "id": f"{index:08d}-3c3c-4d4d-8e8e-2f2f2f2f2f2f",
        "name": name,
        "pluralName": None,
        "description": "",
        "extras": {},
        "labelId": LABELS[label]["id"],
        "aliases": [],
        "householdsWithIngredientFood": [OWN_HOUSEHOLD_ID, OTHER_HOUSEHOLD_ID],
        "label": deepcopy(LABELS[label]),
        **STAMP,
    }


GRAM = unit(1, "gram", "g")
PIECE = unit(2, "stuk", "st")
TEASPOON = unit(3, "theelepel", "tl")
TABLESPOON = unit(4, "eetlepel", "el")
GROUND_BEEF = food(1, "rundergehakt", 2)


def line(index, quantity, unit_record, food_record, note="", display=None):
    return {
        "quantity": quantity,
        "unit": deepcopy(unit_record),
        "food": deepcopy(food_record),
        "note": note,
        "isFood": True,
        "disableAmount": False,
        "display": display
        or f"{quantity:g} {unit_record['abbreviation']} {food_record['name']} {note}".strip(),
        "title": None,
        "originalText": None,
        "referenceId": f"{index:08d}-4d4d-4e4e-8f8f-3a3a3a3a3a3a",
        "referencedRecipe": None,
    }


SPICE_MIX = {
    **BASE_RECIPE,
    "id": "66666666-6666-4666-8666-666666666666",
    "name": "Tacokruiden",
    "slug": "tacokruiden",
    "description": "Huisgemaakte kruidenmix",
    "recipeIngredient": [
        line(90 + i, 1, TEASPOON, food(90 + i, name, 9))
        for i, name in enumerate(["komijn", "paprikapoeder", "chilipoeder", "oregano"])
    ],
    "recipeInstructions": [{"id": None, "title": "", "summary": "", "text": "Mengen.", "ingredientReferences": []}],
    **STAMP,
}

TACO_INGREDIENTS = [
    {**line(0, 0, GRAM, food(0, "x")), "unit": None, "food": None, "quantity": 0,
     "title": "Vulling", "note": "", "display": ""},
    line(1, 500, GRAM, GROUND_BEEF),
    line(2, 1, PIECE, food(2, "ui", 0), "gesnipperd"),
    line(3, 2, PIECE, food(3, "knoflookteen", 0), "geperst"),
    line(4, 1, PIECE, food(4, "rode paprika", 0), "in blokjes"),
    line(5, 400, GRAM, food(5, "zwarte bonen", 8), "uitgelekt"),
    line(6, 200, GRAM, food(6, "mais", 8)),
    line(7, 2, TABLESPOON, food(7, "tomatenpuree", 8)),
    line(8, 1, TABLESPOON, food(8, "olijfolie", 10)),
    line(9, 150, GRAM, food(9, "geraspte kaas", 5)),
    line(10, 8, PIECE, food(10, "taco shells", 7)),
    line(11, 1, PIECE, food(11, "avocado", 1)),
    line(12, 1, PIECE, food(12, "limoen", 1)),
    line(13, 100, GRAM, food(13, "zure room", 4)),
    {
        **line(14, 2, TABLESPOON, GROUND_BEEF),
        "food": None,
        "display": "2 el Tacokruiden",
        "referencedRecipe": deepcopy(SPICE_MIX),
    },
    {
        **line(15, 0, GRAM, GROUND_BEEF),
        "unit": None,
        "food": None,
        "quantity": 0,
        "note": "",
        "display": "zout en peper naar smaak",
        "originalText": "zout en peper naar smaak",
    },
]

TACO_RECIPE = {
    **BASE_RECIPE,
    "id": "77777777-7777-4777-8777-777777777777",
    "name": "Taco vulling",
    "slug": "taco-vulling",
    "description": "",
    "recipeServings": 4,
    "recipeYieldQuantity": 0,
    "recipeYield": "",
    "totalTime": "30 min",
    "orgURL": None,
    "tags": [{"id": "t-1", "name": "Mexicaans", "slug": "mexicaans"}],
    "tools": [{"id": "k-1", "name": "Koekenpan", "slug": "koekenpan", "householdsWithTool": [OWN_HOUSEHOLD_ID]}],
    "recipeCategory": [{"id": "c-1", "name": "Diner", "slug": "diner"}],
    "rating": 4,
    "lastMade": "2026-11-20T18:00:00",
    "extras": {},
    "recipeIngredient": TACO_INGREDIENTS,
    "recipeInstructions": [
        {"id": f"i-{n}", "title": "", "summary": "", "text": text, "ingredientReferences": []}
        for n, text in enumerate([
            "Bak het gehakt rul in de olijfolie.",
            "Voeg ui, knoflook en paprika toe en bak 5 minuten mee.",
            "Roer tomatenpuree en tacokruiden erdoor, voeg bonen en mais toe.",
            "Laat 10 minuten pruttelen en serveer in de taco shells met de toppings.",
        ])
    ],
    "nutrition": {"calories": "650"},
    **STAMP,
}

LIST_ID = "88888888-8888-4888-8888-888888888888"


def list_item(index, food_record, unit_record, quantity, label=2):
    return {
        "quantity": quantity,
        "unit": deepcopy(unit_record),
        "food": deepcopy(food_record),
        "note": "",
        "isFood": True,
        "disableAmount": False,
        "display": f"{quantity:g} {unit_record['abbreviation']} {food_record['name']}",
        "shoppingListId": LIST_ID,
        "checked": index == 0,
        "position": index,
        "foodId": food_record["id"],
        "labelId": LABELS[label]["id"],
        "unitId": unit_record["id"],
        "extras": {},
        "id": f"{index:08d}-5e5e-4f4f-8a8a-4b4b4b4b4b4b",
        "groupId": GROUP_ID,
        "householdId": OWN_HOUSEHOLD_ID,
        "label": deepcopy(LABELS[label]),
        "recipeReferences": [
            {
                "recipeId": TACO_RECIPE["id"],
                "recipeQuantity": quantity,
                "recipeScale": 1,
                "recipeNote": None,
                "id": f"{index:08d}-6f6f-4a4a-8b8b-5c5c5c5c5c5c",
                "shoppingListItemId": f"{index:08d}-5e5e-4f4f-8a8a-4b4b4b4b4b4b",
            }
        ],
        **STAMP,
    }


SHOPPING_LIST = {
    "name": "Weekboodschappen",
    "extras": {},
    **STAMP,
    "groupId": GROUP_ID,
    "userId": BASE_RECIPE["userId"],
    "id": LIST_ID,
    "householdId": OWN_HOUSEHOLD_ID,
    "recipeReferences": [
        {
            "id": "99999999-9999-4999-8999-999999999999",
            "shoppingListId": LIST_ID,
            "recipeId": TACO_RECIPE["id"],
            "recipeQuantity": 1.0,
            "recipe": {
                key: deepcopy(TACO_RECIPE[key])
                for key in (
                    "id", "userId", "householdId", "groupId", "name", "slug",
                    "recipeServings", "recipeYieldQuantity", "recipeYield",
                    "totalTime", "description", "recipeCategory", "tags", "tools",
                    "rating", "orgURL", "dateAdded", "dateUpdated", "createdAt",
                    "updatedAt", "lastMade", "recipeIngredient",
                )
            },
        }
    ],
    "labelSettings": [
        {
            "shoppingListId": LIST_ID,
            "labelId": label["id"],
            "position": position,
            "id": f"{position:08d}-7a7a-4b4b-8c8c-6d6d6d6d6d6d",
            "label": deepcopy(label),
        }
        for position, label in enumerate(LABELS)
    ],
    "listItems": [
        list_item(index, ingredient["food"], ingredient["unit"], ingredient["quantity"])
        for index, ingredient in enumerate(
            ingredient
            for ingredient in TACO_INGREDIENTS
            if ingredient["food"] and ingredient["unit"]
        )
    ],
}
SHOPPING_LIST_SUMMARY = {
    key: value for key, value in SHOPPING_LIST.items() if key != "listItems"
}


def mealplan_entry(index, date, entry_type="dinner"):
    return {
        "date": date,
        "entryType": entry_type,
        "title": "",
        "text": "",
        "recipeId": TACO_RECIPE["id"],
        "id": 100 + index,
        "groupId": GROUP_ID,
        "userId": BASE_RECIPE["userId"],
        "householdId": OWN_HOUSEHOLD_ID,
        "recipe": {
            key: deepcopy(value)
            for key, value in TACO_RECIPE.items()
            if key not in ("recipeInstructions", "nutrition", "settings")
        },
    }


MEALPLAN_PAGE = {
    "page": 1,
    "per_page": 50,
    "total": 7,
    "total_pages": 1,
    "items": [mealplan_entry(day, f"2026-12-{7 + day:02d}") for day in range(7)],
    "next": None,
    "previous": None,
}
