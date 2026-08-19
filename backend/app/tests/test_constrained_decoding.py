from app.services.constrained_decoding import sanitize_resource_name, validate_resource_name


def test_validate_resource_name_accepts_valid_name():
    ok, bad_index = validate_resource_name("my-bucket-123")
    assert ok
    assert bad_index is None


def test_validate_resource_name_rejects_uppercase():
    ok, bad_index = validate_resource_name("My-Bucket")
    assert not ok
    assert bad_index == 0


def test_validate_resource_name_rejects_leading_hyphen():
    ok, bad_index = validate_resource_name("-bucket")
    assert not ok
    assert bad_index == 0


def test_validate_resource_name_rejects_trailing_hyphen():
    ok, _bad_index = validate_resource_name("bucket-")
    assert not ok


def test_validate_resource_name_rejects_too_short():
    ok, bad_index = validate_resource_name("ab")
    assert not ok
    assert bad_index == 0


def test_validate_resource_name_rejects_too_long():
    ok, _ = validate_resource_name("a" * 64)
    assert not ok


def test_sanitize_resource_name_lowercases_and_strips_invalid_chars():
    slug = sanitize_resource_name("My Team!! With Spaces")
    ok, bad_index = validate_resource_name(slug)
    assert ok, f"{slug!r} invalid at {bad_index}"
    assert slug == slug.lower()


def test_sanitize_resource_name_pads_short_names():
    slug = sanitize_resource_name("ab")
    assert len(slug) >= 3
    ok, _ = validate_resource_name(slug)
    assert ok


def test_sanitize_resource_name_collapses_repeated_separators():
    slug = sanitize_resource_name("a---b___c")
    assert "--" not in slug
