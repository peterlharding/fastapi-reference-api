"""Checking the values sent for a record: the same for the API's JSON and the website's forms.

Each field's kind gives its Pydantic type, and what is wrong with a value is said in words for the person who typed it.
"""

from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    SecretStr,
    StringConstraints,
    ValidationError,
    create_model,
)
from pydantic import Field as Constraint

from app.records.spec import Field, RecordSpec
from app.services.problems import Invalid

# What Postgres's integer holds.
INT_MIN, INT_MAX = -(2**31), 2**31 - 1


def _refuse_nul(value: str) -> str:
    if "\0" in value:
        raise ValueError("Remove the null character")
    return value


# Postgres cannot store this one character.
no_nul = AfterValidator(_refuse_nul)

# A form sends an empty box as "", which means no value.
_blank_is_none = BeforeValidator(lambda value: None if isinstance(value, str) and not value.strip() else value)


def _value_type(field: Field) -> Any:
    match field.kind:
        case "text" | "area":
            return Annotated[str, StringConstraints(strip_whitespace=True, max_length=field.max), no_nul]
        case "int":
            return Annotated[int, Constraint(ge=INT_MIN if field.minimum is None else field.minimum,
                                             le=INT_MAX if field.maximum is None else field.maximum)]
        case "ref":
            return Annotated[int, Constraint(ge=1, le=INT_MAX)]
        case "money":
            return Annotated[Decimal, Constraint(ge=0, max_digits=10, decimal_places=2)]
        case "date":
            return date
        case "bool":
            return bool
        case "choice":
            return Literal[field.choices]  # ty: ignore[invalid-type-form]
        case _:
            raise TypeError(f"{field.name}: a {field.kind} is not edited")


def body_model(spec: RecordSpec) -> type[BaseModel]:
    """The body that adds or replaces a record: every editable field, where one left out has no value."""
    fields: dict[str, Any] = {}
    for field in spec.editable:
        kind = _value_type(field)
        if field.kind == "bool":
            fields[field.name] = (kind, bool(field.initial()))
        elif field.required:
            fields[field.name] = (Annotated[kind, _blank_is_none], ...)  # ty: ignore[invalid-type-form]
        else:
            fields[field.name] = (Annotated[kind | None, _blank_is_none], None)  # ty: ignore[invalid-type-form]
    if spec.password:
        fields["password"] = (Annotated[SecretStr | None, _blank_is_none], None)
    return create_model(f"{spec.noun.capitalize()}In", __config__=ConfigDict(extra="forbid"), **fields)


def message(error: Any) -> str:
    """A Pydantic error in words for the person who typed the value."""
    if error["type"] == "extra_forbidden":
        return "There is no such field"
    if error["type"] == "missing" or error.get("input") is None:
        return "A value is needed"
    context = error.get("ctx", {})
    match error["type"]:
        case "string_too_short":
            return "A value is needed"
        case "string_too_long":
            return f"Use at most {context['max_length']} characters"
        case "int_parsing" | "int_type" | "int_from_float" | "int_parsing_size":
            return "Enter a whole number"
        case "greater_than_equal":
            return f"Must be at least {context['ge']}"
        case "less_than_equal":
            return f"Must be at most {context['le']}"
        case "decimal_max_digits" | "decimal_whole_digits":
            return "That is too large"
        case kind if kind.startswith("decimal") or kind == "finite_number":
            return "Enter an amount, such as 12.50"
        case kind if kind.startswith("date"):
            return "Enter a date, as YYYY-MM-DD"
        case "literal_error":
            return f"Choose one of {context['expected'].replace("'", '').replace(' or ', ', ')}"
        case "value_error":
            return str(context["error"])
        case _:
            return error["msg"]


def checked(model: type[BaseModel], data: dict[str, Any]) -> dict[str, Any]:
    """The values in their own types, from a form's text."""
    try:
        return dict(model.model_validate(data))
    except ValidationError as error:
        raise Invalid({str(e["loc"][0]): message(e) for e in error.errors()}) from error
