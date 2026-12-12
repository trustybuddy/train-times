# train-times

A small Python module that asks [Transitous](https://transitous.org) for
scheduled public transport journeys between two places and returns them as
plain text. It is written to be called as a tool by a personal, locally run
language model, and also works from the terminal.

    python3 test_trains.py "Freiburg Hauptbahnhof" "Colmar gare" --date 2026-12-19 --time 08:00

- Covers trains, trams, buses and ferries, across borders, wherever Transitous
  has data.
- Gives published timetables with changes and connection times. It does not
  give live running, fares or tickets.
- Standard library only (Python 3.11 or newer). No account or key.

## Use of Transitous

This is a personal, non-commercial, low-volume tool: a handful of journey
searches a day, each sent with a User-Agent that names this repository. It
follows the [Transitous usage policy](https://transitous.org/api/). Timetable
data comes from the sources listed at <https://transitous.org/sources/>, under
their own licences, with map data from OpenStreetMap contributors.

If you find this useful, consider [supporting Transitous](https://transitous.org).

## Licence

MIT. See `LICENSE`.
