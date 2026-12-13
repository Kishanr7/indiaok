import re
from pathlib import Path

import yaml


def _keywords(terms: list[str]) -> re.Pattern[str]:
    # Allow common inflections without matching e.g. "metadata engineer".
    words = [r"[\s/-]+".join(map(re.escape, term.split())) for term in terms]
    return re.compile(r"\b(?:" + "|".join(words) + r")(?:s|ing)?\b" if terms else r"(?!)", re.I)


class Titles:
    def __init__(self, path: Path = Path("titles.yaml")) -> None:
        config = yaml.safe_load(path.read_text(encoding="utf-8"))
        self.include = _keywords(config["include"])
        self.exclude = _keywords(config["exclude"])

    def matches(self, title: str) -> bool:
        return bool(self.include.search(title) and not self.exclude.search(title))
