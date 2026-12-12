import logging

import pytest

from app.security import crypto, passwords, ratelimit, redact, session
from app.services import metadata as md


def test_token_cipher_roundtrip_and_wrong_key():
    c = crypto.TokenCipher(crypto.generate_key())
    enc = c.encrypt("refresh-token-123")
    assert "refresh-token-123" not in enc
    assert c.decrypt(enc) == "refresh-token-123"
    with pytest.raises(ValueError):
        crypto.TokenCipher(crypto.generate_key()).decrypt(enc)
    with pytest.raises(ValueError):
        crypto.TokenCipher("")


def test_password_hash_verify():
    h = passwords.hash_password("correct horse")
    assert passwords.verify_password("correct horse", h)
    assert not passwords.verify_password("wrong", h)
    assert not passwords.verify_password("x", "garbage")


def test_session_roundtrip_and_tamper():
    tok = session.make_session("s" * 32, 7)
    assert session.read_session("s" * 32, tok) == 7
    assert session.read_session("other" * 8, tok) is None
    assert session.read_session("s" * 32, tok + "x") is None
    assert session.read_session("s" * 32, None) is None


def test_oauth_state_is_bound_to_user_and_purpose():
    st = session.make_oauth_state("k" * 32, 3)
    assert session.read_oauth_state("k" * 32, st) == 3
    # a session token must not be accepted as an oauth state
    assert session.read_oauth_state("k" * 32, session.make_session("k" * 32, 3)) is None


def test_csrf():
    assert session.csrf_ok("GET", None, None)
    assert not session.csrf_ok("POST", "abc", None)
    assert not session.csrf_ok("POST", None, "abc")
    assert not session.csrf_ok("POST", "abc", "abd")
    assert session.csrf_ok("POST", "abc", "abc")


def test_rate_limiter():
    t = [0.0]
    rl = ratelimit.RateLimiter(2, 10, clock=lambda: t[0])
    assert rl.allow("ip") and rl.allow("ip")
    assert not rl.allow("ip")
    assert rl.allow("other")
    t[0] = 11
    assert rl.allow("ip")


def test_redaction():
    out = redact.redact("Authorization: Bearer abc.def.ghi and key=AIzaSyA1234567890123456789012 refresh_token=r-1 ok")
    assert "abc.def.ghi" not in out and "AIza" not in out and "r-1" not in out
    assert "ok" in out
    assert "secret-value" not in redact.redact('{"client_secret": "secret-value"}')
    assert "ya29" not in redact.redact("token ya29.a0Af_xyz")


def test_json_log_redacts(capsys):
    h = logging.StreamHandler()
    h.setFormatter(redact.JsonFormatter())
    rec = logging.LogRecord("t", logging.INFO, "f", 1, "api_key=SECRET123 done", None, None)
    assert "SECRET123" not in h.format(rec)


def test_metadata_uses_only_matching_keywords():
    d = md.generate("Robot arm demo", "Amazing robotics lab tour", "Lab Channel", "vid123",
                    "Science & Engineering", ["robotics", "physics", "space"])
    assert d.hashtags == ["#robotics"]
    assert d.tags == ["robotics"]
    assert "https://www.youtube.com/watch?v=vid123" in d.description
    assert "Lab Channel" in d.description
    assert "#physics" not in d.description


def test_metadata_falls_back_to_niche_and_adds_cc_line():
    d = md.generate(None, "Something unrelated", "Chan", "v1", "History", ["rome"], license_value="creativeCommon")
    assert d.hashtags == ["#History"]
    assert "Creative Commons" in d.description
    assert d.title == "Something unrelated"


def test_metadata_limits():
    d = md.generate("x" * 300, "s", "c", "v", "n", [])
    assert len(d.title) <= md.MAX_TITLE
    assert md.validate_for_upload("", "d", [], "public")
    assert md.validate_for_upload("t", "d", [], "secret")
    assert md.validate_for_upload("t<", "d", [], "public")
    assert md.validate_for_upload("t", "d", ["a" * 100] * 6, "public")
    assert not md.validate_for_upload("t", "d", ["a"], "unlisted")
