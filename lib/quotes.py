"""Reading quotes from the practice site and remembering which ones were already reported.

This is the change tracking behind the Policy Watcher idea: read the listing, compare it with
what was seen last time, report only what is new. The quotes are read by code from the page
snapshot, not by the model, because Azure OpenAI's content filter refused to let the model
copy the quotes out (a Day 3 finding).
"""
from __future__ import annotations

import json
import os
import re


class QuoteParser:
    """Finds quotes in a browser_snapshot of a quotes.toscrape.com listing page.

    In the snapshot each quote appears as a text line, then a "by <author>" line, then an
    "(about)" link to the author's page. The patterns below match that layout.
    """

    QUOTE_AND_AUTHOR = re.compile(
        r'- generic \[ref=[^\]]+\]: "?“(.+?)”"?[ \t]*\n\s*- generic \[ref=[^\]]+\]:\s*\n'
        r'\s*- text: "?by (.+?)"?[ \t]*$', re.M)

    QUOTE_AUTHOR_AND_LINK = re.compile(
        r'- generic \[ref=[^\]]+\]: "?“(.+?)”"?[ \t]*\n\s*- generic \[ref=[^\]]+\]:\s*\n'
        r'\s*- text: "?by (.+?)"?[ \t]*\n\s*- link "\(about\)"[^\n]*\n'
        r'(?:\s*- /url: )(\S+)', re.M)

    def quotes_on_page(self, page_text: str) -> list[dict]:
        """Return [{"text", "author"}, ...] for every quote in the snapshot (Day 3)."""
        return [{"text": text.strip(), "author": author.strip()}
                for text, author in self.QUOTE_AND_AUTHOR.findall(page_text)]

    def quotes_with_author_links(self, page_text: str) -> list[dict]:
        """Return [{"text", "author", "url"}, ...]; url is the author page path (Day 4)."""
        return [{"text": text.strip(), "author": author.strip(), "url": link.strip('"')}
                for text, author, link in self.QUOTE_AUTHOR_AND_LINK.findall(page_text)]

    @staticmethod
    def count_author_links(page_text: str) -> int:
        """Count the "(about)" links, which is how many quotes the page really shows.

        Comparing this with what the patterns found shows if any quote was missed.
        """
        return page_text.count('link "(about)"')


class SeenQuotes:
    """The list of quotes already reported, saved as JSON between runs.

    Args:
        file_path: Where the list is saved, for example out\\day3-state.json.
    """

    def __init__(self, file_path: str):
        self.file_path = file_path

    @staticmethod
    def quote_key(quote: dict) -> str:
        """The same quote by the same author counts as one quote."""
        return quote["author"] + "|" + quote["text"]

    def exists(self) -> bool:
        """True if a saved list is there."""
        return os.path.exists(self.file_path)

    def load(self) -> list[dict]:
        """Return the saved quotes, or an empty list if nothing was saved yet."""
        if not self.exists():
            return []
        with open(self.file_path, encoding="utf-8") as file:
            return json.load(file)

    def save(self, quotes: list[dict]) -> None:
        """Replace the saved list with these quotes."""
        os.makedirs(os.path.dirname(self.file_path), exist_ok=True)
        with open(self.file_path, "w", encoding="utf-8") as file:
            json.dump(quotes, file, ensure_ascii=False, indent=1)

    def forget_all(self) -> None:
        """Delete the saved list, so the next run treats every quote as new."""
        if self.exists():
            os.remove(self.file_path)

    @classmethod
    def only_new(cls, quotes_read: list[dict], quotes_seen_before: list[dict],
                 drop_repeats_within_run: bool = False) -> list[dict]:
        """Return the quotes that were not seen before, in the order they were read.

        Args:
            quotes_read: Everything read in this run.
            quotes_seen_before: The saved list from earlier runs.
            drop_repeats_within_run: True to also keep only the first copy of a quote that
                appears twice in this run (Day 4 reads every page, so this can happen).
        """
        keys_seen = {cls.quote_key(quote) for quote in quotes_seen_before}
        new_quotes = []
        for quote in quotes_read:
            key = cls.quote_key(quote)
            if key in keys_seen:
                continue
            if drop_repeats_within_run:
                keys_seen.add(key)
            new_quotes.append(quote)
        return new_quotes
