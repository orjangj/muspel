"""System tests: muspel run in-process on a real realm with real git, in a temporary folder.

A realm with snapshots takes many git calls to build, so each module builds the realms it needs once and gives each
test that writes a copy of its own. Tests that only read share the realm they were built on.
"""

import pytest

from tests.conftest import Realm


def snapshot_realm(tmp, *issues):
    """A realm with snapshots, project api with a task per title in issues, and project web."""
    realm = Realm(tmp, pinned=True).init()
    realm.ok("project", "add", "web", "Web app")
    for title in issues:
        realm.issue(title)
    return realm


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    """The module's realm: snapshots, project api with tasks api:1 First and api:2 Second, and project web."""
    return snapshot_realm(tmp_path_factory.mktemp("template"), "First", "Second")


@pytest.fixture
def realm(template, tmp_path):
    """A copy of the module's realm for one test."""
    return template.copy(tmp_path)


def pytest_collection_modifyitems(items):
    """Run each system test module on one worker, so that its realms are built once (with `--dist loadgroup`)."""
    for item in items:
        if "tests/system/" in item.nodeid:
            item.add_marker(pytest.mark.xdist_group(item.module.__name__))
