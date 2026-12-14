import re
from pathlib import Path

import yaml


def _keywords(terms: list[str]) -> re.Pattern[str]:
    # Allow common inflections without matching e.g. "metadata engineer".
    words = [r"[\s,/:()|–—-]+".join(map(re.escape, term.split())) for term in terms]
    return re.compile(r"\b(?:" + "|".join(words) + r")(?:s|ing)?\b" if terms else r"(?!)", re.I)


class Titles:
    def __init__(self, path: Path = Path("titles.yaml")) -> None:
        config = yaml.safe_load(path.read_text(encoding="utf-8"))
        groups = config["include"]
        if isinstance(groups, list):
            groups = {"other": groups}
        self.groups = {name: _keywords(terms) for name, terms in groups.items()}
        self.exclude = _keywords(config["exclude"])
        self.ambiguous = _keywords(config.get("require_description", []))
        self.confirm = {k: _keywords(v) for k, v in config.get("description_roles", {}).items()}
        self.contextual = [
            (
                rule.get("role", name),
                _keywords(rule["titles"]),
                [_keywords(group) for group in rule["requires"]],
            )
            for name, rule in config.get("contextual", {}).items()
        ]

    def candidate(self, title: str) -> bool:
        """Include ambiguous titles before a posting's full text is available."""
        return not self.exclude.search(title) and (
            bool(self.ambiguous.search(title))
            or any(p.search(title) for p in self.groups.values())
            or any(p.search(title) for _, p, _ in self.contextual)
        )

    def roles(self, title: str, description: str = "") -> list[str]:
        if self.exclude.search(title):
            return []
        if self.ambiguous.search(title):
            return [name for name, pattern in self.confirm.items() if pattern.search(description)]
        matches = [name for name, pattern in self.groups.items() if pattern.search(title)]
        for name, titles, requirements in self.contextual:
            if (
                name not in matches
                and titles.search(title)
                and all(pattern.search(description) for pattern in requirements)
            ):
                matches.append(name)
        return matches

    def matches(self, title: str, description: str = "") -> bool:
        return bool(self.roles(title, description))
