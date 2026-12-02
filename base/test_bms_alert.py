from bms_alert import extract_venue_cards, page_date, apply_filter, diff, extract_venues, parse_inline_json, url_for_date


def test_url_for_date():
    base = "https://in.bookmyshow.com/buytickets/x-chennai/movie-chen-ET00123456-MT/20261205"
    assert url_for_date(base, "20261207").endswith("-MT/20261207")
    assert url_for_date(base + "/", "20261207").endswith("-MT/20261207")
    assert url_for_date(base.rsplit("/", 1)[0], "20261207").endswith("-MT/20261207")


def test_extract_from_nested_json_and_links():
    blob = {"data": {"ShowDetails": [{"Venues": [
        {"VenueCode": "PVCH", "VenueName": "PVR: Grand Galada, Pallavaram"},
        {"venueCode": "SATH", "venueName": "Sathyam Cinemas: Royapettah"},
    ]}]}}
    links = ["Sathyam Cinemas: Royapettah\nInfo", "Kasi Talkies: Ashok Nagar", ""]
    v = extract_venues([blob], links)
    assert sorted(v.values()) == [
        "Kasi Talkies: Ashok Nagar",
        "PVR: Grand Galada, Pallavaram",
        "Sathyam Cinemas: Royapettah",
    ]


def test_inline_state():
    js = 'window.__INITIAL_STATE__ = {"a": [{"VenueName": "AGS Cinemas: Villivakkam"}]};'
    v = extract_venues(parse_inline_json(js), [])
    assert list(v.values()) == ["AGS Cinemas: Villivakkam"]


def test_filter():
    v = {"pvr: x": "PVR: X", "inox: y": "INOX: Y"}
    assert apply_filter(v, ["pvr"]) == {"pvr: x": "PVR: X"}
    assert apply_filter(v, []) == v


def test_diff_flow():
    a = {"pvr: x": "PVR: X"}
    ab = {**a, "inox: y": "INOX: Y"}
    assert diff(None, "not_open", {}) == ("baseline", [])
    assert diff({"status": "not_open", "venues": {}}, "open", a) == ("opened", ["PVR: X"])
    assert diff({"status": "open", "venues": a}, "open", ab) == ("new", ["INOX: Y"])
    assert diff({"status": "open", "venues": ab}, "open", a) == ("", [])


def test_page_date_and_redirect():
    want = "https://in.bookmyshow.com/movies/chennai/avengers-doomsday-chennai/buytickets/ET00439706/20261217"
    got = "https://in.bookmyshow.com/movies/chennai/avengers-doomsday-chennai/buytickets/ET00439706/20261201"
    assert page_date(want) == "20261217" and page_date(got) == "20261201"


def test_opened_without_names_still_alerts():
    assert diff({"status": "not_open", "venues": {}}, "open", {}) == ("opened", [])


def test_venue_cards_only():
    html = (
        'window.__INITIAL_STATE__ = {"seo":{"cinemas":[{"label":"PVR: Grand Mall, Velachery","link":"x"}]},'
        '"list":[{"type":"venue-card","additionalData":{"venueCode":"PVPZ","seatLegendIds":["4","1"],'
        '"venueName":"PVR: Palazzo, The Nexus Vijaya Mall","isFnBAvailable":true}},'
        '{"type":"venue-card","additionalData":{"venueCode":"DMAC","venueName":"Devi Cineplex: Anna Salai, Chennai"}}]}'
    )
    assert extract_venue_cards(html) == {
        "pvpz": "PVR: Palazzo, The Nexus Vijaya Mall",
        "dmac": "Devi Cineplex: Anna Salai, Chennai",
    }


def test_url_keeps_language_query():
    u = "https://in.bookmyshow.com/movies/chennai/avengers-doomsday/buytickets/ET00526306/20261217?etCodes=*&language=english"
    assert url_for_date(u, "20261218").endswith("/20261218?etCodes=*&language=english")
