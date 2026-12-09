"""Utilities: retries, text sanitization, path safety, and hashing."""

from __future__ import annotations

import pytest

from app.utils.files import (
    ensure_within,
    hash_text,
    human_size,
    safe_join,
    sanitize_filename,
    sha256_file,
    slugify,
)
from app.utils.retry import (
    NetworkError,
    QuotaError,
    ValidationError,
    classify_exception,
    with_retries,
)
from app.utils.validation import sanitize_text, validate_http_url, validate_job_id


class TestSlugAndNames:
    def test_slugify(self):
        assert slugify("How Tides Work!") == "how-tides-work"
        assert slugify("  ...  ") == "video"
        assert len(slugify("x" * 100, 20)) <= 20

    def test_sanitize_filename_strips_paths(self):
        assert sanitize_filename("../../etc/passwd") == "passwd"
        assert sanitize_filename("") == "file"

    def test_human_size(self):
        assert human_size(512).endswith("B")
        assert human_size(1024 * 1024).startswith("1.0 MB")


class TestPathSafety:
    def test_safe_join_blocks_traversal(self, tmp_path):
        with pytest.raises(ValueError):
            safe_join(tmp_path / "root", "..", "escape")

    def test_ensure_within(self, tmp_path):
        root = tmp_path / "root"
        root.mkdir()
        child = root / "a" / "b.txt"
        assert ensure_within(root, child) == child.resolve()
        with pytest.raises(ValueError):
            ensure_within(root, tmp_path / "other.txt")


class TestTextSanitization:
    def test_removes_control_characters(self):
        assert sanitize_text("hello\x00 world\nnext") == "hello world next"

    def test_truncates(self):
        assert len(sanitize_text("a" * 1000, max_length=50)) == 50

    def test_allows_newlines_when_requested(self):
        assert "\n" in sanitize_text("a\nb", allow_newlines=True)

    def test_url_scheme(self):
        assert validate_http_url("https://example.com/a") == "https://example.com/a"
        with pytest.raises(ValueError):
            validate_http_url("ftp://example.com")

    def test_job_id(self):
        assert validate_job_id("job-123") == "job-123"
        with pytest.raises(Exception):
            validate_job_id("../bad")


class TestHashing:
    def test_sha256_and_hash_text(self, tmp_path):
        path = tmp_path / "x.bin"
        path.write_bytes(b"hello")
        assert sha256_file(path) == "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"
        assert len(hash_text("hello")) == 16


class TestRetries:
    @pytest.mark.asyncio
    async def test_retries_transient_error(self):
        calls = {"n": 0}

        async def operation(attempt: int) -> str:
            calls["n"] += 1
            if calls["n"] < 3:
                raise NetworkError("temporary network failure")
            return "ok"

        result = await with_retries(
            operation, attempts=4, base_delay=0.001, max_delay=0.002, stage="test"
        )
        assert result == "ok"
        assert calls["n"] == 3

    @pytest.mark.asyncio
    async def test_does_not_retry_validation_error(self):
        calls = {"n": 0}

        async def operation(attempt: int) -> str:
            calls["n"] += 1
            raise ValidationError("bad input")

        with pytest.raises(ValidationError):
            await with_retries(operation, attempts=5, base_delay=0.001, stage="test")
        assert calls["n"] == 1

    def test_classification(self):
        assert classify_exception(NetworkError("x")) == ("network", True)
        assert classify_exception(QuotaError("x")) == ("quota", True)
        assert classify_exception(ValidationError("x")) == ("validation", False)
        assert classify_exception(ValueError("x")) == ("validation", False)
        assert classify_exception(RuntimeError("boom")) == ("application", False)
