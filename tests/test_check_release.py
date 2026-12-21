"""Offline tests for check_release.py.

All HTTP access is mocked with unittest.mock (no test touches the network),
state files live in pytest's tmp_path, and the clock is frozen so the tests
never depend on the weekday they happen to run on.
"""

import sys
from datetime import date, datetime
from pathlib import Path
from unittest import mock

import pytest
import requests

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import check_release  # noqa: E402


# ---------------------------------------------------------------------------
# Helpers and fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    """Ensure ambient environment variables cannot influence the tests."""
    for var in ("DRY_RUN", "ALWAYS_NOTIFY"):
        monkeypatch.delenv(var, raising=False)


def _freeze_now(monkeypatch, now):
    """Freeze check_release's clock: datetime.utcnow() returns `now`.

    strptime is delegated to the real datetime class so date parsing keeps
    working exactly as in production.
    """
    fake = mock.MagicMock()
    fake.utcnow.return_value = now
    fake.strptime.side_effect = datetime.strptime
    monkeypatch.setattr(check_release, "datetime", fake)


def _fake_response(text):
    response = mock.MagicMock()
    response.text = text
    response.content = text.encode("utf-8")
    return response


def _state_files(monkeypatch, tmp_path):
    """Point the state files at tmp_path and return (last_file, check_file)."""
    last_file = tmp_path / "last_release_date.txt"
    check_file = tmp_path / "latest_check_date.txt"
    monkeypatch.setattr(check_release, "LAST_DATE_FILE", str(last_file))
    monkeypatch.setattr(check_release, "LATEST_CHECK_DATE_FILE", str(check_file))
    return last_file, check_file


def _mock_sends(monkeypatch):
    """Replace both notification senders with mocks and return them."""
    telegram = mock.MagicMock(return_value=True)
    email = mock.MagicMock()
    monkeypatch.setattr(check_release, "send_telegram_message", telegram)
    monkeypatch.setattr(check_release, "send_email_notification", email)
    return telegram, email


# HTML samples ----------------------------------------------------------------

HOMEPAGE_HTML = """<html><body>
  <h1>SwissPedDose</h1>
  <p>The latest Release 2026-05-12 is available.</p>
</body></html>"""

# Markup between "Release" and the date defeats the plain regex (strategy A),
# but the XPath strategy (B) still finds it inside the footer.
FOOTER_HTML = """<html><body>
  <div data-flux-footer>
    <span>Impressum</span>
    <p>Release <span class="date">2026-05-12</span></p>
  </div>
</body></html>"""

CHANGELOG_HTML = """<html><body>
  <article><h3>Version 2.1</h3><p>Veröffentlichung 05-12-2026: bugfixes.</p></article>
  <article><h3>Version 2.0</h3><p>Veroffentlichung 01-06-2026: rewrite.</p></article>
</body></html>"""

NO_DATE_HTML = "<html><body><p>Welcome to SwissPedDose.</p></body></html>"


# ---------------------------------------------------------------------------
# Parsing strategies
# ---------------------------------------------------------------------------

def test_parse_release_from_homepage_regex():
    response = _fake_response(HOMEPAGE_HTML)
    assert check_release._parse_release_from_homepage(response) == date(2026, 5, 12)


def test_parse_release_from_homepage_no_match():
    response = _fake_response(NO_DATE_HTML)
    assert check_release._parse_release_from_homepage(response) is None


def test_parse_release_from_footer_xpath():
    response = _fake_response(FOOTER_HTML)
    assert check_release._parse_release_from_footer_xpath(response) == date(2026, 5, 12)


def test_parse_release_from_footer_xpath_no_match():
    # HOMEPAGE_HTML has no data-flux-footer element.
    response = _fake_response(HOMEPAGE_HTML)
    assert check_release._parse_release_from_footer_xpath(response) is None


def test_parse_release_from_changelog_picks_most_recent():
    session = mock.MagicMock()
    session.get.return_value = _fake_response(CHANGELOG_HTML)
    result = check_release._parse_release_from_changelog(session, "https://db.swisspeddose.ch")
    assert result == date(2026, 12, 5)


def test_parse_release_from_changelog_no_entries():
    session = mock.MagicMock()
    session.get.return_value = _fake_response(NO_DATE_HTML)
    result = check_release._parse_release_from_changelog(session, "https://db.swisspeddose.ch")
    assert result is None


# ---------------------------------------------------------------------------
# fetch_release_date: strategy fallback and error handling (HTTP mocked)
# ---------------------------------------------------------------------------

def test_fetch_release_date_uses_homepage_regex_first(monkeypatch):
    session = mock.MagicMock()
    session.get.return_value = _fake_response(HOMEPAGE_HTML)
    monkeypatch.setattr(check_release, "_make_session", lambda: session)

    result, error = check_release.fetch_release_date("https://db.swisspeddose.ch")

    assert result == date(2026, 5, 12)
    assert error is None
    # Only the homepage was fetched; no fallback needed.
    assert session.get.call_count == 1


def test_fetch_release_date_falls_back_to_footer_xpath(monkeypatch):
    # FOOTER_HTML defeats the plain regex but is found by the XPath strategy.
    session = mock.MagicMock()
    session.get.return_value = _fake_response(FOOTER_HTML)
    monkeypatch.setattr(check_release, "_make_session", lambda: session)

    result, error = check_release.fetch_release_date("https://db.swisspeddose.ch")

    assert result == date(2026, 5, 12)
    assert error is None
    # The changelog page must not have been fetched.
    assert session.get.call_count == 1


def test_fetch_release_date_falls_back_to_changelog(monkeypatch):
    homepage = _fake_response(NO_DATE_HTML)
    changelog = _fake_response(CHANGELOG_HTML)

    def fake_get(url, **kwargs):
        if url.endswith("/de/changelog"):
            return changelog
        return homepage

    session = mock.MagicMock()
    session.get.side_effect = fake_get
    monkeypatch.setattr(check_release, "_make_session", lambda: session)

    result, error = check_release.fetch_release_date("https://db.swisspeddose.ch")

    assert result == date(2026, 12, 5)
    assert error is None
    # Homepage first, then the changelog fallback.
    assert session.get.call_count == 2


def test_fetch_release_date_all_strategies_fail(monkeypatch):
    homepage = _fake_response(NO_DATE_HTML)
    changelog = _fake_response("<html><body>no entries yet</body></html>")

    def fake_get(url, **kwargs):
        if url.endswith("/de/changelog"):
            return changelog
        return homepage

    session = mock.MagicMock()
    session.get.side_effect = fake_get
    monkeypatch.setattr(check_release, "_make_session", lambda: session)

    result, error = check_release.fetch_release_date("https://db.swisspeddose.ch")

    assert result is None
    assert "All parsing strategies failed" in error


def test_fetch_release_date_network_error(monkeypatch):
    session = mock.MagicMock()
    session.get.side_effect = requests.exceptions.ConnectionError("connection refused")
    monkeypatch.setattr(check_release, "_make_session", lambda: session)

    result, error = check_release.fetch_release_date("https://db.swisspeddose.ch")

    assert result is None
    assert "connection refused" in error


# ---------------------------------------------------------------------------
# main(): notification and state-file behaviour (dates frozen, sends mocked)
# ---------------------------------------------------------------------------

def test_main_new_release_notifies_and_saves(tmp_path, monkeypatch):
    last_file, check_file = _state_files(monkeypatch, tmp_path)
    release_date = date(2026, 5, 12)
    monkeypatch.setattr(check_release, "fetch_release_date", lambda url: (release_date, None))
    telegram, email = _mock_sends(monkeypatch)
    _freeze_now(monkeypatch, datetime(2026, 12, 9, 9, 0))  # Wednesday

    check_release.main()

    telegram.assert_called_once()
    assert "New SwissPedose release published on 2026-05-12" in telegram.call_args[0][2]
    email.assert_called_once()
    assert email.call_args[0][0] == "New SwissPedose Release"
    assert last_file.read_text() == "2026-05-12"
    assert check_file.read_text() == "2026-12-09"


def test_main_same_release_on_non_monday_is_silent(tmp_path, monkeypatch):
    last_file, check_file = _state_files(monkeypatch, tmp_path)
    last_file.write_text("2026-05-12")
    release_date = date(2026, 5, 12)
    monkeypatch.setattr(check_release, "fetch_release_date", lambda url: (release_date, None))
    telegram, email = _mock_sends(monkeypatch)
    _freeze_now(monkeypatch, datetime(2026, 12, 9, 9, 0))  # Wednesday

    check_release.main()

    telegram.assert_not_called()
    email.assert_not_called()
    assert last_file.read_text() == "2026-05-12"
    # The check-date file is still refreshed to keep the repo active.
    assert check_file.read_text() == "2026-12-09"


def test_main_same_release_on_monday_sends_weekly_status(tmp_path, monkeypatch):
    last_file, _ = _state_files(monkeypatch, tmp_path)
    last_file.write_text("2026-05-12")
    release_date = date(2026, 5, 12)
    monkeypatch.setattr(check_release, "fetch_release_date", lambda url: (release_date, None))
    telegram, email = _mock_sends(monkeypatch)
    _freeze_now(monkeypatch, datetime(2026, 12, 7, 9, 0))  # Monday

    check_release.main()

    telegram.assert_called_once()
    assert "No new SwissPedose release" in telegram.call_args[0][2]
    email.assert_called_once()
    assert email.call_args[0][0] == "SwissPedose Release Status"


def test_main_always_notify_sends_status_on_non_monday(tmp_path, monkeypatch):
    last_file, _ = _state_files(monkeypatch, tmp_path)
    last_file.write_text("2026-05-12")
    release_date = date(2026, 5, 12)
    monkeypatch.setattr(check_release, "fetch_release_date", lambda url: (release_date, None))
    telegram, email = _mock_sends(monkeypatch)
    monkeypatch.setenv("ALWAYS_NOTIFY", "true")
    _freeze_now(monkeypatch, datetime(2026, 12, 9, 9, 0))  # Wednesday

    check_release.main()

    telegram.assert_called_once()
    assert "No new SwissPedose release" in telegram.call_args[0][2]
    email.assert_called_once()
    assert email.call_args[0][0] == "SwissPedose Release Status"


def test_main_fetch_failure_sends_warning(tmp_path, monkeypatch):
    last_file, check_file = _state_files(monkeypatch, tmp_path)
    monkeypatch.setattr(
        check_release, "fetch_release_date", lambda url: (None, "site unreachable")
    )
    telegram, email = _mock_sends(monkeypatch)
    _freeze_now(monkeypatch, datetime(2026, 12, 9, 9, 0))

    check_release.main()

    telegram.assert_called_once()
    warning_text = telegram.call_args[0][2]
    assert "Could not fetch release date" in warning_text
    assert "site unreachable" in warning_text
    email.assert_called_once()
    assert email.call_args[0][0] == "SwissPedDose Bot Warning"
    # Nothing is recorded when the fetch fails.
    assert not last_file.exists()
    assert not check_file.exists()


# ---------------------------------------------------------------------------
# Dry-run mode
# ---------------------------------------------------------------------------

def test_is_dry_run_env_var_case_insensitive(monkeypatch):
    monkeypatch.setenv("DRY_RUN", "TRUE")
    assert check_release._is_dry_run() is True
    monkeypatch.setenv("DRY_RUN", "True")
    assert check_release._is_dry_run() is True
    monkeypatch.setenv("DRY_RUN", "false")
    assert check_release._is_dry_run() is False


def test_is_dry_run_command_line_flag(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["check_release.py"])
    assert check_release._is_dry_run() is False
    monkeypatch.setattr(sys, "argv", ["check_release.py", "--dry-run"])
    assert check_release._is_dry_run() is True


def test_dry_run_sends_nothing_and_writes_no_files(tmp_path, monkeypatch, capsys):
    last_file, check_file = _state_files(monkeypatch, tmp_path)
    monkeypatch.setenv("DRY_RUN", "true")
    # Credentials are set so that a non-dry-run would really try to send.
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "chat-id")
    monkeypatch.setenv("EMAIL_FROM", "from@example.com")
    monkeypatch.setenv("EMAIL_USER", "user")
    monkeypatch.setenv("EMAIL_TO", "to@example.com")
    monkeypatch.setenv("EMAIL_PASS", "secret")

    # Block any network access at the lowest level: if dry-run leaked, these
    # mocks would record the attempt (and no real server is ever contacted).
    fake_requests = mock.MagicMock()
    monkeypatch.setattr(check_release, "requests", fake_requests)
    fake_smtplib = mock.MagicMock()
    monkeypatch.setattr(check_release, "smtplib", fake_smtplib)

    release_date = date(2026, 5, 12)
    monkeypatch.setattr(check_release, "fetch_release_date", lambda url: (release_date, None))
    _freeze_now(monkeypatch, datetime(2026, 12, 9, 9, 0))  # Wednesday

    check_release.main()

    out = capsys.readouterr().out
    assert "[DRY RUN] Would send Telegram: New SwissPedose release published on 2026-05-12!" in out
    assert "[DRY RUN] Would send email 'New SwissPedose Release':" in out
    assert f"[DRY RUN] Would write 2026-05-12 to {last_file}" in out
    assert f"[DRY RUN] Would write 2026-12-09 to {check_file}" in out

    fake_requests.post.assert_not_called()
    fake_smtplib.SMTP_SSL.assert_not_called()
    assert not last_file.exists()
    assert not check_file.exists()


def test_email_password_whitespace_is_removed(monkeypatch):
    monkeypatch.setenv("EMAIL_FROM", "from@example.com")
    monkeypatch.setenv("EMAIL_USER", "user@example.com")
    monkeypatch.setenv("EMAIL_TO", "to@example.com")
    monkeypatch.setenv("EMAIL_PASS", "abcd efgh ijkl mnop")
    fake_smtplib = mock.MagicMock()
    monkeypatch.setattr(check_release, "smtplib", fake_smtplib)
    smtp = fake_smtplib.SMTP_SSL.return_value.__enter__.return_value

    check_release.send_email_notification("Subject", "Body")

    smtp.login.assert_called_once_with("user@example.com", "abcdefghijklmnop")
    smtp.send_message.assert_called_once()
