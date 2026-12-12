#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Try the train_times tool from the terminal, without the server or the model.

    uv run test_trains.py "Freiburg Hauptbahnhof" "Colmar gare" --date 2026-12-19 --time 08:00
    uv run test_trains.py "Basel SBB" "Strasbourg gare" --time 17:00 --arrive-by
    uv run test_trains.py --check       one small search, pass/fail
"""
from __future__ import annotations

import argparse

import trains


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("origin", nargs="?")
    parser.add_argument("destination", nargs="?")
    parser.add_argument("--date", help="YYYY-MM-DD (default today)")
    parser.add_argument("--time", help="24-hour local time, e.g. 08:00")
    parser.add_argument("--arrive-by", action="store_true")
    parser.add_argument("--results", type=int, default=5)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    if args.check:
        answer = trains.journeys("Freiburg Hauptbahnhof", "Basel SBB", results=2)
        good = answer.startswith("Journeys from Freiburg") and "1. Leave" in answer
        print("ok    train_times" if good else f"FAIL  train_times: {answer}")
    elif args.origin and args.destination:
        print(trains.journeys(args.origin, args.destination, args.date, args.time,
                              args.arrive_by, args.results))
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
