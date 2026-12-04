from ticketwatch.diff import diff, estimate_runtime, filter_snapshot, screen_units
from ticketwatch.models import NOT_OPEN, OPEN, Show, Snapshot, Theatre


def show(t, fmt="IMAX 3D", screen="", day="2026-12-17", lang="English", avail="available"):
    return Show(start=f"{day}T{t}", format=fmt, screen=screen, language=lang, availability=avail)


def snap(*theatres, status=OPEN, runtime=150):
    return Snapshot("bms", "20261217", status, list(theatres), runtime=runtime)


PVR = Theatre("PVPZ", "PVR: Palazzo", [show("13:35"), show("17:05"), show("20:30")])
SATH = Theatre("SATH", "Sathyam Cinemas: Royapettah", [show("10:00", "Dolby 2D"), show("13:30", "Dolby 2D")])


def kinds(events):
    return sorted(e["kind"] for e in events)


def test_first_check_is_baseline_only():
    events, state = diff(None, snap(PVR))
    assert kinds(events) == ["baseline"]
    assert state["ever_open"] and "PVPZ" in state["theatres"]


def test_booking_opens_after_not_open():
    _, state = diff(None, snap(status=NOT_OPEN))
    assert not state["ever_open"]
    events, _ = diff(state, snap(status=NOT_OPEN))
    assert events == []
    events, state = diff(state, snap(PVR, SATH))
    assert kinds(events) == ["open"]
    assert {t["theatre"] for t in events[0]["theatres"]} == {"PVR: Palazzo", "Sathyam Cinemas: Royapettah"}


def test_new_theatre():
    _, state = diff(None, snap(PVR))
    events, _ = diff(state, snap(PVR, SATH))
    assert kinds(events) == ["theatre"]
    assert events[0]["theatre"] == "Sathyam Cinemas: Royapettah"
    assert [s["time"] for s in events[0]["shows"]] == ["10:00", "13:30"]


def test_new_showtime_on_existing_screen():
    _, state = diff(None, snap(PVR))
    more = Theatre("PVPZ", "PVR: Palazzo", PVR.shows + [show("23:55")])
    events, _ = diff(state, snap(more))
    assert kinds(events) == ["showtime"]
    assert [s["time"] for s in events[0]["shows"]] == ["23:55"]


def test_new_screen_by_new_format():
    _, state = diff(None, snap(PVR))
    more = Theatre("PVPZ", "PVR: Palazzo", PVR.shows + [show("14:00", "4DX 3D"), show("17:30", "4DX 3D")])
    events, _ = diff(state, snap(more))
    assert kinds(events) == ["screen"]
    assert events[0]["screen"] == "4DX 3D"
    assert len(events[0]["shows"]) == 2


def test_new_screen_by_overlapping_shows():
    # A second IMAX show 30 minutes after the first can't be on the same screen.
    _, state = diff(None, snap(PVR))
    more = Theatre("PVPZ", "PVR: Palazzo", PVR.shows + [show("14:05")])
    events, _ = diff(state, snap(more))
    assert kinds(events) == ["screen"]
    assert events[0]["screen"] == "IMAX 3D (screen 2)"


def test_new_screen_lists_only_new_shows():
    # 16:50 is new; greedy assignment also puts the old 23:45 on screen 2. Only 16:50 is news.
    old = Theatre("INTO", "INOX: Marina", [show("13:30", screen="BIGPIX"), show("16:55", screen="BIGPIX"),
                                          show("20:20", screen="BIGPIX"), show("23:45", screen="BIGPIX")])
    _, state = diff(None, snap(old))
    more = Theatre("INTO", "INOX: Marina", old.shows + [show("16:50", screen="BIGPIX")])
    events, _ = diff(state, snap(more))
    assert kinds(events) == ["screen"]
    assert [s["time"] for s in events[0]["shows"]] == ["16:50"]


def test_new_screen_by_label():
    _, state = diff(None, snap(Theatre("AGSM", "AGS: Maduravoyal", [show("12:10", screen="4K DOLBY 7.1")])))
    more = Theatre("AGSM", "AGS: Maduravoyal", [show("12:10", screen="4K DOLBY 7.1"), show("19:00", screen="ATMOS")])
    events, _ = diff(state, snap(more))
    assert kinds(events) == ["screen"] and events[0]["screen"] == "ATMOS"


def test_vanished_and_returning_items_do_not_realert():
    _, state = diff(None, snap(PVR, SATH))
    events, state = diff(state, snap(PVR))           # Sathyam briefly missing
    assert events == []
    events, state = diff(state, snap(PVR, SATH))     # ...and back
    assert events == []
    events, state = diff(state, snap(status=NOT_OPEN))  # glitchy "not open" page
    assert events == []
    events, _ = diff(state, snap(PVR, SATH))
    assert events == []


def test_theatre_matched_by_name_when_id_differs():
    _, state = diff(None, snap(Theatre("1022274", "PVR Palazzo, The Nexus Vijaya Mall, Chennai", [show("13:35")])))
    events, _ = diff(state, snap(Theatre("other-id", "PVR: Palazzo, The Nexus Vijaya Mall", [show("13:35")])), "Chennai")
    assert events == []


def test_screen_units_after_midnight():
    t = Theatre("X", "X", [show("20:30"), show("23:55"), show("00:30", day="2026-12-18")])
    units = screen_units(t, 150)
    assert len(units) == 2  # 23:55 and 00:30 overlap


def test_runtime_estimate_from_gaps():
    s = snap(Theatre("X", "X", [show("10:00"), show("12:20"), show("14:40")]), runtime=None)
    assert estimate_runtime(s) == 126  # 0.9 x 140-minute gap
    assert estimate_runtime(snap(PVR, runtime=None)) == 150  # capped at the default


def test_filters():
    w = {"theatre_mode": "selected", "theatres": ["PVR Palazzo, Chennai"], "formats": [], "languages": [], "times": []}
    out = filter_snapshot(snap(PVR, SATH), w, "Chennai")
    assert [t.id for t in out.theatres] == ["PVPZ"]

    w = {"theatre_mode": "any", "formats": ["Dolby"], "languages": [], "times": []}
    assert [t.id for t in filter_snapshot(snap(PVR, SATH), w).theatres] == ["SATH"]

    w = {"theatre_mode": "any", "formats": [], "languages": [], "times": ["Evening"]}
    out = filter_snapshot(snap(PVR, SATH), w)
    assert [(t.id, [s.time for s in t.shows]) for t in out.theatres] == [("PVPZ", ["17:05"])]

    w = {"theatre_mode": "any", "formats": [], "languages": ["tamil"], "times": []}
    assert filter_snapshot(snap(PVR), w).theatres == []
