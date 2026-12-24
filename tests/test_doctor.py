"""toby doctor: each check, with the PC and Groq faked."""

import datetime as dt
from types import SimpleNamespace as NS

import groq
import httpx
import pytest

from toby import config, doctor


def test_python_and_packages(cfg):
    assert doctor.check_python(cfg).status in ("ok", "warn")
    assert doctor.check_packages(cfg).status == "ok"


def test_missing_package(cfg, monkeypatch):
    monkeypatch.setattr(doctor, "PACKAGES", ("rich", "surely-not-installed-pkg"))
    r = doctor.check_packages(cfg)
    assert r.status == "fail" and "surely-not-installed-pkg" in r.detail and "pip install" in r.fix


def test_damaged_config(cfg):
    config.ensure_home()
    config.CONFIG_FILE.write_text("{oops", "utf-8")
    r = doctor.check_home(cfg)
    assert r.status == "fail" and "damaged" in r.detail


class FakeModels:
    def __init__(self, ids=(), error=None):
        self.ids, self.error = ids, error

    def __call__(self, **kw):
        return NS(models=NS(list=self.list))

    def list(self):
        if self.error:
            raise self.error
        return NS(data=[NS(id=i) for i in self.ids])


def status_error(cls, code):
    req = httpx.Request("GET", "https://api.groq.com/x")
    return cls("err", response=httpx.Response(code, request=req), body=None)


@pytest.mark.parametrize("fake, status, words", [
    (FakeModels(("openai/gpt-oss-120b", "whisper-large-v3-turbo")), "ok", "connected"),
    (FakeModels(("whisper-large-v3-turbo",)), "fail", "isn't available"),
    (FakeModels(("openai/gpt-oss-120b",)), "warn", "speech model"),
    (FakeModels(error=status_error(groq.AuthenticationError, 401)), "fail", "rejected"),
    (FakeModels(error=groq.APIConnectionError(request=httpx.Request("GET", "https://x"))), "warn", "offline"),
])
def test_ai_check(cfg, monkeypatch, fake, status, words):
    monkeypatch.setattr(groq, "Groq", fake)
    r = doctor.check_ai(cfg)
    assert r.status == status and words in r.detail


def test_ai_check_without_key(cfg, monkeypatch):
    cfg["groq_api_key"] = ""
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    r = doctor.check_ai(cfg)
    assert r.status == "warn" and "toby setup" in r.fix


def test_usage_warns_near_budget(cfg):
    cfg["daily_token_budget"] = 1000
    config.add_usage(900)
    assert doctor.check_usage(cfg).status == "warn"


def test_natural_voice(cfg, monkeypatch):
    monkeypatch.setattr(doctor.kokoro, "available", lambda: True)
    assert "downloads at the next start" in doctor.check_voice(cfg).detail
    monkeypatch.setattr(doctor.kokoro, "downloaded", lambda: True)
    assert doctor.check_voice(cfg).detail == "natural voice (Kokoro)"


def test_a_missing_natural_voice_is_not_healthy(cfg, monkeypatch):
    monkeypatch.setattr(doctor.kokoro, "available", lambda: False)
    r = doctor.check_voice(cfg)
    assert r.status == "warn" and "isn't installed" in r.detail and "pip install -e ." in r.fix


def test_voice_and_mic_off(cfg):
    cfg["voice"] = False
    cfg["voice_input"] = False
    assert doctor.check_voice(cfg).status == "off"
    assert doctor.check_microphone(cfg).status == "off"


def test_mic_blocked_by_privacy(cfg, monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "sounddevice", NS(query_devices=lambda kind: {"name": "USB Mic"}))
    monkeypatch.setattr(doctor, "mic_privacy_denied", lambda: True)
    r = doctor.check_microphone(cfg)
    assert r.status == "fail" and "Privacy" in r.fix
    monkeypatch.setattr(doctor, "mic_privacy_denied", lambda: False)
    assert doctor.check_microphone(cfg).detail == "USB Mic"


def test_recent_errors(tmp_path):
    log = tmp_path / "toby.log"
    now = dt.datetime.now()
    old = now - dt.timedelta(days=2)
    log.write_text(
        f"{old:%Y-%m-%d %H:%M:%S},1 ERROR MainThread old problem\n"
        f"{now:%Y-%m-%d %H:%M:%S},2 INFO MainThread fine\n"
        f"{now:%Y-%m-%d %H:%M:%S},3 ERROR MainThread new problem\n"
        "garbage line\n", "utf-8")
    errors = doctor.recent_errors(log)
    assert len(errors) == 1 and "new problem" in errors[0]


def test_running_and_autostart(cfg):
    assert doctor.check_running(cfg).status == "off"


def test_a_crashing_check_does_not_stop_the_rest(cfg, monkeypatch):
    def boom(cfg):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(doctor, "CHECKS", [("Broken", boom), ("Python", doctor.check_python)])
    results = doctor.run_checks(cfg)
    assert results[0][1].status == "fail" and "kaboom" in results[0][1].detail
    assert results[1][0] == "Python"


def test_doctor_exit_code(cfg, monkeypatch):
    monkeypatch.setattr(doctor, "CHECKS", [("A", lambda c: doctor.Result("ok", "fine"))])
    assert doctor.run(cfg) == 0
    monkeypatch.setattr(doctor, "CHECKS", [("A", lambda c: doctor.Result("fail", "bad", "fix it"))])
    assert doctor.run(cfg) == 1
