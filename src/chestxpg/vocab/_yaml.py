"""YAML loading that rejects duplicate mapping keys (plain `safe_load` keeps the last one)."""

from collections.abc import Hashable
from typing import Any

import yaml


class DuplicateKeyError(Exception):
    def __init__(self, key: object, line: int) -> None:
        self.key = key
        self.line = line
        super().__init__(f"duplicate key {key!r} at line {line}")


class _UniqueKeyLoader(yaml.SafeLoader):
    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Hashable, Any]:
        seen: set[Hashable] = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            if isinstance(key, Hashable):
                if key in seen:
                    raise DuplicateKeyError(key, key_node.start_mark.line + 1)
                seen.add(key)
        return super().construct_mapping(node, deep=deep)


def load_unique(source: bytes) -> Any:
    """Parse YAML bytes; raise `DuplicateKeyError` or `yaml.YAMLError`."""
    return yaml.load(source, Loader=_UniqueKeyLoader)  # a SafeLoader subclass
