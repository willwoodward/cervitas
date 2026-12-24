from cervitas import geo


def test_council_and_dea_lookup():
    assert geo.council_at(54.5973, -5.9301) == "belfast"  # City Hall
    assert geo.council_at(54.9966, -7.3086) == "derry-strabane"
    assert geo.dea_at(54.8634, -6.2768) == "Ballymena"


def test_assembly_constituency():
    assert geo.assembly_constituency_at(54.8634, -6.2768) == "North Antrim"


def test_outside_ni():
    assert geo.council_at(53.35, -6.26) is None  # Dublin
    assert not geo.in_ni(51.5, -0.12)


def test_postcode_regex():
    assert geo.find_postcode("Site at 12 Main St, Ballymena BT42 1AA") == "BT42 1AA"
    assert geo.find_postcode("no postcode here") is None
