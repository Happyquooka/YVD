"""Artifact packaging primitives: checksums, ZIP layout, and safe deletion."""

from __future__ import annotations

import zipfile

import pytest

from app.services.artifact_manager import (
    PackagingError,
    iter_files,
    safe_clean,
    sha256_file,
    write_checksums,
    zip_directory,
)


@pytest.fixture()
def tree(tmp_path):
    root = tmp_path / "job"
    (root / "long_form").mkdir(parents=True)
    (root / "shorts" / "short_01").mkdir(parents=True)
    (root / "long_form" / "video.mp4").write_bytes(b"video-bytes")
    (root / "long_form" / "subtitles.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nHi\n")
    (root / "shorts" / "short_01" / "video.mp4").write_bytes(b"short-bytes")
    return root


class TestChecksums:
    def test_sha256_known_value(self, tmp_path):
        path = tmp_path / "x"
        path.write_bytes(b"abc")
        assert sha256_file(path) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"

    def test_checksums_cover_all_files(self, tree, tmp_path):
        output = write_checksums(tree, tree / "checksums.sha256")
        text = output.read_text()
        assert "long_form/video.mp4" in text
        assert "shorts/short_01/video.mp4" in text
        assert "checksums.sha256" not in text


class TestZip:
    def test_zip_layout_and_contents(self, tree, tmp_path):
        zip_path = zip_directory(tree, tmp_path / "job.zip", arc_root="job")
        assert zip_path.exists()
        with zipfile.ZipFile(zip_path) as archive:
            names = set(archive.namelist())
        assert "job/long_form/video.mp4" in names
        assert "job/shorts/short_01/video.mp4" in names

    def test_missing_directory_raises(self, tmp_path):
        with pytest.raises(PackagingError):
            zip_directory(tmp_path / "missing", tmp_path / "x.zip")

    def test_iter_files_skips_junk(self, tree):
        (tree / ".DS_Store").write_bytes(b"junk")
        (tree / "partial.tmp").write_bytes(b"junk")
        names = {path.name for path in iter_files(tree)}
        assert ".DS_Store" not in names
        assert "partial.tmp" not in names


class TestSafeClean:
    def test_refuses_root(self, tmp_path):
        with pytest.raises(PackagingError):
            safe_clean(tmp_path, tmp_path)

    def test_refuses_outside(self, tmp_path):
        root = tmp_path / "root"
        root.mkdir()
        with pytest.raises(PackagingError):
            safe_clean(tmp_path / "other", root)

    def test_removes_child(self, tmp_path):
        root = tmp_path / "root"
        child = root / "job"
        child.mkdir(parents=True)
        (child / "file").write_text("x")
        safe_clean(child, root)
        assert not child.exists()
