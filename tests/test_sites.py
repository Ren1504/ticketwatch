"""Parser tests on small pages shaped like the real ones (captured December 2026)."""

import json

from ticketwatch.models import AVAILABLE, SOLD_OUT
from ticketwatch.sites import bookmyshow as bms
from ticketwatch.sites import district
from ticketwatch.sites.common import merge_theatres


def _bms_show(time24, label, session, style="grey-pill-with-border", screen=None, price="₹ 260.98"):
    s = {
        "title": label, "styleId": style,
        "additionalData": {"sessionId": session, "availStatus": "0" if "grey" in style else "3",
                           "showDateTime": "20261217" + time24.replace(":", ""), "showTime": label},
        "customGestureCTA": {"additionalData": {"bottomSheetData": {"widgets": [
            {"variableData": {"seatCost": price, "seatType": "ELITE"}},
            {"variableData": {"seatCost": "₹ 111.74", "seatType": "BUDGET"}},
        ]}}},
    }
    if screen:
        s["screenAttr"] = screen
    return s


BMS_STATE = {
    "seo": {"queries": {"x": {"data": {"footer": {"links": [
        {"heading": "Top Cinemas in Chennai", "items": [
            {"label": "Vels Theatres: Chennai", "link": "https://in.bookmyshow.com/cinemas/chennai/vels-theatres-chennai/VVGT"}]},
        {"heading": "Movies Now Showing", "items": [{"label": "Eetha", "link": "/movies/eetha/ET00502500"}]},
    ]}}}}},
    "showtimesFunctionalApi": {"queries": {"q": {"data": {"data": {"showtimeWidgets": [
        {"type": "sort"},
        {"data": [{"data": [
            {"type": "venue-card", "additionalData": {"venueCode": "PVPZ", "venueName": "PVR: Palazzo, The Nexus Vijaya Mall"},
             "showtimesSections": [{"text": [{"components": [{"text": "English MS-Infinity Vsn 3d"}]}],
                                    "showtimes": [_bms_show("13:35", "01:35 PM", "41291"),
                                                  _bms_show("16:50", "04:50 PM", "41292", "green-pill-with-border")]}]},
            {"type": "venue-card", "additionalData": {"venueCode": "AGSM", "venueName": "AGS Cinemas: Maduravoyal"},
             "showtimesSections": [{"text": [{"components": [{"text": "Tamil 2D"}]}],
                                    "showtimes": [_bms_show("12:10", "12:10 PM", "58799", screen="4K DOLBY 7.1")]}]},
        ]}]},
    ]}}}}},
}
BMS_HTML = ("<html><head><script>window.__INITIAL_STATE__ = " + json.dumps(BMS_STATE, ensure_ascii=False)
            + ";</script></head><body><main></main></body></html>")


def test_bms_showtimes():
    theatres = bms.parse_showtimes(BMS_HTML)
    assert [t.id for t in theatres] == ["PVPZ", "AGSM"]
    pvr = theatres[0]
    assert [s.start for s in pvr.shows] == ["2026-12-17T13:35", "2026-12-17T16:50"]
    first = pvr.shows[0]
    assert (first.language, first.format, first.availability, first.price, first.session_id) == \
        ("English", "MS-Infinity Vsn 3d", SOLD_OUT, 111.74, "41291")
    assert pvr.shows[1].availability == AVAILABLE
    ags = theatres[1].shows[0]
    assert (ags.language, ags.format, ags.screen) == ("Tamil", "2D", "4K DOLBY 7.1")


def test_bms_format_from_show_sheet_when_sections_untitled():
    show = _bms_show("12:10", "12:10 PM", "58799", screen="4K DOLBY 7.1")
    show["customGestureCTA"]["additionalData"]["bottomSheetData"]["widgets"].insert(
        0, {"layoutId": "format-container", "variableData": {"format": "Tamil • MS-Infinity Vsn 3d"}})
    state = {"x": [{"type": "venue-card", "additionalData": {"venueCode": "AGSM", "venueName": "AGS"},
                    "showtimesSections": [{"showtimes": [show]}]}]}
    html = "<script>window.__INITIAL_STATE__ = " + json.dumps(state, ensure_ascii=False) + "</script>"
    s = bms.parse_showtimes(html)[0].shows[0]
    assert (s.language, s.format, s.screen) == ("Tamil", "MS-Infinity Vsn 3d", "4K DOLBY 7.1")


def test_bms_format_drops_screen_suffix():
    assert bms._split_format("English • MS-Infinity Vsn 3d | BIGPIX") == ("English", "MS-Infinity Vsn 3d")


def test_bms_movie_languages():
    html = ('..."languages":[{"label":"English","code":"EN"},{"description":"Hindi"},{"description":"Tamil"}]...'
            '"languages":["Tamil"]')
    assert bms.parse_movie_languages(html) == ["english", "hindi", "tamil"]


def test_district_language_groups():
    html = ('"serverState":{"movieContents":{"176735":{"languageFormatGroups":[{"language":"English","format":"Mm5dpqTqJz",'
            '"lang":"English","fmtGrpId":"Mm5dpqTqJz"},{"language":"Tamil","format":"chjP5dFQh1","fmtGrpId":"chjP5dFQh1"}],"x":1}}}')
    assert district.parse_language_groups(html) == [("English", "Mm5dpqTqJz"), ("Tamil", "chjP5dFQh1")]
    assert district.parse_language_groups("<html></html>") == []
    movie = {"district": {"slug": "avengers-doomsday", "id": "176735"}}
    assert district.showtimes_url(movie, "chennai", "20261217", "chjP5dFQh1").endswith(
        "-MV176735?frmtid=chjP5dFQh1&fromdate=2026-12-17")


def test_merge_languages():
    from ticketwatch.models import Show, Theatre
    en = [Theatre("PVPZ", "PVR", [Show("2026-12-17T13:35", session_id="1")])]
    ta = [Theatre("PVPZ", "PVR", [Show("2026-12-17T10:00", session_id="2"), Show("2026-12-17T13:35", session_id="1")]),
          Theatre("AGSM", "AGS", [Show("2026-12-17T12:10", session_id="3")])]
    merged = {t.id: [s.start[11:] for s in t.shows] for t in merge_theatres([en, ta])}
    assert merged == {"PVPZ": ["10:00", "13:35"], "AGSM": ["12:10"]}


def test_bms_missing_state():
    assert bms.parse_showtimes("<html>nothing</html>") is None


def test_bms_top_cinemas():
    assert bms.parse_top_cinemas(BMS_HTML) == [{"id": "VVGT", "name": "Vels Theatres: Chennai"}]


def test_bms_urls():
    movie = {"bms": {"code": "ET00526306", "slug": "avengers-doomsday"}}
    assert bms.buytickets_url(movie, "chennai", "20261217") == \
        "https://in.bookmyshow.com/movies/chennai/avengers-doomsday/buytickets/ET00526306/20261217"
    assert bms.buytickets_url(movie, "chennai", "20261217", "Tamil") ==         "https://in.bookmyshow.com/movies/chennai/avengers-doomsday/buytickets/ET00526306/20261217"         "?etCodes=*&language=tamil&refEventCode=ET00526306"
    assert bms.page_date("https://in.bookmyshow.com/movies/chennai/x/buytickets/ET00526306/20261217?language=english") == "20261217"
    m = bms.movie_from_url("https://in.bookmyshow.com/movies/chennai/avengers-doomsday/buytickets/ET00526306/20261217")
    assert m["bms"] == {"code": "ET00526306", "slug": "avengers-doomsday",
                        "url": "https://in.bookmyshow.com/movies/chennai/avengers-doomsday/ET00526306"}
    assert m["title"] == "Avengers Doomsday"
    assert bms.movie_from_url("https://example.com") is None


def test_bms_movie_list():
    data = {"listings": [{"cards": [{
        "ctaUrl": "https://in.bookmyshow.com/movies/chennai/makkal-kaavalan/ET00519986",
        "text": [{"components": [{"text": "Makkal Kaavalan"}]}, {"components": [{"text": "UA16+"}]},
                 {"components": [{"text": "Tamil"}]}],
        "image": {"url": "https://assets-in.bmscdn.com/x.jpg"},
        "analytics": {"genre": "action|drama"},
    }, {
        "ctaUrl": "https://in.bookmyshow.com/movies/chennai/mr-mrs-grey/ET00480001",
        "text": [{"components": [{"text": "Mr & Mrs Grey"}]}, {"components": [{"text": "Mystery/Thriller"}]},
                 {"components": [{"text": "  21K+ Likes"}]}],
        "analytics": {"language": "hindi"},
    }, {"ctaUrl": "https://in.bookmyshow.com/sports/whatever"}]}]}
    now, up = bms.parse_movie_list(data, "upcoming")
    assert now == {"title": "Makkal Kaavalan", "rating": "UA16+", "language": "Tamil", "genre": "Action, Drama",
                   "likes": "", "popularity": 0, "poster": "https://assets-in.bmscdn.com/x.jpg", "status": "upcoming",
                   "bms": {"code": "ET00519986", "slug": "makkal-kaavalan",
                           "url": "https://in.bookmyshow.com/movies/chennai/makkal-kaavalan/ET00519986"}}
    assert (up["language"], up["genre"], up["likes"], up["popularity"]) == ("Hindi", "Mystery, Thriller", "21K+ Likes", 21000)


def test_parse_likes():
    assert bms.parse_likes("490+ Likes") == 490
    assert bms.parse_likes("20.4K+ Likes") == 20400
    assert bms.parse_likes("") == 0


def _d_block(cid, name, km, shows):
    blocks = "".join(
        f'<li class="MovieSessionsListing-module-scss-module__4rcn9q__timeblock" role="button">'
        f'<div class="{col} MovieSessionsListing-module-scss-module__4rcn9q__time">'
        f'<div class="MovieSessionsListing-module-scss-module__4rcn9q__morningIconAbs"></div>{t}'
        + (f'<div class="MovieSessionsListing-module-scss-module__4rcn9q__timeblock__sessionInfo">'
           f'<span class="MovieSessionsListing-module-scss-module__4rcn9q__timeblock__frmt">{scr}</span></div>' if scr else "")
        + f'</div><div class="MovieSessionsListing-module-scss-module__4rcn9q__premiumLabel">{fmt}</div></li>'
        for t, scr, fmt, col in shows)
    return (f'<li class="MovieSessionsListing-module-scss-module__4rcn9q__movieSessions">'
            f'<div class="MovieSessionsListing-module-scss-module__4rcn9q__col1">'
            f'<a href="/movies/x-chennai-CD{cid}"><img alt="{name}"></a>'
            f'<div><a href="/movies/x-chennai-CD{cid}">{name}</a>'
            f'<button class="MovieSessionsListing-module-scss-module__4rcn9q__distanceCta">{km} km away<i></i></button></div></div>'
            f'<ul class="MovieSessionsListing-module-scss-module__4rcn9q__col2">{blocks}</ul></li>')


LD = ('<script type="application/ld+json" data-next-head="">{"@context":"https://schema.org","@type":"ScreeningEvent",'
      '"startDate":"2026-12-17T06:00:00+05:30","endDate":"2026-12-17T08:30:00+05:30"}</script>')
DISTRICT_HTML = ("<html><head>" + LD + "</head><body><ul>"
                 + _d_block("1037033", "Sangam Cinemas (4K RGB Laser), Kilpauk, Chennai", "2.9",
                            [("06:00 AM", "SANGAM 4K", "MS INFINITY VISION 3D", "greyCol"),
                             ("11:30 PM", "SANGAM 4K", "MS INFINITY VISION 3D", "greenCol"),
                             ("12:45 AM", "", "MS INFINITY VISION 3D", "redCol")])
                 + _d_block("1022274", "PVR Palazzo, The Nexus Vijaya Mall, Chennai", "8.2",
                            [("01:35 PM", "", "MS INFINITY VISION 3D", "greyCol")])
                 + "</ul></body></html>")


def test_district_showtimes():
    theatres = district.parse_showtimes(DISTRICT_HTML, "20261217")
    assert [(t.id, t.distance_km) for t in theatres] == [("1037033", 2.9), ("1022274", 8.2)]
    sangam = theatres[0]
    assert sangam.name == "Sangam Cinemas (4K RGB Laser), Kilpauk, Chennai"
    assert [(s.start, s.screen, s.availability) for s in sangam.shows] == [
        ("2026-12-17T06:00", "SANGAM 4K", "sold_out"),
        ("2026-12-17T23:30", "SANGAM 4K", "available"),
        ("2026-12-18T00:45", "", "almost_full"),
    ]
    assert sangam.shows[0].format == "MS INFINITY VISION 3D"


def test_district_ld():
    events = district.parse_ld_events(DISTRICT_HTML)
    assert district.runtime_from_ld(events) == 150
    assert district.page_shows_date(events, "20261217") is True
    assert district.page_shows_date(events, "20261218") is False
    assert district.page_shows_date([], "20261217") is None


def test_district_movie_links():
    html = ('<a href="https://www.district.in/movies/avengers-doomsday-movie-tickets-in-chennai-MV176735">x</a>'
            '<a href="/movies/avengers-doomsday-movie-tickets-in-mumbai-MV176735">x</a>'
            '<a href="/movies/train-movie-tickets-MV239483">x</a>')
    links = district.parse_movie_links(html, "chennai")
    assert district.match_movie("Avengers: Doomsday", links) == {"slug": "avengers-doomsday", "id": "176735"}
    assert district.match_movie("Train", links) == {"slug": "train", "id": "239483"}
    assert district.match_movie("Unknown", links) is None
    movie = {"district": {"slug": "avengers-doomsday", "id": "176735"}}
    assert district.showtimes_url(movie, "chennai", "20261217") == \
        "https://www.district.in/movies/avengers-doomsday-movie-tickets-in-chennai-MV176735?fromdate=2026-12-17"


def test_bms_movie_list_embedded_in_page():
    """BookMyShow now renders the discover data into __INITIAL_STATE__ instead of fetching it."""
    card = {"ctaUrl": "https://in.bookmyshow.com/movies/chennai/train/ET00522201",
            "text": [{"components": [{"text": "Train"}]}, {"components": [{"text": "UA13+"}]},
                     {"components": [{"text": "Tamil"}]}],
            "image": {"url": "https://x/train.jpg"}}
    pending = {"getDiscoveryData-/explore/movies-chennai-": {"status": "uninitialized"}}
    done = {"getDiscoveryData-/explore/movies-chennai-": {"status": "fulfilled", "data": {"listings": [{"cards": [card]}]}}}
    html = ("<script>window.__INITIAL_STATE__ = " + json.dumps({"exploreApi": {"queries": pending}}) + "</script>"
            "<script>window.__INITIAL_STATE__ = " + json.dumps({"exploreApi": {"queries": done}}) + "</script>")
    data = bms.embedded_discovery(html, "/explore/movies-chennai")
    movies = bms.parse_movie_list(data, "now")
    assert [(m["title"], m["language"], m["bms"]["code"]) for m in movies] == [("Train", "Tamil", "ET00522201")]
    assert bms.embedded_discovery(html, "/explore/upcoming-movies-chennai") is None
