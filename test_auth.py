from unittest import mock

import pytest
import requests

import auth
import controller

REJECTED = """
    const isLoggedIn = false;
    const errorMessage = '아이디 또는 비밀번호가 일치하지 않습니다.<br>다시 확인해 주세요.';
"""
REJECTED_WITHOUT_REASON = """
    const isLoggedIn = false;
    const errorMessage = '';
"""
ACCEPTED = """
    const isLoggedIn = true;
"""


def _controller_with_login_response(monkeypatch, html):
    res = requests.Response()
    res.status_code = 200
    res.encoding = "utf-8"
    res.url = "https://www.dhlottery.co.kr/login/securityLoginCheck.do"
    res._content = html.encode("utf-8")

    client = mock.Mock()
    client.session = requests.Session()
    client.post.return_value = res
    monkeypatch.setattr(auth.HttpClientSingleton, "get_instance", lambda: client)
    monkeypatch.setattr(auth.AuthController, "_get_rsa_key", lambda self: ("c" * 256, "10001"))
    monkeypatch.setattr(auth.AuthController, "_rsa_encrypt", lambda self, text, modulus, exponent: "enc")
    return client


def test_rejected_login_raises_site_reason_without_retrying(monkeypatch):
    client = _controller_with_login_response(monkeypatch, REJECTED)

    with pytest.raises(auth.LoginError, match="일치하지 않습니다. 다시 확인해 주세요."):
        auth.AuthController().login("user", "pw")

    assert client.post.call_count == 1  # 재시도하면 계정이 잠길 수 있다


def test_rejected_login_without_reason_raises(monkeypatch):
    _controller_with_login_response(monkeypatch, REJECTED_WITHOUT_REASON)

    with pytest.raises(auth.LoginError, match="securityLoginCheck.do"):
        auth.AuthController().login("user", "pw")


def test_accepted_login_passes(monkeypatch):
    client = _controller_with_login_response(monkeypatch, ACCEPTED)

    auth.AuthController().login("user", "pw")

    assert client.post.call_count == 1


def test_buy_stops_and_notifies_when_login_is_rejected(monkeypatch):
    _controller_with_login_response(monkeypatch, REJECTED)
    monkeypatch.setattr(controller, "load_dotenv", lambda override: None)
    for key, value in {
        "USERNAME": "user", "PASSWORD": "pw", "COUNT": "1",
        "TELEGRAM_BOT_TOKEN": "123:abc", "TELEGRAM_CHAT_ID": "999",
    }.items():
        monkeypatch.setenv(key, value)

    with mock.patch("notification.requests.post") as telegram, \
            mock.patch("controller.buy_lotto645") as buy_lotto, \
            pytest.raises(auth.LoginError):
        controller.buy()

    buy_lotto.assert_not_called()
    telegram.assert_called_once()
    assert "일치하지 않습니다" in telegram.call_args.kwargs["json"]["text"]
