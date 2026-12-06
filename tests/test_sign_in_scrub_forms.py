"""The operator's own views mask every form of what signs someone in, and keep passwords as written.

The Guide says Phoenix hides Phoenix access keys, access tokens, sign-in headers, API keys and
private keys before it saves the Conversation Log's copy or shows an approval's arguments. The
text scrub, the Conversation Log's operator copy and the approval structure must agree on each form.
"""

from __future__ import annotations

import pytest

from custom_components.phoenix_mcp.conversation_log import sanitized
from custom_components.phoenix_mcp.redaction import is_sign_in_key, scrub_sign_in_credentials, scrub_sign_in_structure

VALUE = "abc123def456ghi789"
FORMS = {
    "access token in a URL": f"GET /api?access_token={VALUE} HTTP/1.1",
    "access token in JSON": f'{{"access_token": "{VALUE}"}}',
    "refresh token": f"refresh_token: {VALUE}",
    "Authorization with a Token scheme": f"Authorization: Token {VALUE}",
    "Authorization with an ApiKey scheme": f"authorization: ApiKey {VALUE}",
    "API key header": f"X-API-Key: {VALUE}",
    "cookie header": f"Cookie: ha-auth={VALUE}",
    "header logged as a pair": f"[('Cookie', 'session={VALUE}')]",
    "key in keyword arguments": f"client(api_key='{VALUE}')",
}
SERVICE_SECRETS = {
    "Telegram bot URL": ("https://api.telegram.org/bot123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw/sendMessage",
                         "AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw"),
    "Slack token": ("xoxb-123456789012-abcdefghijkl", "xoxb-123456789012-abcdefghijkl"),
    "Slack hook URL": ("https://hooks.slack.com/services/T000/B000/XXXXXXXXXXXXXXXX", "XXXXXXXXXXXXXXXX"),
    "payment provider key": ("key sk_live_51Habcdefghijklmnop", "sk_live_51Habcdefghijklmnop"),
}
KEPT = {
    "password": "wifi:\n  password: hunter2hunter2\n",
    "lock code": '{"service": "lock.unlock", "code": "1234"}',
    "other query parameters": "https://example.invalid/hook?room=kitchen&level=3",
    "a word that ends like a token": "tokens used: 120",
}


@pytest.mark.parametrize("text", FORMS.values(), ids=FORMS.keys())
def test_the_scrub_hides_what_signs_someone_in(text):
    assert VALUE not in scrub_sign_in_credentials(text)


@pytest.mark.parametrize("text", FORMS.values(), ids=FORMS.keys())
def test_the_conversation_log_copy_hides_what_signs_someone_in(text):
    assert VALUE not in str(sanitized({"text": text}, max_bytes=100_000, operator=True))


@pytest.mark.parametrize(("text", "secret"), SERVICE_SECRETS.values(), ids=SERVICE_SECRETS.keys())
def test_the_scrub_hides_service_tokens(text, secret):
    assert secret not in scrub_sign_in_credentials(text)
    assert secret not in str(sanitized({"text": text}, max_bytes=100_000, operator=True))


@pytest.mark.parametrize("text", KEPT.values(), ids=KEPT.keys())
def test_the_operator_copy_keeps_what_signs_no_one_in(text):
    assert scrub_sign_in_credentials(text) == text
    assert sanitized({"text": text}, max_bytes=100_000, operator=True) == {"text": text}


def test_only_the_query_parameter_that_signs_in_is_hidden():
    shown = scrub_sign_in_credentials(f"https://h/cb?state=s1&access_token={VALUE}&room=kitchen")
    assert VALUE not in shown and "state=s1" in shown and "room=kitchen" in shown


def test_an_approvals_arguments_hide_what_signs_someone_in():
    shown = scrub_sign_in_structure({"headers": {"Authorization": f"Token {VALUE}", "X-Api-Key": VALUE},
                                     "url": f"https://h/?access_token={VALUE}", "password": "hunter2"})
    assert VALUE not in str(shown)
    assert shown["password"] == "hunter2"


def test_the_structure_and_the_conversation_log_copy_agree_on_keyed_values():
    value = {"access_token": VALUE, "headers": {"cookie": f"ha-auth={VALUE}"}, "refresh_token": VALUE,
             "input_tokens": 12, "token": "", "password": "hunter2"}
    logged = sanitized(value, max_bytes=100_000, operator=True)
    assert scrub_sign_in_structure(value) == logged
    assert logged["input_tokens"] == 12 and logged["token"] == "" and logged["password"] == "hunter2"


@pytest.mark.parametrize("key", ["Authorization", "proxy-authorization", "Set-Cookie", "x-auth-token", "id_token",
                                 "apiKey", "X-API-Key", "client_secret", "aws_secret_access_key", "ssh private key"])
def test_sign_in_key_names(key):
    assert is_sign_in_key(key)


@pytest.mark.parametrize("key", ["password", "pin", "code", "input_tokens", "token_count", "access_key_name", "secret"])
def test_names_that_sign_no_one_in(key):
    assert not is_sign_in_key(key)
