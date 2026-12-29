"""Drop-in templates expose TEMPLATE: TemplateDefinition."""
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
import pkgutil


@dataclass(frozen=True)
class TemplateDefinition:
    id: str
    name: str
    render: object
    css_path: Path


def discover():
    result = {}
    for module in pkgutil.iter_modules(__path__):
        definition = getattr(import_module(__name__ + "." + module.name), "TEMPLATE", None)
        if definition is None:
            continue
        if not isinstance(definition, TemplateDefinition) or definition.id in result or not definition.css_path.is_file():
            raise ValueError("Invalid or duplicate template: " + module.name)
        result[definition.id] = definition
    return result
