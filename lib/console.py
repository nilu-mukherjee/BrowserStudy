"""Progress output and log files.

Console prints each progress line (in colour where it helps) and copies it to a log file, so a
run can be checked afterwards without scrolling back through the terminal.
EventLog keeps a timed record of events, one JSON object per line. Day 5 uses it to time every
tool call.
"""
from __future__ import annotations

import datetime
import json
import os
import sys
import time


class Console:
    """Prints progress lines and keeps a plain-text copy in a log file.

    Args:
        log_file: File that gets a copy of every line, or None to print only.
        start_empty: True to empty the log file first, False to add to what is there.
        add_time: True to start each line in the log file with the time (HH:MM:SS).
        timing_marks_variable: Name of an environment variable. When that variable holds a
            file path, each line is also written there with the exact time. The video edits
            used these marks to find where each step starts. Leave it None otherwise.
    """

    CYAN = "\033[96m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    RESET = "\033[0m"

    def __init__(self, log_file: str | None = None, start_empty: bool = False,
                 add_time: bool = False, timing_marks_variable: str | None = None):
        self.log_file = log_file
        self.add_time = add_time
        self.timing_marks_variable = timing_marks_variable
        if log_file:
            os.makedirs(os.path.dirname(log_file), exist_ok=True)
            if start_empty:
                open(log_file, "w", encoding="utf-8").close()

    @staticmethod
    def allow_any_characters() -> None:
        """Let the Windows terminal print any character.

        Page snapshots contain curly quotes and text in many languages, which the default
        Windows console encoding cannot show.
        """
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    def say(self, message: str, colour: str = "") -> None:
        """Print one progress line and copy it to the log file (always without colour).

        Args:
            message: The text to show. It may span several lines.
            colour: Console.CYAN, GREEN or YELLOW, or "" for the normal colour.
        """
        print(f"{colour}{message}{self.RESET}" if colour else message, flush=True)
        if self.log_file:
            time_prefix = f"{datetime.datetime.now():%H:%M:%S}  " if self.add_time else ""
            with open(self.log_file, "a", encoding="utf-8") as file:
                file.write(time_prefix + message + "\n")
        marks_file = os.environ.get(self.timing_marks_variable) if self.timing_marks_variable else None
        if marks_file:
            with open(marks_file, "a", encoding="utf-8") as file:
                file.write(f"{time.time()}\t{message.strip()}\n")


class EventLog:
    """Adds timed events to a JSON-lines file.

    Every event gets a "t" field: the seconds since this log was created. That makes it easy
    to see afterwards how long each step of a run took.

    Args:
        file_path: The .jsonl file to add events to. Its folder must already exist.
    """

    def __init__(self, file_path: str):
        self.file_path = file_path
        self.started_at = time.time()

    def add(self, **details) -> None:
        """Add one event, for example add(kind="code", tool="browser_snapshot", seconds=0.4)."""
        details["t"] = round(time.time() - self.started_at, 2)
        with open(self.file_path, "a", encoding="utf-8") as file:
            file.write(json.dumps(details, ensure_ascii=False) + "\n")
