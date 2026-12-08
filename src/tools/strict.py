"""Reject tool arguments a tool does not declare.

FastMCP validates arguments with a pydantic model that ignores unknown keys,
so a misspelled option (``summary`` instead of ``concise``) is silently
dropped and the call runs with defaults. Every registered tool's argument
model is replaced by a subclass that names the unknown keys and lists the
valid ones instead.
"""

from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import ConfigDict, model_validator


def _strict_model(name: str, base: type) -> type:
    # Aliases are what clients send, so they are the valid names.
    valid = [field.alias or key for key, field in base.model_fields.items()]

    @model_validator(mode="before")
    @classmethod
    def reject_unknown(cls, data: Any) -> Any:
        if isinstance(data, dict):
            unknown = sorted(str(key) for key in data if key not in valid)
            if unknown:
                # ToolError is not a ValueError, so pydantic does not wrap it
                # and the message reaches the caller without the input echoed.
                raise ToolError(
                    f"Unknown argument{'s' if len(unknown) > 1 else ''} for "
                    f"{name}: {', '.join(unknown)}. Valid parameters: "
                    f"{', '.join(valid) if valid else 'none'}"
                )
        return data

    return type(
        base.__name__,
        (base,),
        {
            "__module__": base.__module__,
            "__strict_arguments__": True,
            "model_config": ConfigDict(arbitrary_types_allowed=True, extra="forbid"),
            "reject_unknown": reject_unknown,
        },
    )


def forbid_unknown_arguments(mcp: FastMCP) -> None:
    """Make every tool registered so far reject undeclared arguments.

    Idempotent, so it can run again after tools are registered later.
    """
    for tool in mcp._tool_manager.list_tools():
        metadata = tool.fn_metadata
        if getattr(metadata.arg_model, "__strict_arguments__", False):
            continue
        metadata.arg_model = _strict_model(tool.name, metadata.arg_model)
        tool.parameters = {**tool.parameters, "additionalProperties": False}
