"""Start any day of the Playwright Workspaces browser automation study.

Usage (from the project folder):
    uv run main.py day2-check                  Day 2: headless check on two public pages
    uv run main.py day2-agent                  Day 2: the agent picks its own steps
    uv run main.py day3                        Day 3: Key Vault sign-in and change tracking
    uv run main.py day4                        Day 4: long signed-in run with a report
    uv run main.py day5 --mode bot             Day 5: bot-detection page
    uv run main.py day5 --mode repeat          Day 5: three timed signed-in runs
    uv run main.py day5 --mode repeat-serial   Day 5: the same, one tool call per model turn
    uv run main.py day5 --mode mfa --live      Day 5: hand-off to you in Live View

Options:
    --live                   Pin Live View on the right of the screen (day4 and day5).
    --no-screen-recording    Skip the ffmpeg screen recording (day2-check).

Every browser session is recorded (a Playwright trace you can replay in the portal under
Browser sessions > Browser activity log), and its ID is added to out\\sessions.log.
Each day's code lives in lib\\days\\. Settings come from the .env file (see README.md).
"""
from __future__ import annotations

import argparse

from lib.console import Console
from lib.recording import SessionRecorder

DAYS = ["day2-check", "day2-agent", "day3", "day4", "day5"]


def read_command_line() -> argparse.Namespace:
    """Read which day to run and its options."""
    parser = argparse.ArgumentParser(description="Run one day of the browser automation study.")
    parser.add_argument("day", choices=DAYS, help="which day to run")
    parser.add_argument("--mode", default="repeat", choices=["mfa", "bot", "repeat", "repeat-serial"],
                        help="Day 5 only: which experiment to run (default: repeat)")
    parser.add_argument("--live", action="store_true",
                        help="Day 4 and Day 5: pin Live View on the right of the screen")
    parser.add_argument("--no-screen-recording", action="store_true",
                        help="Day 2 check: don't record the screen with ffmpeg")
    return parser.parse_args()


def main() -> None:
    """Set up the console and session recording, then start the chosen day."""
    options = read_command_line()
    Console.allow_any_characters()
    # Must happen before any connection is opened, so every session is recorded.
    SessionRecorder.turn_on()

    # Each day is imported only when chosen, so a problem in one day can't stop the others.
    if options.day == "day2-check":
        from lib.days import day2_check
        day2_check.run(record_screen=not options.no_screen_recording)
    elif options.day == "day2-agent":
        from lib.days import day2_agent
        day2_agent.run()
    elif options.day == "day3":
        from lib.days import day3
        day3.run()
    elif options.day == "day4":
        from lib.days import day4
        day4.run(show_live_view=options.live)
    elif options.day == "day5":
        from lib.days import day5
        day5.run(mode=options.mode, show_live_view=options.live)


if __name__ == "__main__":
    main()
