from __future__ import annotations

import json

from cryptography.fernet import Fernet

from app.core import secret_store
from app.core.secret_store import _derive_key, decrypt_str, encrypt_str, needs_reencryption


def test_roundtrip_with_current_key() -> None:
    enc = encrypt_str("hello")
    assert enc.startswith("gAAAAA") and decrypt_str(enc) == "hello"
    assert not needs_reencryption(enc)


def test_legacy_default_key_still_decrypts_and_is_flagged_for_reencryption() -> None:
    legacy = Fernet(_derive_key("change-me-in-production-videoitk-secret-key")).encrypt(b"old-token").decode()
    assert decrypt_str(legacy) == "old-token"
    assert needs_reencryption(legacy)


def test_unknown_key_returns_empty_instead_of_ciphertext() -> None:
    foreign = Fernet(Fernet.generate_key()).encrypt(b"secret").decode()
    assert decrypt_str(foreign) == ""


def test_plaintext_legacy_value_passes_through() -> None:
    assert decrypt_str("eyJplain.jwt.value") == "eyJplain.jwt.value"
    assert needs_reencryption("eyJplain.jwt.value")


def test_secret_files_are_reencrypted(tmp_path, monkeypatch) -> None:
    path = secret_store._shared_yt_token_path()
    legacy = Fernet(_derive_key("change-this-secret-in-production")).encrypt(json.dumps({"token": "t"}).encode()).decode()
    path.write_text(legacy)
    assert secret_store.reencrypt_secret_files() >= 1
    assert not needs_reencryption(path.read_text())
    assert secret_store.get_shared_youtube_token() == {"token": "t"}
    path.unlink()


def test_lms_tokens_reencrypted_at_startup(client, make_user) -> None:
    from sqlalchemy import text

    from app.core.database import _reencrypt_user_lms_tokens, engine

    hdr = make_user()
    legacy = Fernet(_derive_key("super-secret-random-key-change-me")).encrypt(b"lms-tok").decode()
    with engine.begin() as conn:
        conn.execute(text("UPDATE users SET lms_token_encrypted=:v WHERE email=:e"), {"v": legacy, "e": hdr["X-Test-Email"]})
    _reencrypt_user_lms_tokens()
    with engine.begin() as conn:
        val = conn.execute(text("SELECT lms_token_encrypted FROM users WHERE email=:e"), {"e": hdr["X-Test-Email"]}).scalar()
    assert not needs_reencryption(val) and decrypt_str(val) == "lms-tok"
