"""`muspel forge` checks the notes before it writes: errors stop it, warnings do not unless --strict."""

import json

BAD_NOTE = (
    "---\nid: 9\ntype: story\nstatus: open\nsince: 2026-12-01\ncreated: 2026-12-01\nplan: backlog\nupstream: []\n"
    "---\n# Bad\n"
)
NO_DONE_WHEN = "no `## Done when`: say what is true when it is done"
SUMMARY_ONE_WARNING = "1 issues, 0 errors, 1 warnings"


def unscored(realm):
    """A task without a score, whose note has no Done when, so check warns."""
    realm.issue("Unscored", scored=False)


def bad(realm):
    """A note of an unknown type, so check finds an error."""
    (realm.root / "projects" / "api" / "issues").mkdir(parents=True, exist_ok=True)
    (realm.root / "projects" / "api" / "issues" / "9-bad.md").write_text(BAD_NOTE)


def test_forge_with_a_warning_writes_and_prints_only_the_count(realm):
    unscored(realm)

    code, out, _ = realm.run("forge")

    assert code == 0
    assert "Unscored" in realm.roadmap()
    assert NO_DONE_WHEN not in out
    assert out.splitlines()[-1] == SUMMARY_ONE_WARNING


def test_forge_with_an_error_writes_nothing_and_exits_one(realm):
    realm.ok("forge")
    before = realm.roadmap()
    bad(realm)

    code, out, _ = realm.run("forge")

    assert code == 1
    assert "projects/api/issues/9-bad.md: error: type 'story'" in out
    assert "nothing written" in out
    assert realm.roadmap() == before


def test_forge_strict_with_a_warning_writes_nothing_and_exits_one(realm):
    realm.ok("forge")
    before = realm.roadmap()
    unscored(realm)

    code, out, _ = realm.run("forge", "--strict")

    assert code == 1
    assert NO_DONE_WHEN in out
    assert realm.roadmap() == before


def test_forge_check_strict_with_a_warning_exits_one(realm):
    unscored(realm)
    realm.ok("forge")

    code, _, _ = realm.run("forge", "--check", "--strict")

    assert code == 1


def test_forge_json_gives_the_findings(realm):
    unscored(realm)

    data = realm.json("forge")

    assert (data["errors"], data["warnings"], data["issues"]) == (0, 1, 1)
    assert data["findings"][0]["message"] == NO_DONE_WHEN


def test_forge_json_with_an_error_reports_the_check_and_writes_nothing(realm):
    bad(realm)

    code, out, _ = realm.run("forge", "--json")

    assert (code, json.loads(out)["check"], json.loads(out)["errors"]) == (1, True, 1)
    assert not (realm.root / "projects" / "api" / "ROADMAP.md").exists()


def test_forge_fetch_with_an_error_does_not_fetch(realm):
    bad(realm)

    code, out, _ = realm.run("forge", "--fetch")

    assert code == 1
    assert "links read" not in out
