# Changelog

All notable changes to this project are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## Unreleased

### Changed

- **Breaking:** Shopping-list tools return a compact list by default:
  `{id, name, recipes, item_count, items: [{id, display, checked}]}`
  (`get_shopping_lists`: `{id, name, recipes}`), without label settings or
  embedded recipe and item records. Responses that were 75–90 KB now fit in a
  few KB. Pass `verbose=true` for Mealie's full object.
- **Breaking:** Meal plan tools (`get_all_mealplans`, `get_todays_mealplan`,
  `create_mealplan`, `update_mealplan`) return
  `{id, date, entry_type, recipe_id, name, slug}` per entry instead of the
  entry with its whole recipe. Pass `verbose=true` for Mealie's full entry.
- **Breaking:** `get_recipe(concise=true)` flattens ingredient lines to
  `{qty, unit, food, food_id, note}` (sub-recipes as
  `referenced_recipe: {name, slug}`), lists tags and tools by name, and adds the
  recipe `id`. A typical recipe drops from about 15 KB to under 2 KB.
- **Breaking:** Every tool rejects undeclared arguments with an error that lists
  the valid parameters. Previously, a misspelled option such as `summary`
  instead of `concise` was silently ignored.
- Responses leave out Mealie bookkeeping fields (`createdAt`, `updatedAt`,
  `groupId`, label colours, `householdsWithIngredientFood`, empty `extras`,
  `description`, and `aliases`) and reduce nested labels to their name. Write
  tools still send Mealie's full objects.

- Streamable HTTP is stateless. Calls no longer depend on an in-memory MCP
  session, so clients such as claude.ai keep working after the server restarts
  or is redeployed, instead of failing with "No valid session ID provided".
  Upgraded the MCP SDK to 1.30.
- **Breaking:** Per-user Mealie credentials replace the shared API key. Each tool
  call reads the gateway-verified username from `X-User` (`MCP_USER_HEADER`).
  It then looks up that user's Mealie token in the Authentik user attribute
  `mealie_token` and calls Mealie with it. Tokens are cached for
  `MEALIE_TOKEN_CACHE_TTL` seconds (default 120). New required settings are
  `AUTHENTIK_URL` and `AUTHENTIK_TOKEN`. Startup now fails if `MEALIE_API_KEY` is
  set. The stdio transport is removed, and the default transport is
  `streamable-http`. Missing or rejected tokens return clear tool errors instead
  of a bare HTTP 401.
- **Breaking:** `create_recipe` requires `instructions`. Pass `[]` for a recipe
  that intentionally has no steps. Mealie's placeholder step is always replaced,
  and a call with neither ingredients nor instructions is rejected.
- `create_recipe` and `update_recipe` parse plain ingredient strings with
  Mealie's ingredient parser and link them to existing units and foods.
  Previously, Mealie stored them as bare notes. Decimal commas (`0,25`) are
  normalized first. Lines without a matching food keep their quantity and unit,
  carry the unmatched text in the note, and are returned in
  `unmatched_ingredients`.
- **Breaking:** Consolidated `create_recipe_full` into `create_recipe` and removed
  the old tool name. Switch callers of `create_recipe_full` to `create_recipe`
  without changing their arguments. `name` and `instructions` are required;
  ingredients, metadata, nutrition, and display settings are optional.
- **Breaking:** Consolidated detailed/concise recipe reads into `get_recipe`
  (`concise=True` for a summary), and `patch_recipe` into `update_recipe`.
  Recipe updates accept optional ingredients, instructions, and metadata in one
  call while preserving omitted fields.
- **Breaking:** Removed `set_recipe_categories` and `set_recipe_tags`; use
  `update_recipe_categories_and_tags` with either or both ID lists.
- **Breaking:** Removed `get_category_by_slug`, `get_tag_by_slug`, and
  `get_tool_by_slug`. Their corresponding `get_*` tools accept exactly one ID
  or slug argument.
- **Breaking:** Removed `parse_ingredient`; use `parse_ingredients` with a
  one-element list and read its first result. All lines are validated before
  sending the request. The MCP inventory is reduced from 70 to 61 tools.

### Added

- `get_recipes(include_foods=true)` adds each recipe's food names (and
  sub-recipe slugs) so one call is enough to plan meals around ingredients.
- Sub-recipes: a structured ingredient in `create_recipe` and `update_recipe`
  can set `referenced_recipe` to the slug or id of an existing recipe instead of
  `food`. The server looks the recipe up and sends Mealie its
  `referencedRecipe` link. Unknown recipes and self-references are rejected
  before anything is written, and Mealie's own message is returned when it
  rejects a circular link. `get_recipe`, including `concise=True`, shows each
  linked sub-recipe as `referencedRecipe` with its id, name and slug.

- `get_cookbooks` lists the caller's household cookbooks ordered by position,
  concise by default. `get_cookbook_recipes` lists a cookbook's recipes by slug
  or id in the same shape as `get_recipes`, with search and pagination. Unknown
  cookbooks return an error that names the available cookbooks.

- `get_favorite_recipes` lists the current user's favorite recipes, sorted by
  name, with the same `concise`, `households`, and pagination envelope as
  `get_recipes`. Favorites of deleted recipes are left out.
- `get_recipes` accepts `households` (ids, slugs, or `"self"` for the caller's
  own household). Unknown households return an error instead of an unfiltered
  list. Concise results include each recipe's `household` slug.
- `whoami` returns the current user's username, household, and group.
- `resolve_ingredients` resolves food text the parser could not match. Its
  read-only `suggest` pass ranks existing foods (exact, contained word, or
  similar name) and suggests `use`, `use_with_note`, `alias`, or `create`. The
  `alias` and `create` actions apply that choice. They return `exists` or
  `conflict` instead of creating duplicate foods or ambiguous aliases. HTTP 403
  is reported as a missing "can organize group data" permission, and the
  remaining writes are skipped.
- `parse_ingredients` normalizes decimal commas (`0,25 tl`) before parsing.
- `create_recipe` and `update_recipe` accept a `nutrition` argument covering
  Mealie's full key set (calories, macros, cholesterol, sodium, sugars, and the
  fat breakdown). Numbers are converted to the strings Mealie stores. Mealie
  replaces the whole nutrition object on write, so when `nutrition` is supplied,
  `update_recipe` clears nutrition keys not included in that object.
- `parse_ingredients` wraps Mealie's server-side ingredient parser, resolving
  free text such as `"1/4 cup chopped onion"`
  against the instance's food and unit vocabulary in one request instead of
  searching `get_foods` and `get_units` per ingredient. Results are flattened to
  `{input, confidence, quantity, unit, food, note}` and can be passed straight
  to `create_recipe`; `verbose=True` returns Mealie's untouched response.
  It accepts Mealie's `nlp`, `brute`, and `openai` parser backends.
- `create_recipe` and `update_recipe` accept a `settings` argument for
  Mealie's per-recipe display toggles (`public`, `showNutrition`, `showAssets`,
  `landscapeView`, `disableComments`, `disableAmount`, `locked`). Any subset may
  be passed; the tools read the recipe's current settings and send the merged
  object, so toggles left out keep their value.

### Fixed

- List filters on `get_recipes` (`tags`, `categories`) are sent as repeated
  query keys. They were comma-joined before, so Mealie read several values as
  one unknown slug and silently dropped the filter.
- Recipes now expose `showAssets` and `showNutrition` through their settings.
  Previously, uploaded assets and nutrition could be stored but hidden in the
  Mealie UI when household defaults disabled those cards.
