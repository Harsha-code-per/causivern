"""Credential masking at the model boundary: keys, values and bounded work."""

from datetime import UTC, datetime, timedelta

import pytest
from causivern_agent.redaction import redact

# A bare PEM header with no key material. Built from parts so the test source
# holds no complete header literal for secret scanners to flag as a key.
PEM_HEADER = "-----BEGIN " + "RSA PRIVATE KEY-----"


@pytest.mark.parametrize(
    "content, secret",
    [
        ("AWS secret access key: synthetic-aws-value", "synthetic-aws-value"),
        ("postgres://user:synthetic-db-value@host/db", "synthetic-db-value"),
        ("mongodb+srv://user:synthetic-db-value@host/db", "synthetic-db-value"),
        ("db_password=Sup3rSecretValue", "Sup3rSecretValue"),
        ("client_secret: abcdef-123456-xyz", "abcdef-123456-xyz"),
        ('{"access_token": "tok_live_abcdef123456"}', "tok_live_abcdef123456"),
        ('{"x-db-password":"hunter2-long-value"}', "hunter2-long-value"),
        ("apikey='k-9988776655aa'", "k-9988776655aa"),
        ('{"password": 4815162342}', "4815162342"),
    ],
)
def test_credential_keys_and_values_are_masked(content: str, secret: str) -> None:
    text = redact(content)
    assert secret not in text
    assert "[REDACTED]" in text


def test_long_secret_value_is_masked_completely() -> None:
    secret = "S" * 2000 + "TAIL-MARKER"
    text = redact(f'{{"password":"{secret}"}}')
    assert "TAIL-MARKER" not in text
    assert "SSSS" not in text


def test_long_unquoted_value_is_masked_completely() -> None:
    text = redact("token=" + "T" * 1500 + " next")
    assert "TTTT" not in text
    assert "next" in text


def test_non_secret_keys_are_left_alone() -> None:
    assert (
        redact('{"status": "ok", "tokenizer": "bpe"}')
        == '{"status": "ok", "tokenizer": "bpe"}'
    )


def test_unterminated_private_key_is_masked_to_the_end() -> None:
    text = redact("header\n" + PEM_HEADER + "\nMIIE-body-line\nmore")
    assert "MIIE-body-line" not in text
    assert "more" not in text


def test_crafted_key_blocks_stay_fast() -> None:
    body = (PEM_HEADER + "\n") * 3000
    started = datetime.now(UTC)
    redact(body)
    assert datetime.now(UTC) - started < timedelta(seconds=5)


def test_repeated_secret_words_stay_fast() -> None:
    body = "password" * 5000 + "=" + "x" * 10
    started = datetime.now(UTC)
    redact(body)
    assert datetime.now(UTC) - started < timedelta(seconds=5)


def test_json_redaction_preserves_structure_for_padded_unicode_and_nested_keys() -> (
    None
):
    import json

    raw = json.dumps(
        {
            "x" * 100 + "_password": "padded-secret-value",
            "nested_cred": {
                "café_password": {"inner": "unicode-nested-secret"},
                'a"_token': ["arr-secret-1", "arr-secret-2"],
            },
            "depends_on": ["svc-b"],
        },
        ensure_ascii=False,
    )
    scrubbed = redact(raw)
    parsed = json.loads(scrubbed)
    assert parsed["x" * 100 + "_password"] == "[REDACTED]"
    assert parsed["nested_cred"]["café_password"] == "[REDACTED]"
    assert parsed["nested_cred"]['a"_token'] == "[REDACTED]"
    assert parsed["depends_on"] == ["svc-b"]
    for leaked in (
        "padded-secret-value",
        "unicode-nested-secret",
        "arr-secret-1",
        "arr-secret-2",
    ):
        assert leaked not in scrubbed


def test_embedded_padded_json_key_does_not_corrupt_quotes() -> None:
    key = "x" * 100 + "_password"
    raw = f'payload={{"{key}":"inline-secret","depends_on":["svc-b"]}}'
    scrubbed = redact(raw)
    assert "inline-secret" not in scrubbed
    assert f'"{key}":"[REDACTED]"' in scrubbed
    assert '"depends_on":["svc-b"]' in scrubbed


def test_json_keys_duplicate_values_and_precise_numbers():
    import json
    from decimal import Decimal

    assert "person@example.com" not in redact('{"person@example.com":"ok"}')
    assert "1234567890" not in redact('{"code":1234567890}', ("1234567890",))
    assert "abcdefghi" not in redact('{"message":"Bearer abcdefghi","message":"ok"}')
    raw = '{"amount":9007199254740993.1,"large":1e400,"password":{"secret":"hidden"}}'
    result = json.loads(redact(raw), parse_float=Decimal)
    assert result["amount"] == Decimal("9007199254740993.1")
    assert result["large"] == Decimal("1e400")
    assert result["password"] == "[REDACTED]"
