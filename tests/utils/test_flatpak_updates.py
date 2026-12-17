"""Regression tests for GitHub-based PyCab Flatpak update discovery."""

import io
import json

import pytest

from pytrain.utils import flatpak_updates


def test_version_key_includes_packaging_revision():
    assert flatpak_updates.version_key("v2.12.4-3") > flatpak_updates.version_key("2.12.4-2")
    assert flatpak_updates.version_key("v2.12.5") > flatpak_updates.version_key("v2.12.4-99")
    assert flatpak_updates.version_key("v2.12.4") == flatpak_updates.version_key("2.12.4-0")


@pytest.mark.parametrize("tag", ["", "main", "v2.12", "v2.12.4-rc1", "v2.12.4-1-extra"])
def test_rejects_invalid_tags(tag):
    with pytest.raises(ValueError):
        flatpak_updates.version_key(tag)


def test_release_check_requires_complete_assets(monkeypatch):
    payload = {
        "tag_name": "v2.12.4-4",
        "html_url": "https://github.com/cdswindell/PyCab-Flatpak/releases/tag/v2.12.4-4",
        "assets": [{"name": "PyCab.flatpak"}, {"name": "PyCab.flatpak.sha256"}],
    }

    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *_):
            self.close()

    def fake_open(request, timeout):
        assert request.full_url == flatpak_updates.RELEASE_URL
        assert timeout == 5.0
        return Response(json.dumps(payload).encode())

    monkeypatch.setattr(flatpak_updates, "urlopen", fake_open)
    result = flatpak_updates.check_flatpak_update("v2.12.4-3")
    assert result.available
    assert result.available_tag == "v2.12.4-4"
    assert not flatpak_updates.check_flatpak_update("v2.12.4-4").available

    payload["assets"].pop()
    with pytest.raises(ValueError, match="missing"):
        flatpak_updates.check_flatpak_update("v2.12.4-3")


def test_release_check_does_not_mutate_other_update_paths(monkeypatch):
    monkeypatch.setenv("PYTRAIN_DISABLE_SELF_UPDATE", "1")
    from pytrain.utils.update_policy import self_update_disabled

    assert self_update_disabled()
    assert flatpak_updates.version_key("v2.12.4-3") == (2, 12, 4, 0, 3, 0)


def test_development_tag_ordering():
    tags = [
        "v2.12.10-2",
        "v2.12.10-2-dev.1",
        "v2.12.10-2-dev.2",
        "v2.12.10-3",
        "v2.12.10-3-dev.1",
        "v2.12.11",
    ]
    keys = [flatpak_updates.version_key(tag) for tag in tags]
    assert keys == sorted(keys)
    assert len(set(keys)) == len(keys)


@pytest.mark.parametrize(
    "tag,expected",
    [
        ("v2.17.15", (2, 17, 15, 0, 0, 0)),
        ("2.17.15.0", (2, 17, 15, 0, 0, 0)),
        ("v2.17.15.1", (2, 17, 15, 1, 0, 0)),
        ("v2.17.15.1-2-dev.3", (2, 17, 15, 1, 2, 3)),
    ],
)
def test_four_part_versions_keep_maintenance_and_packaging_revisions_separate(tag, expected):
    assert flatpak_updates.version_key(tag) == expected


def test_four_part_update_ordering_preserves_old_bundle_revisions():
    tags = ["v2.17.15-99", "v2.17.15.1", "v2.17.15.1-2", "v2.17.15.2", "v2.17.16"]
    keys = [flatpak_updates.version_key(tag) for tag in tags]
    assert keys == sorted(keys)
    assert len(set(keys)) == len(keys)


@pytest.mark.parametrize("tag", ["v2.17.15.1.2", "2.17.15a", "v2.17.15.1rc1"])
def test_unsupported_release_components_and_prereleases_are_rejected(tag):
    with pytest.raises(ValueError):
        flatpak_updates.version_key(tag)


def test_update_discovery_accepts_a_four_part_release_from_an_older_installation(monkeypatch, tmp_path):
    release = {
        "tag_name": "v2.17.15.1",
        "html_url": "https://github.com/cdswindell/PyCab-Flatpak/releases/tag/v2.17.15.1",
        "assets": [{"name": "PyCab.flatpak"}, {"name": "PyCab.flatpak.sha256"}],
    }
    monkeypatch.setattr(flatpak_updates, "urlopen", lambda *_args, **_kwargs: io.BytesIO(json.dumps(release).encode()))
    assert flatpak_updates.check_flatpak_update("v2.17.15-99").available
    assert not flatpak_updates.check_flatpak_update("v2.17.15.1").available
    assert not flatpak_updates.check_flatpak_update("v2.17.15.2").available
    installed = tmp_path / "release-tag"
    installed.write_text("v2.17.15.1\n")
    monkeypatch.setenv("FLATPAK_ID", "io.github.cdswindell.PyCab")
    monkeypatch.setattr(flatpak_updates, "RELEASE_TAG_FILE", installed)
    assert flatpak_updates.installed_flatpak_tag() == "v2.17.15.1"
