# SPDX-License-Identifier: MIT
"""Public transport journeys for the `train_times` tool, from Transitous.

    journeys("Freiburg Hauptbahnhof", "Colmar gare", "2026-12-19", "08:00")
    journeys("Basel SBB", "Strasbourg gare", arrive_by=True, time="17:00")

Transitous (https://transitous.org) is a community-run, provider-neutral
routing service built on open timetable data. It covers trains, trams, buses
and ferries across borders. Its usage policy asks for open-source,
non-commercial, light use and a User-Agent with a contact, which is why this
file is published at the address in CONTACT. Data sources and their licences:
https://transitous.org/sources/

What it gives: scheduled journeys with changes. What it does not give: fares,
tickets or seat availability. Standard library only.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

VERSION = "1.0"
CONTACT = "https://github.com/trustybuddy/train-times"
USER_AGENT = f"train-times/{VERSION} (+{CONTACT})"

BASE = "https://api.transitous.org/api/"
TZ_LOOKUP = "https://api.open-meteo.com/v1/forecast"   # fallback only
TIMEOUT = 30          # seconds per request
MIN_INTERVAL = 1.0    # pause between requests
MAX_RESULTS = 8
TIGHT_MINUTES = 6     # a change shorter than this is flagged
SHORT_WALK = 5        # walks at the very start or end shorter than this are hidden

MODES = {
    "HIGHSPEED_RAIL": "High-speed train", "LONG_DISTANCE": "Long-distance train",
    "NIGHT_RAIL": "Night train", "REGIONAL_FAST_RAIL": "Regional train",
    "REGIONAL_RAIL": "Regional train", "SUBURBAN": "S-Bahn", "METRO": "Metro",
    "SUBWAY": "Metro", "TRAM": "Tram", "BUS": "Bus", "COACH": "Coach",
    "FERRY": "Ferry", "FUNICULAR": "Funicular", "AERIAL_LIFT": "Cable car",
    "RAIL": "Train", "AIRPLANE": "Flight", "WALK": "Walk",
}

_lock = threading.Lock()
_last = 0.0
_places: dict[str, dict] = {}


class TransitError(Exception):
    """A problem worth telling the model about in one plain sentence."""


# ------------------------------------------------------------------ fetching

def _get(url: str, params: dict):
    global _last
    with _lock:
        wait = _last + MIN_INTERVAL - time.monotonic()
        _last = time.monotonic() + max(wait, 0)
    if wait > 0:
        time.sleep(wait)
    full = url + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(full, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return json.load(response)
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise TransitError("the journey service says too many requests; try again in a minute.")
        raise TransitError(f"the journey service answered with an error (HTTP {e.code}).")
    except (urllib.error.URLError, TimeoutError, OSError):
        raise TransitError("the journey service could not be reached.")
    except ValueError:
        raise TransitError("the journey service sent an answer that could not be read.")


# -------------------------------------------------------------------- places

def _find(text: str) -> dict:
    """A station or place by name, or 'latitude,longitude'."""
    text = " ".join(str(text).split())
    if not text:
        raise TransitError("a place name is missing.")
    match = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)", text)
    if match:
        return {"name": text, "lat": float(match[1]), "lon": float(match[2]), "tz": None}
    key = text.lower()
    if key in _places:
        return _places[key]
    found = _get(BASE + "v1/geocode", {"text": text})
    if not isinstance(found, list) or not found:
        raise TransitError(f"no station or place called '{text}' was found. "
                           "Try the full station name, or add the town or country.")
    stops = [p for p in found[:5] if p.get("type") == "STOP"]
    best = (stops or found)[0]
    if best.get("lat") is None or best.get("lon") is None:
        raise TransitError(f"'{text}' was found but has no location.")
    country = ""
    for area in best.get("areas") or []:
        if area.get("country") or area.get("adminLevel") == 2:
            country = area.get("name") or ""
    place = {"name": best.get("name") or text, "lat": best["lat"], "lon": best["lon"],
             "tz": best.get("tz"), "country": country or best.get("country") or ""}
    _places[key] = place
    return place


def _zone(place: dict) -> ZoneInfo:
    """The place's time zone: from the journey service, else looked up."""
    name = place.get("tz")
    if not name:
        try:
            answer = _get(TZ_LOOKUP, {"latitude": place["lat"], "longitude": place["lon"],
                                      "current": "temperature_2m", "timezone": "auto"})
            name = answer.get("timezone")
        except TransitError:
            name = None
        place["tz"] = name
    try:
        return ZoneInfo(name) if name else ZoneInfo("UTC")
    except Exception:
        return ZoneInfo("UTC")


# --------------------------------------------------------------------- times

def _when(date: str | None, clock: str | None, zone: ZoneInfo) -> dt.datetime:
    now = dt.datetime.now(zone)
    day = now.date()
    if date:
        try:
            day = dt.date.fromisoformat(date.strip())
        except ValueError:
            raise TransitError("the date must look like 2026-12-19.")
    if clock:
        match = re.fullmatch(r"(\d{1,2})[:.h](\d{2})", clock.strip())
        if not match or int(match[1]) > 23 or int(match[2]) > 59:
            raise TransitError("the time must be 24-hour, like 08:00 or 17:30.")
        return dt.datetime(day.year, day.month, day.day, int(match[1]), int(match[2]), tzinfo=zone)
    if date and day != now.date():
        return dt.datetime(day.year, day.month, day.day, 6, 0, tzinfo=zone)
    return now


def _parse(stamp) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return None


def _span(minutes: int) -> str:
    hours, rest = divmod(max(minutes, 0), 60)
    return f"{hours}h{rest:02d}" if hours else f"{rest} min"


# ---------------------------------------------------------------- formatting

def _leg_line(leg: dict, zone: ZoneInfo) -> str:
    start, end = _parse(leg.get("startTime")), _parse(leg.get("endTime"))
    mode = leg.get("mode") or ""
    label = MODES.get(mode, mode.replace("_", " ").title() or "Ride")
    line = leg.get("routeShortName") or leg.get("displayName") or ""
    if line and line.lower() not in label.lower():
        label = f"{label} {line}"
    headsign = leg.get("headsign")
    if headsign:
        label += f" (towards {headsign})"
    a, b = leg.get("from") or {}, leg.get("to") or {}
    track_a = a.get("track") or a.get("scheduledTrack")
    track_b = b.get("track") or b.get("scheduledTrack")
    from_name = (a.get("name") or "?") + (f" [platform {track_a}]" if track_a else "")
    to_name = (b.get("name") or "?") + (f" [platform {track_b}]" if track_b else "")
    t0 = start.astimezone(zone).strftime("%H:%M") if start else "??:??"
    t1 = end.astimezone(zone).strftime("%H:%M") if end else "??:??"
    note = "  CANCELLED" if leg.get("cancelled") else ""
    return f"   {t0}  {label}: {from_name} -> {to_name}, arrives {t1}{note}"


def _journey_lines(number: int, trip: dict, zone: ZoneInfo) -> list[str]:
    legs = trip.get("legs") or []
    rides = [leg for leg in legs if leg.get("mode") != "WALK"]
    if not rides:
        start, end = _parse(trip.get("startTime")), _parse(trip.get("endTime"))
        minutes = int((end - start).total_seconds() // 60) if start and end else 0
        return [f"{number}. On foot only, about {_span(minutes)}."]
    first, last = _parse(rides[0].get("startTime")), _parse(rides[-1].get("endTime"))
    total = int((last - first).total_seconds() // 60) if first and last else 0
    changes = len(rides) - 1
    head = (f"{number}. Leave {first.astimezone(zone):%H:%M}, arrive "
            f"{last.astimezone(zone):%H:%M}  ({_span(total)}, "
            f"{'direct' if changes == 0 else f'{changes} change' + ('s' if changes > 1 else '')})")
    lines = [head]
    previous_end = None
    for index, leg in enumerate(legs):
        start, end = _parse(leg.get("startTime")), _parse(leg.get("endTime"))
        if leg.get("mode") == "WALK":
            minutes = int((end - start).total_seconds() // 60) if start and end else 0
            edge = index == 0 or index == len(legs) - 1
            if edge and minutes >= SHORT_WALK:
                a, b = leg.get("from") or {}, leg.get("to") or {}
                where = b.get("name") if index == 0 else a.get("name")
                lines.append(f"   Walk about {minutes} min "
                             f"{'to' if index == 0 else 'from'} {where or 'the stop'}")
            continue
        if previous_end and start:
            gap = int((start - previous_end).total_seconds() // 60)
            warn = "  <- tight" if gap < TIGHT_MINUTES else ""
            lines.append(f"   ...{gap} min to change{warn}")
        lines.append(_leg_line(leg, zone))
        previous_end = end
    return lines


# ---------------------------------------------------------------- public API

def journeys(origin: str, destination: str, date: str | None = None,
             time: str | None = None, arrive_by: bool = False, results: int = 5) -> str:
    """Scheduled public transport journeys between two places, as plain text."""
    try:
        start, end = _find(origin), _find(destination)
        zone = _zone(start)
        when = _when(date, time, zone)
        params = {
            "fromPlace": f"{start['lat']},{start['lon']}",
            "toPlace": f"{end['lat']},{end['lon']}",
            "time": when.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        if arrive_by:
            params["arriveBy"] = "true"
        answer = _get(BASE + "v5/plan", params)
    except TransitError as e:
        return f"train_times could not answer: {e}"

    trips = (answer or {}).get("itineraries") or []
    results = max(1, min(int(results or 5), MAX_RESULTS))

    def name(place):
        return place["name"] + (f" ({place['country']})" if place.get("country") else "")

    out = [
        f"Journeys from {name(start)} to {name(end)}",
        f"{'Arriving by' if arrive_by else 'Leaving from'} {when:%a %d %b %Y, %H:%M}. "
        f"All times are local ({zone.key}).",
    ]
    if not trips:
        out.append("No journeys were found for that time. Try another time of day, "
                   "or check the place names above are the ones meant.")
        return "\n".join(out)
    for number, trip in enumerate(trips[:results], 1):
        out.append("")
        out.extend(_journey_lines(number, trip, zone))
    out += [
        "",
        "These are published timetables, not live running, and include no fares "
        "or tickets. Confirm the chosen journey with the operator before travel.",
        "Data: Transitous, https://transitous.org/sources/",
    ]
    return "\n".join(out)
