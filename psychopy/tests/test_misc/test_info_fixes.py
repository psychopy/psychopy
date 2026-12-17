"""Regression tests for psychopy.info._getSha1hexDigest and APP_FLAG_LIST."""

import hashlib

from psychopy.info import APP_FLAG_LIST, _getSha1hexDigest


def test_get_sha1_hex_digest_for_str_and_int():
    """Strings and non-string scalars must be UTF-8 encoded before hashing."""
    expected = hashlib.sha1(b"1").hexdigest()
    assert expected == "356a192b7913b04c54574d18c28d46e6395428ab"
    assert _getSha1hexDigest("1") == expected
    assert _getSha1hexDigest(1) == expected


def test_get_sha1_hex_digest_for_unicode_and_bytes():
    """Unicode strings, bytes, and bytearrays must all hash cleanly."""
    text = "psychopy-test-cafe\u00e9"
    assert _getSha1hexDigest(text) == hashlib.sha1(text.encode("utf-8")).hexdigest()

    raw = b"\x00\x01\x02hello"
    expected_raw = hashlib.sha1(raw).hexdigest()
    assert _getSha1hexDigest(raw) == expected_raw
    assert _getSha1hexDigest(bytearray(raw)) == expected_raw


def test_get_sha1_hex_digest_for_files(tmp_path):
    """isfile=True hashes file bytes and returns None for missing paths."""
    payload = b"experiment script bytes\n\xff\x00"
    sample = tmp_path / "script.py"
    sample.write_bytes(payload)

    assert _getSha1hexDigest(str(sample), isfile=True) == hashlib.sha1(payload).hexdigest()
    assert _getSha1hexDigest(sample, isfile=True) == hashlib.sha1(payload).hexdigest()
    assert _getSha1hexDigest(str(tmp_path / "does_not_exist.py"), isfile=True) is None


def test_app_flag_list_contains_separate_vmware_steam_oculus_entries():
    """Missing commas must not concatenate VMware, Steam, and Oculus into one entry."""
    assert "VMware" in APP_FLAG_LIST
    assert "Steam" in APP_FLAG_LIST
    assert "Oculus" in APP_FLAG_LIST
    assert "VMwareSteamOculus" not in APP_FLAG_LIST
