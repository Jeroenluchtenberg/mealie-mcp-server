from .ai_import_tools import register_ai_import_tools
from .categories_tools import register_categories_tools
from .cookbook_tools import register_cookbook_tools
from .foods_tools import register_foods_tools
from .mealplan_tools import register_mealplan_tools
from .parser_tools import register_parser_tools
from .recipe_tools import register_recipe_tools
from .resolve_tools import register_resolve_tools
from .shopping_list_tools import register_shopping_list_tools
from .strict import forbid_unknown_arguments
from .tags_tools import register_tags_tools
from .tools_tools import register_tools_tools
from .units_tools import register_units_tools
from .user_tools import register_user_tools


def register_all_tools(mcp, mealie, *, enable_ai_import: bool = False):
    """Register all tools with the MCP server."""
    register_recipe_tools(mcp, mealie)
    register_cookbook_tools(mcp, mealie)
    register_categories_tools(mcp, mealie)
    register_tags_tools(mcp, mealie)
    register_foods_tools(mcp, mealie)
    register_units_tools(mcp, mealie)
    register_tools_tools(mcp, mealie)
    register_shopping_list_tools(mcp, mealie)
    register_mealplan_tools(mcp, mealie)
    register_parser_tools(mcp, mealie)
    register_resolve_tools(mcp, mealie)
    register_user_tools(mcp, mealie)
    if enable_ai_import:
        register_ai_import_tools(mcp, mealie)
    forbid_unknown_arguments(mcp)


__all__ = [
    "register_ai_import_tools",
    "register_all_tools",
    "forbid_unknown_arguments",
    "register_recipe_tools",
    "register_cookbook_tools",
    "register_categories_tools",
    "register_tags_tools",
    "register_foods_tools",
    "register_units_tools",
    "register_tools_tools",
    "register_shopping_list_tools",
    "register_mealplan_tools",
    "register_parser_tools",
    "register_resolve_tools",
    "register_user_tools",
]
