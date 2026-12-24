"""The protocol document says all the HTML protocol says, in the site's schema."""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path

import jsonschema
import pytest
from protocol_scenarios import SCENARIOS, Race

from app.html_writer import write_absolute_protocol, write_group_protocol
from app.models import StartProtocolElement
from app.protocol_document import build_absolute_document, build_group_document

SCHEMA = json.loads(
    (Path(__file__).parent / "fixtures" / "protocol-document-v1.json").read_text()
)
HEADER_STYLE = "header-row-marker"
_MAX_CELLS = 100_000
_MAX_DEPTH = 3


def check_document_rules(document: dict) -> None:
    """What the site checks beyond the JSON Schema: ids, references and the budget."""
    groups = [g["id"] for g in document.get("groups", [])]
    toggles = [t["id"] for t in document.get("toggles", [])]
    assert len(groups) == len(set(groups)), "group ids are unique"
    assert len(toggles) == len(set(toggles)), "toggle ids are unique"
    assert "" not in groups
    cells = 0
    # Sections nest -- a ladder holds stages, a stage its heats -- three deep at most.
    stack = [(section, 1) for section in document["sections"]]
    while stack:
        section, depth = stack.pop()
        assert depth <= _MAX_DEPTH, "sections nest three deep at most"
        stack.extend((child, depth + 1) for child in section.get("sections", []))
        columns = section.get("columns", [])
        rows = section.get("rows", [])
        ids = [c["id"] for c in columns]
        assert len(ids) == len(set(ids)), "column ids are unique"
        for column in columns:
            assert column.get("toggle") in (None, *toggles)
            _check_lines(column.get("sub_label", []), toggles)
        assert section.get("group") in (None, *groups)
        for row in rows:
            assert set(row["cells"]) <= set(ids)
            assert row.get("group") in (None, *groups)
            for cell in row["cells"].values():
                if isinstance(cell, dict):
                    _check_lines(cell.get("sub", []), toggles)
        cells += len(ids) * len(rows)
        cells += sum(1 for row in rows if row.get("note"))
    assert cells <= _MAX_CELLS


def _check_lines(lines: list, toggles: list[str]) -> None:
    """A second line's switch is one the document declares; ten lines at most."""
    assert len(lines) <= 10
    for line in lines:
        if isinstance(line, dict):
            assert line.get("toggle") in (None, *toggles)


def _documents(race: Race) -> dict[str, dict]:
    return {
        "group": build_group_document(
            race.protocol, race.groups, race.cfg, race.n_points
        ),
        "absolute": build_absolute_document(
            race.protocol, race.groups, race.cfg, race.n_points
        ),
    }


class _Tables(HTMLParser):
    """The text of every data cell of every table, split where the HTML breaks lines."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[list[str]] = []
        self._header = False
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.tables.append([])
        elif tag == "tr":
            self._header = dict(attrs).get("style") == HEADER_STYLE
        elif tag == "td" and not self._header:
            self._cell = [""]
        elif tag == "br" and self._cell is not None:
            self._cell.append("")

    def handle_endtag(self, tag):
        if tag == "td" and self._cell is not None:
            self.tables[-1].extend(part for part in self._cell if part.strip())
            self._cell = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell[-1] += data


def _tokens(texts: list[str]) -> list[str]:
    """Words and numbers, ignoring how the parts of a cell are glued or bracketed."""
    out: list[str] = []
    for text in texts:
        out.extend(re.findall(r"[^\s()]+", text.replace("\xa0", " ")))
    return sorted(out)


def _line_text(line) -> str:
    return line["text"] if isinstance(line, dict) else line


def _document_texts(section: dict) -> list[str]:
    texts = []
    for row in section["rows"]:
        for cell in row["cells"].values():
            if isinstance(cell, str):
                texts.append(cell)
            else:
                texts.append(cell["text"])
                texts.extend(_line_text(line) for line in cell.get("sub", []))
        if row.get("note"):
            texts.extend(row["note"].split("\n"))
    return texts


def _html_tables(race: Race, kind: str, tmp_path: Path) -> tuple[list[list[str]], str]:
    race.cfg.styles.top_line_style = HEADER_STYLE
    path = tmp_path / f"{kind}.html"
    writer = write_group_protocol if kind == "group" else write_absolute_protocol
    writer(str(path), race.protocol, race.groups, race.cfg, race.n_points)
    text = path.read_text(encoding="utf-8")
    parser = _Tables()
    parser.feed(text)
    return parser.tables, text


@pytest.mark.parametrize("name", sorted(SCENARIOS))
@pytest.mark.parametrize("kind", ["group", "absolute"])
def test_document_matches_the_schema_and_the_sites_rules(name, kind):
    document = _documents(SCENARIOS[name]())[kind]
    jsonschema.validate(document, SCHEMA)
    check_document_rules(document)


@pytest.mark.parametrize("name", sorted(SCENARIOS))
@pytest.mark.parametrize("kind", ["group", "absolute"])
def test_document_holds_every_value_the_html_shows(name, kind, tmp_path):
    race = SCENARIOS[name]()
    tables, _ = _html_tables(race, kind, tmp_path)
    document = _documents(SCENARIOS[name]())[kind]
    assert len(tables) == len(document["sections"])
    for html_cells, section in zip(tables, document["sections"], strict=True):
        assert _tokens(html_cells) == _tokens(_document_texts(section)), section.get(
            "title"
        )


@pytest.mark.parametrize("name", sorted(SCENARIOS))
@pytest.mark.parametrize("kind", ["group", "absolute"])
def test_switches_exist_exactly_where_the_html_has_buttons(name, kind, tmp_path):
    race = SCENARIOS[name]()
    _, text = _html_tables(race, kind, tmp_path)
    toggles = {t["id"]: t for t in _documents(SCENARIOS[name]())[kind]["toggles"]}
    assert ("splits" in toggles) == ("'Lap " in text)
    assert ("lap_stats" in toggles) == ("'Additional " in text)
    assert all(t["default"] is True for t in toggles.values())


def test_splits_without_buttons_have_no_switch_and_stay_visible():
    document = _documents(SCENARIOS["mass_points_no_buttons"]())["group"]
    splits = [c for c in document["sections"][0]["columns"] if "_s" in c["id"]]
    assert splits
    assert all("toggle" not in c for c in splits)
    assert document["toggles"] == []


def _stats(cell) -> list[dict]:
    return [line for line in cell.get("sub", []) if isinstance(line, dict)]


def test_lap_statistics_sit_under_the_lap_time_as_in_the_html():
    document = _documents(SCENARIOS["mass_lap_stats"]())["group"]
    section = document["sections"][0]
    assert not [c for c in section["columns"] if "rank" in c["id"]]
    lap = next(c for c in section["columns"] if c["id"] == "lap1")
    assert [line["toggle"] for line in lap["sub_label"] if isinstance(line, dict)] == [
        "lap_stats",
        "lap_stats",
    ]
    first = section["rows"][0]["cells"]["lap1"]
    assert len(_stats(first)) == 2
    assert all(line["toggle"] == "lap_stats" for line in _stats(first))
    without = _documents(SCENARIOS["mass_lap_stats_no_finish"]())["group"]
    assert len(_stats(without["sections"][0]["rows"][0]["cells"]["lap1"])) == 1


def test_tries_mark_counted_attempts_and_list_their_penalties():
    document = _documents(SCENARIOS["tries_asc"]())["group"]
    rows = [r for s in document["sections"] for r in s["rows"]]
    boris = next(r for r in rows if r["cells"].get("name") == "Boris Tries")
    attempt2 = boris["cells"]["lap2"]
    assert attempt2["sub"] == ["Gate <7> & flag:5sec"]
    strong = [
        k for k, v in boris["cells"].items() if isinstance(v, dict) and v.get("strong")
    ]
    assert len(strong) == 1


def test_tries_closed_attempt_without_finish_says_dnf():
    document = _documents(SCENARIOS["tries_asc"]())["group"]
    rows = [r for s in document["sections"] for r in s["rows"]]
    vera = next(r for r in rows if r["cells"].get("name") == "Vera Tries")
    assert vera["cells"]["lap2"] == "DNF"


def test_disqualification_reasons_become_a_note():
    document = _documents(SCENARIOS["mass_print_all"]())["absolute"]
    gleb = next(
        r for r in document["sections"][0]["rows"] if r["cells"]["name"] == "Gleb Orlov"
    )
    assert gleb["status"] == "dsq"
    assert gleb["cells"]["place"] == "DSQ"
    assert "cut the course" in gleb["note"]
    assert "result" not in gleb["cells"]


def test_custom_start_shows_the_first_crossing_or_not_started():
    document = _documents(SCENARIOS["custom_basic"]())["group"]
    rows = {r["cells"]["name"]: r for s in document["sections"] for r in s["rows"]}
    assert rows["Vera Never"]["cells"]["start"] == "NOT STARTED"
    assert rows["Vera Never"]["status"] == "dns"
    assert rows["Anna Custom"]["cells"]["start"].startswith("1970-01-04 ")


def test_relay_number_lists_every_member():
    document = _documents(SCENARIOS["mass_relay"]())["group"]
    bib = document["sections"][0]["rows"][0]["cells"]["bib"]
    assert bib["sub"] and bib["text"] in ("10", "20")


def test_absolute_rows_carry_their_group_even_without_a_group_column():
    race = SCENARIOS["mass_basic"]()
    race.cfg.show_group = False
    document = _documents(race)["absolute"]
    assert [g["id"] for g in document["groups"]] == ["W30", "M40"]
    assert "group" not in [c["id"] for c in document["sections"][0]["columns"]]
    assert {r["group"] for r in document["sections"][0]["rows"]} == {"W30", "M40"}


def test_header_and_footer_carry_the_race_info():
    document = _documents(SCENARIOS["mass_basic"]())["group"]
    # The date, the place, the course and the sponsors are on the site's event page.
    assert [i.get("key") for i in document["header"]] == ["weather"]
    assert [i.get("key") for i in document["footer"]] == [
        "organizer",
        "referee",
        "secretary",
        None,
    ]
    assert document["title"] == "Scenario race"
    assert document["generator"]["name"] == "FinishProtocolGenerator"


def test_label_markup_becomes_plain_text():
    race = SCENARIOS["mass_points_buttons"]()
    document = _documents(race)["group"]
    assert document["toggles"][0]["label"] == "Show/Hide CP Splits By Lap"


def test_language_is_sent_only_when_set():
    race = SCENARIOS["mass_basic"]()
    assert "lang" not in _documents(race)["group"]
    race.cfg.protocol_language = "ru"
    assert _documents(race)["group"]["lang"] == "ru"


@pytest.mark.parametrize(
    ("language", "split"),
    [
        ("ru", "(\u043e\u0442\u0441\u0435\u0447\u043a\u0430 2)"),
        ("kk", "(2-\u0430\u0440\u0430\u043b\u044b\u049b)"),
        ("en", "(2 split)"),
    ],
)
def test_a_split_is_headed_in_the_protocols_language(language, split, tmp_path):
    race = SCENARIOS["mass_points_buttons"]()
    race.cfg.protocol_language = language
    path = tmp_path / "page.html"
    documents = _documents(race)
    for name, write in (
        ("group", write_group_protocol),
        ("absolute", write_absolute_protocol),
    ):
        columns = documents[name]["sections"][0]["columns"]
        assert split in [column["label"] for column in columns]
        write(str(path), race.protocol, race.groups, race.cfg, race.n_points)
        assert f"<NOBR>{split}</NOBR>" in path.read_text(encoding="utf-8")


def test_building_the_document_leaves_the_html_unchanged(tmp_path):
    race = SCENARIOS["example_race"]()
    path = tmp_path / "abs.html"
    _documents(race)
    write_absolute_protocol(
        str(path), race.protocol, race.groups, race.cfg, race.n_points
    )
    golden = (
        Path(__file__).parent / "fixtures" / "golden" / "example_race.absolute.html"
    )
    assert path.read_text(encoding="utf-8") == golden.read_text(encoding="utf-8")


def test_a_lap_is_grouped_only_when_it_has_several_columns():
    plain = _documents(SCENARIOS["mass_basic"]())["group"]["sections"][0]["columns"]
    assert all("group" not in c for c in plain)
    split = _documents(SCENARIOS["mass_points_buttons"]())["group"]["sections"][0]
    lap1 = [c for c in split["columns"] if c["id"].startswith("lap1")]
    assert len(lap1) > 1 and {c["group"] for c in lap1} == {"Lap 1"}


def _race_with_groups(*group_names: str) -> Race:
    from protocol_scenarios import _cfg, _mark, _run

    cfg = _cfg()
    starts = [
        f"{i}#Rider {i}#{name}#1#1#1990####" for i, name in enumerate(group_names, 1)
    ]
    groups = [(name, 100) for name in dict.fromkeys(group_names)]
    finishes = [_mark(i, 200 + i * 10) for i in range(1, len(group_names) + 1)]
    return _run(cfg, starts, groups, finishes)


@pytest.mark.parametrize("kind", ["group", "absolute"])
def test_a_rider_without_a_group_gives_a_valid_document(kind):
    document = _documents(_race_with_groups("", "M30"))[kind]
    jsonschema.validate(document, SCHEMA)
    check_document_rules(document)
    rows = [r for s in document["sections"] for r in s["rows"]]
    no_group = next(r for r in rows if r["cells"]["name"] == "Rider 1")
    assert "group" not in no_group


@pytest.mark.parametrize("kind", ["group", "absolute"])
def test_long_group_names_with_one_beginning_stay_two_groups(kind):
    first, second = "A" * 100 + "1", "A" * 100 + "2"
    document = _documents(_race_with_groups(first, second))[kind]
    jsonschema.validate(document, SCHEMA)
    check_document_rules(document)
    ids = [g["id"] for g in document["groups"]]
    assert len(ids) == len(set(ids)) == 2
    assert all(len(i) <= 100 for i in ids)
    assert [g["label"] for g in document["groups"]] == [first, second]
    rows = [r for s in document["sections"] for r in s["rows"]]
    if kind == "absolute":
        assert {r["group"] for r in rows} == set(ids)
    else:
        assert [s["group"] for s in document["sections"]] == ids


def test_group_ids_stay_the_same_from_run_to_run():
    long_name = "B" * 150
    once = _documents(_race_with_groups(long_name))["group"]["groups"]
    again = _documents(_race_with_groups(long_name))["group"]["groups"]
    assert once == again


def test_lap_ranks_are_not_computed_when_they_are_not_shown(monkeypatch):
    import app.protocol_document as builder

    calls = []
    real = builder.lap_ranks
    monkeypatch.setattr(builder, "lap_ranks", lambda *a: calls.append(1) or real(*a))
    _documents(SCENARIOS["mass_basic"]())
    assert calls == []
    _documents(SCENARIOS["mass_lap_stats"]())
    assert calls


@pytest.mark.parametrize("kind", ["group", "absolute"])
def test_a_short_name_equal_to_a_long_names_id_stays_its_own_group(kind):
    from app.protocol_document import _group_id

    long_name = "A" * 101
    short_name = _group_id(long_name)  # a legitimate 100-character name
    document = _documents(_race_with_groups(long_name, short_name))[kind]
    check_document_rules(document)
    ids = [g["id"] for g in document["groups"]]
    assert len(ids) == len(set(ids)) == 2
    assert [g["label"] for g in document["groups"]] == [long_name, short_name]
    assert _group_id(short_name) == _group_id(short_name)  # stable from run to run


@pytest.mark.parametrize(
    ("typed", "sent"),
    [
        (" RU ", "ru"),
        ("kk", "kk"),
        ("pt-BR", "pt-br"),
        ("Russian", None),
        ("ru_RU", None),
    ],
)
def test_the_language_field_sends_only_a_language_code(typed, sent):
    race = SCENARIOS["mass_basic"]()
    race.cfg.protocol_language = typed
    document = _documents(race)["group"]
    assert document.get("lang") == sent
    jsonschema.validate(document, SCHEMA)


def test_columns_are_ranked_for_a_screen_that_cannot_show_them_all():
    document = _documents(SCENARIOS["mass_all_columns"]())["group"]
    rank = {c["id"]: c.get("priority", 1) for c in document["sections"][0]["columns"]}
    assert rank["place"] == rank["name"] == rank["result"] == 1
    # Left out first to last: extra info, year, city, team, laps, number, start delay.
    order = ["extra", "year", "city", "team", "lap1", "bib", "start"]
    assert [rank[c] for c in order] == sorted((rank[c] for c in order), reverse=True)
    assert len({rank[c] for c in order}) == len(order)


def test_every_lap_and_its_splits_share_one_rank_and_nothing_else_does():
    document = _documents(SCENARIOS["mass_points_everything"]())["absolute"]
    columns = document["sections"][0]["columns"]
    laps = [c for c in columns if c["id"].startswith("lap")]
    assert len(laps) > 3 and len({c["priority"] for c in laps}) == 1
    others = [c.get("priority") for c in columns if not c["id"].startswith("lap")]
    assert laps[0]["priority"] not in others
    ranked = [p for p in others if p]
    assert len(ranked) == len(set(ranked))  # bib and group no longer fall out together


def test_more_second_lines_than_the_site_takes_are_joined_keeping_switched_ones():
    from app.protocol_document import _fit_lines

    stats = [{"text": "0:00 (1)", "toggle": "lap_stats"}] * 2
    lines = _fit_lines([f"penalty {i}" for i in range(12)] + stats)
    assert len(lines) == 10
    assert lines[-2:] == stats
    assert all(f"penalty {i}" in " ".join(map(str, lines)) for i in range(12))


def test_a_relays_members_are_named_as_text():
    # The site joins a relay's members by <BR> and escapes them for the HTML protocol.
    # The # of an apostrophe's &#x27; is a space in the start list: # parts its fields.
    race = SCENARIOS["mass_basic"]()
    rider = race.protocol[0]
    line = StartProtocolElement.from_line(
        "7#O& x27;Neill Sam<BR>Kim &lt;Kay&gt;<BR>Fit&center"  # no "&cent" sign
        "#A#1#1#<BR>1991<BR>1992#Team#Val d& x27;Or<BR><BR>Rome##0 00:00:00.000#"
    )
    rider.name, rider.year_of_birth = line.name, line.year_of_birth
    rider.city = line.city
    race.cfg.show_name = race.cfg.show_age = race.cfg.show_city = True
    rows = _documents(race)["absolute"]["sections"][0]["rows"]
    cells = next(r["cells"] for r in rows if r["cells"]["bib"] == rider.competitor_id)
    assert cells["name"] == "O'Neill Sam, Kim <Kay>, Fit&center"
    # A member's empty place is kept, or the next one's year and town read as his.
    assert (cells["year"], cells["city"]) == ("-, 1991, 1992", "Val d'Or, -, Rome")
