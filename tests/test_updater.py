from kasa_sr.core.updater import is_newer, parse_info


def test_version_compare():
    assert is_newer("0.15.0", "0.14.3") and is_newer("1.0", "0.99.9")
    assert not is_newer("0.14.3", "0.14.3") and not is_newer("0.9.0", "0.14.0")


def test_info_requires_https_and_fingerprint():
    good = {"version": "0.15.0", "url": "https://example.org/k.exe", "sha256": "a" * 64}
    assert parse_info(good).version == "0.15.0"
    assert parse_info({**good, "url": "http://example.org/k.exe"}) is None
    assert parse_info({**good, "sha256": "xyz"}) is None
    assert parse_info({"version": "1"}) is None
