from ticketwatch.matching import format_tags, in_time_window, same_theatre, slugify

PAIRS = [  # BookMyShow name, District name (real examples from Chennai)
    ("PVR: Sathyam, Royapettah", "PVR Sathyam, Royapettah, Chennai"),
    ("PVR: VR Chennai, Anna Nagar", "PVR VR Mall, Anna Nagar, Chennai"),
    ("INOX: LUXE Phoenix Market City, Velachery", "INOX Phoenix Market City (formerly Jazz Cinemas), Velachery, Chennai"),
    ("AGS Cinemas OMR: Navlur", "AGS Cinemas OMR, Navlur, Chennai"),
    ("Cinepolis: BSR Mall, OMR, Thoraipakkam", "Cinepolis BSR Mall OMR, Thoraipakkam, Chennai"),
    ("HDFC Millennia PVR: Escape-Express Avenue Mall", "HDFC Millennia PVR Escape-Express Avenue Mall, Chennai"),
    ("PVR: Aerohub, Chennai", "PVR Aerohub, Chennai (Audi 3-All New 3D Projection)"),
    ("INOX: The Marina Mall, OMR", "INOX The Marina Mall OMR, Egatoor, Chennai"),
]


def test_same_theatre_across_sites():
    for a, b in PAIRS:
        assert same_theatre(a, b, "Chennai"), (a, b)


def test_different_branches_do_not_match():
    assert not same_theatre("AGS Cinemas: Maduravoyal", "AGS Cinemas, Villivakkam, Chennai", "Chennai")
    assert not same_theatre("PVR: Palazzo, The Nexus Vijaya Mall", "PVR Sathyam, Royapettah, Chennai", "Chennai")
    assert not same_theatre("", "PVR", "")


def test_format_tags():
    assert format_tags("MS-Infinity Vsn 3d") == ["3D"]
    assert format_tags("IMAX 2D") == ["IMAX", "2D"]
    assert format_tags("English", "PXL") == ["PXL", "2D"]
    assert format_tags("4K DOLBY ATMOS") == ["Dolby", "2D"]
    assert format_tags("4DX 3D") == ["4DX", "3D"]
    assert format_tags("Sangam Cinemas (4K RGB Laser Dolby Atmos 64CH)") == ["Laser", "Dolby", "2D"]


def test_slugify():
    assert slugify("Avengers: Doomsday") == "avengers-doomsday"
    assert slugify("Mr & Mrs Grey") == "mr-mrs-grey"


def test_time_windows():
    assert in_time_window(10 * 60, "Morning")
    assert in_time_window(18 * 60, "Evening")
    assert in_time_window(23 * 60 + 55, "Late night")
    assert in_time_window(30, "Late night")  # 00:30
    assert not in_time_window(30, "Morning")
