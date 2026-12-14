import re
from html.parser import HTMLParser


def salary(
    low: float | str | None, high: float | str | None, currency: str = "", period: str = ""
) -> str:
    if not (low or high):
        return ""
    amounts = f"{low}–{high}" if low and high else (f"from {low}" if low else f"up to {high}")
    return " ".join(filter(None, (currency, amounts, period)))


class PlainText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"br", "li", "p", "div", "h1", "h2", "h3", "h4", "tr"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"li", "p", "div", "h1", "h2", "h3", "h4", "tr"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def plain(html: str) -> str:
    parser = PlainText()
    parser.feed(html)
    parser.close()
    return "\n".join(
        line
        for part in "".join(parser.parts).splitlines()
        if (line := re.sub(r"\s+", " ", part).strip())
    )
