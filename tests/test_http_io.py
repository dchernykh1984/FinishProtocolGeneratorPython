"""Tests for http_io upload utility - urllib calls are mocked, no real network."""

from __future__ import annotations

import http.client
import http.server
import io
import json
import tempfile
import threading
import urllib.error
from collections.abc import Callable
from unittest.mock import ANY, MagicMock, patch

import pytest

from app.http_io import (
    delete_protocol,
    fetch_finish_times,
    fetch_group_times,
    fetch_remote_points,
    fetch_start_list,
    joined,
    upload_live_stats,
    upload_protocol,
)


def _mock_json_response(data: object) -> MagicMock:
    resp = MagicMock()
    resp.__enter__ = MagicMock(return_value=resp)
    resp.__exit__ = MagicMock(return_value=False)
    resp.read.return_value = json.dumps(data).encode("utf-8")
    resp.url = ANY  # the address asked, whichever
    return resp


class TestFetchTimingStreams:
    def test_group_times_merges_devices(self) -> None:
        payload = {"devices": [{"items": ["G1#0 0:0:1#"]}, {"items": ["G2#0 0:0:2#"]}]}
        with patch("urllib.request.urlopen", return_value=_mock_json_response(payload)):
            assert joined(fetch_group_times("https://x", "tok")) == [
                "G1#0 0:0:1#",
                "G2#0 0:0:2#",
            ]

    def test_finish_times_endpoint_and_merge(self) -> None:
        captured: dict = {}

        def fake(url, timeout=10):
            captured["url"] = url
            return _mock_json_response({"devices": [{"items": ["1#0 0:0:9#"]}]})

        with patch("urllib.request.urlopen", side_effect=fake):
            assert joined(fetch_finish_times("https://x", "tok")) == ["1#0 0:0:9#"]
        assert "/api/v1/finish-times/" in captured["url"]

    def test_remote_points_returns_point_to_lines_map(self) -> None:
        payload = {
            "points": [
                {"point_number": 1, "items": ["1#0 0:1:0#", "2#0 0:1:5#"]},
                {"point_number": 2, "items": ["1#0 0:2:0#"]},
            ]
        }
        with patch("urllib.request.urlopen", return_value=_mock_json_response(payload)):
            got = fetch_remote_points("https://x", "tok")
        assert {n: joined(d) for n, d in got.items()} == {
            1: ["1#0 0:1:0#", "2#0 0:1:5#"],
            2: ["1#0 0:2:0#"],
        }

    def test_remote_points_empty(self) -> None:
        with patch(
            "urllib.request.urlopen", return_value=_mock_json_response({"points": []})
        ):
            assert fetch_remote_points("https://x", "tok") == {}

    def test_group_times_http_error_raises(self) -> None:
        exc = urllib.error.HTTPError(
            "u", 401, "Unauthorized", http.client.HTTPMessage(), None
        )
        with (
            patch("urllib.request.urlopen", side_effect=exc),
            pytest.raises(ValueError, match="401"),
        ):
            fetch_group_times("https://x", "bad")

    def test_remote_points_connection_error_raises(self) -> None:
        with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("down")):
            with pytest.raises(ValueError, match="Connection error"):
                fetch_remote_points("https://x", "tok")


class TestFetchFailuresAreValueErrors:
    """Every way a fetch can fail is a ValueError, which the run logs and gets past.

    A site that had taken the request and then failed escaped as a bare OSError or an
    http.client error, which stopped the download step and the run without a word.
    """

    @pytest.mark.parametrize(
        "error",
        [
            TimeoutError("timed out"),
            http.client.RemoteDisconnected("Remote end closed connection"),
            ConnectionResetError(),
        ],
    )
    def test_a_site_that_took_the_request_and_then_failed(
        self, error: Exception
    ) -> None:
        with patch("urllib.request.urlopen", side_effect=error):
            with pytest.raises(ValueError, match=r"Connection error: ."):
                fetch_group_times("https://x", "tok")

    @pytest.mark.parametrize(
        "error", [TimeoutError("timed out"), http.client.IncompleteRead(b"")]
    )
    def test_an_answer_cut_off_while_it_is_read(self, error: Exception) -> None:
        resp = _mock_json_response({})
        resp.read.side_effect = error
        with patch("urllib.request.urlopen", return_value=resp):
            with pytest.raises(ValueError, match="Connection error"):
                fetch_start_list("https://x", "tok")

    @pytest.mark.parametrize(
        ("payload", "fetch"),
        [
            ([], fetch_start_list),
            (None, fetch_finish_times),
            ({}, fetch_finish_times),
            ({"detail": "Not found"}, fetch_remote_points),
            ({"devices": {"a": 1}}, fetch_group_times),
            ({"devices": [{"items": "1#0 0:0:1#"}]}, fetch_start_list),
            ({"devices": [{"items": [1]}]}, fetch_finish_times),
            ({"points": [{"items": []}]}, fetch_remote_points),
            ({"points": [{"point_number": "x"}]}, fetch_remote_points),
            ({"points": [{"point_number": 1.5}]}, fetch_remote_points),
            ({"points": [{"point_number": True}]}, fetch_remote_points),
            ({"points": [{"point_number": "\u00b2"}]}, fetch_remote_points),
            ({"points": [{"point_number": -1, "items": []}]}, fetch_remote_points),
            (
                {
                    "points": [
                        {"point_number": 1, "items": []},
                        {"point_number": "1", "items": []},
                    ]
                },
                fetch_remote_points,
            ),
            ({"points": [{"point_number": 1}]}, fetch_remote_points),
            ({"devices": [{"device_id": "a"}]}, fetch_start_list),
            ({"points": [{"point_number": 1, "items": [None]}]}, fetch_remote_points),
        ],
    )
    def test_an_answer_of_another_shape(
        self, payload: object, fetch: Callable[[str, str], object]
    ) -> None:
        with patch("urllib.request.urlopen", return_value=_mock_json_response(payload)):
            with pytest.raises(ValueError, match="Invalid response"):
                fetch("https://x", "tok")


def test_an_error_never_repeats_the_token() -> None:
    # http.client refuses a path with a space by quoting it whole, token included;
    # nothing is sent, so this needs no network.
    with pytest.raises(ValueError) as caught:
        fetch_start_list("http://127.0.0.1:9/my site", "SECRET123")
    assert "SECRET123" not in str(caught.value)
    assert "<token>" in str(caught.value)


def test_a_short_token_does_not_garble_the_message() -> None:
    exc = urllib.error.HTTPError(
        "u", 401, "Unauthorized", http.client.HTTPMessage(), None
    )
    with patch("urllib.request.urlopen", side_effect=exc):
        with pytest.raises(ValueError, match=r"^HTTP 401: Unauthorized$"):
            fetch_start_list("https://x", "1")


def test_a_site_url_without_its_scheme_is_a_bad_url_not_a_bad_answer() -> None:
    with patch("urllib.request.urlopen") as never:
        with pytest.raises(ValueError, match=r"Bad site URL 'cycling\.example\.org'"):
            fetch_start_list("cycling.example.org", "tok")
    never.assert_not_called()


class TestFetchStartList:
    def test_merges_devices_in_order(self) -> None:
        payload = {
            "devices": [
                {"device_id": "a", "items": ["1#A##1#", "2#A2##1#"]},
                {"device_id": "b", "items": ["10#B##1#"]},
            ],
            "items": ["ignored-convenience-field"],
        }
        with patch("urllib.request.urlopen", return_value=_mock_json_response(payload)):
            lines = fetch_start_list("https://example.com", "tok")
        assert lines == ["1#A##1#", "2#A2##1#", "10#B##1#"]

    def test_empty_devices_returns_empty(self) -> None:
        with patch(
            "urllib.request.urlopen",
            return_value=_mock_json_response({"devices": [], "items": []}),
        ):
            assert fetch_start_list("https://example.com", "tok") == []

    def test_url_includes_token_and_endpoint(self) -> None:
        captured: list[str] = []

        def fake(url, timeout=None):
            captured.append(url)
            return _mock_json_response({"devices": []})

        with patch("urllib.request.urlopen", side_effect=fake):
            fetch_start_list("https://site.com/", "my-token")
        assert captured[0].startswith("https://site.com/api/v1/start-list/")
        assert "competition_token=my-token" in captured[0]

    def test_http_error_raises(self) -> None:
        exc = urllib.error.HTTPError(
            "u", 401, "Unauthorized", http.client.HTTPMessage(), None
        )
        with patch("urllib.request.urlopen", side_effect=exc):
            with pytest.raises(ValueError, match="HTTP 401"):
                fetch_start_list("https://example.com", "bad")

    def test_connection_error_raises(self) -> None:
        with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("down")):
            with pytest.raises(ValueError, match="Connection error"):
                fetch_start_list("https://example.com", "tok")

    def test_invalid_json_raises(self) -> None:
        resp = MagicMock()
        resp.__enter__ = MagicMock(return_value=resp)
        resp.__exit__ = MagicMock(return_value=False)
        resp.read.return_value = b"not json"
        with patch("urllib.request.urlopen", return_value=resp):
            with pytest.raises(ValueError):
                fetch_start_list("https://example.com", "tok")


def _local(content: bytes = b"<html><body>Test</body></html>") -> str:
    with tempfile.NamedTemporaryFile(suffix=".html", delete=False) as f:
        f.write(content)
        return f.name


def _mock_ok_response() -> MagicMock:
    resp = MagicMock()
    resp.__enter__ = MagicMock(return_value=resp)
    resp.__exit__ = MagicMock(return_value=False)
    resp.status = 200
    resp.url = ANY  # the address asked, whichever
    return resp


class TestUploadProtocol:
    def test_returns_minus1_when_site_url_empty(self) -> None:
        assert upload_protocol("", "token", "absolute", _local()) == -1

    def test_returns_minus1_when_local_path_empty(self) -> None:
        assert upload_protocol("http://example.com", "token", "absolute", "") == -1

    def test_returns_minus1_when_file_not_found(self) -> None:
        result = upload_protocol(
            "http://example.com", "t", "absolute", "/nonexistent/file.html"
        )
        assert result == -1

    def test_returns_0_on_success(self) -> None:
        local = _local()
        with patch("urllib.request.urlopen") as mock_open:
            mock_open.return_value = _mock_ok_response()
            result = upload_protocol("http://example.com", "token", "absolute", local)
        assert result == 0

    def test_returns_0_on_http_201(self) -> None:
        local = _local()
        resp_201 = _mock_ok_response()
        resp_201.status = 201
        with patch("urllib.request.urlopen") as mock_open:
            mock_open.return_value = resp_201
            result = upload_protocol("http://example.com", "token", "absolute", local)
        assert result == 0

    def test_returns_minus1_on_http_401(self) -> None:
        local = _local()
        with patch("urllib.request.urlopen") as mock_open:
            mock_open.side_effect = urllib.error.HTTPError(
                "http://example.com/api/v1/protocols/upload/",
                401,
                "Unauthorized",
                http.client.HTTPMessage(),
                None,
            )
            result = upload_protocol(
                "http://example.com", "bad-token", "absolute", local
            )
        assert result == -1

    def test_returns_minus1_on_connection_error(self) -> None:
        local = _local()
        with patch("urllib.request.urlopen", side_effect=OSError("connection refused")):
            result = upload_protocol("http://example.com", "t", "absolute", local)
        assert result == -1

    def test_errors_out_populated_on_os_error(self) -> None:
        local = _local()
        errors: list[str] = []
        with patch("urllib.request.urlopen", side_effect=OSError("refused")):
            upload_protocol(
                "http://example.com", "t", "absolute", local, errors_out=errors
            )
        assert len(errors) == 1
        assert "example.com" in errors[0]

    def test_errors_out_populated_on_http_error(self) -> None:
        local = _local()
        errors: list[str] = []
        with patch("urllib.request.urlopen") as mock_open:
            mock_open.side_effect = urllib.error.HTTPError(
                "http://example.com/api/v1/protocols/upload/",
                403,
                "Forbidden",
                http.client.HTTPMessage(),
                None,
            )
            upload_protocol(
                "http://example.com", "t", "absolute", local, errors_out=errors
            )
        assert len(errors) == 1
        assert "403" in errors[0]

    def test_errors_out_empty_on_success(self) -> None:
        local = _local()
        errors: list[str] = []
        with patch("urllib.request.urlopen") as mock_open:
            mock_open.return_value = _mock_ok_response()
            upload_protocol(
                "http://example.com", "token", "absolute", local, errors_out=errors
            )
        assert errors == []

    def test_errors_out_empty_site_url_message(self) -> None:
        errors: list[str] = []
        upload_protocol("", "token", "absolute", _local(), errors_out=errors)
        assert len(errors) == 1
        assert "empty" in errors[0].lower()

    def test_errors_out_file_not_found_message(self) -> None:
        errors: list[str] = []
        upload_protocol(
            "http://example.com",
            "t",
            "absolute",
            "/nope/file.html",
            errors_out=errors,
        )
        assert len(errors) == 1
        assert "file.html" in errors[0]

    def test_url_constructed_with_trailing_slash(self) -> None:
        local = _local()
        captured: list[str] = []

        def fake_urlopen(req, timeout=None):
            captured.append(req.full_url)
            return _mock_ok_response()

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            upload_protocol("http://example.com/", "t", "absolute", local)
        assert captured[0] == "http://example.com/api/v1/protocols/upload/"

    def test_url_constructed_without_trailing_slash(self) -> None:
        local = _local()
        captured: list[str] = []

        def fake_urlopen(req, timeout=None):
            captured.append(req.full_url)
            return _mock_ok_response()

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            upload_protocol("http://example.com", "t", "absolute", local)
        assert captured[0] == "http://example.com/api/v1/protocols/upload/"

    def test_is_live_false_in_body(self) -> None:
        local = _local()
        captured: list[bytes] = []

        def fake_urlopen(req, timeout=None):
            captured.append(req.data)
            return _mock_ok_response()

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            upload_protocol("http://example.com", "t", "absolute", local, is_live=False)
        assert b"false" in captured[0]

    def test_stage_label_in_body(self) -> None:
        local = _local()
        captured: list[bytes] = []

        def fake_urlopen(req, timeout=None):
            captured.append(req.data)
            return _mock_ok_response()

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            upload_protocol(
                "http://example.com", "t", "absolute", local, stage_label="Lap 3"
            )
        assert b"Lap 3" in captured[0]

    def test_multipart_content_type_header(self) -> None:
        local = _local()
        captured: list[str] = []

        def fake_urlopen(req, timeout=None):
            captured.append(req.get_header("Content-type"))
            return _mock_ok_response()

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            upload_protocol("http://example.com", "t", "absolute", local)
        assert captured[0].startswith("multipart/form-data; boundary=")

    def test_file_content_included_in_body(self) -> None:
        content = b"<html><body>My Race Results</body></html>"
        local = _local(content)
        captured: list[bytes] = []

        def fake_urlopen(req, timeout=None):
            captured.append(req.data)
            return _mock_ok_response()

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            upload_protocol("http://example.com", "t", "absolute", local)
        assert b"My Race Results" in captured[0]

    def test_competition_token_field_name_in_body(self) -> None:
        local = _local()
        captured: list[bytes] = []

        def fake_urlopen(req, timeout=None):
            captured.append(req.data)
            return _mock_ok_response()

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            upload_protocol("http://example.com", "my-token", "absolute", local)
        assert b'name="competition_token"' in captured[0]
        assert b"my-token" in captured[0]

    def test_protocol_type_field_in_body(self) -> None:
        local = _local()
        captured: list[bytes] = []

        def fake_urlopen(req, timeout=None):
            captured.append(req.data)
            return _mock_ok_response()

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            upload_protocol("http://example.com", "t", "group", local)
        assert b'name="protocol_type"' in captured[0]
        assert b"group" in captured[0]

    def test_a_refusal_says_what_the_site_answered(self) -> None:
        body = io.BytesIO(b'{"detail": "The event has no protocol section 7"}')
        exc = urllib.error.HTTPError(
            "https://s/api/v1/protocols/upload/",
            400,
            "Bad Request",
            http.client.HTTPMessage(),
            body,
        )
        errors: list[str] = []
        with patch("urllib.request.urlopen", side_effect=exc):
            result = upload_protocol(
                "https://s", "tok", "group", _local(), errors_out=errors, section=7
            )
        assert result == -1
        assert "no protocol section 7" in errors[0]

    def test_a_refusal_whose_answer_is_cut_off_still_names_the_status(self) -> None:
        body = MagicMock()
        body.read.side_effect = http.client.IncompleteRead(b'{"detail": "The ev')
        exc = urllib.error.HTTPError(
            "https://s/api/v1/protocols/upload/",
            400,
            "Bad Request",
            http.client.HTTPMessage(),
            body,
        )
        errors: list[str] = []
        with patch("urllib.request.urlopen", side_effect=exc):
            result = upload_protocol(
                "https://s", "tok", "group", _local(), errors_out=errors
            )
        assert result == -1
        assert errors[0].endswith("failed: 400 Bad Request")


class TestDeleteProtocol:
    def test_returns_minus1_when_site_url_empty(self) -> None:
        errors: list[str] = []
        assert delete_protocol("", "tok", "group", errors) == -1
        assert errors

    def test_returns_0_on_success_and_posts_type(self) -> None:
        captured: dict = {}

        def fake(req, timeout=30):
            captured["url"] = req.full_url
            captured["body"] = req.data.decode()
            return _mock_ok_response()

        with patch("urllib.request.urlopen", side_effect=fake):
            assert delete_protocol("https://s/", "tok", "group") == 0
        assert captured["url"] == "https://s/api/v1/protocols/delete/"
        assert "protocol_type=group" in captured["body"]
        assert "competition_token=tok" in captured["body"]
        assert "section=1" in captured["body"]

    def test_names_the_section_it_deletes_from(self) -> None:
        captured: dict = {}

        def fake(req, timeout=30):
            captured["body"] = req.data.decode()
            return _mock_ok_response()

        with patch("urllib.request.urlopen", side_effect=fake):
            assert delete_protocol("https://s", "tok", "absolute", section=6) == 0
        assert "section=6" in captured["body"]

    def test_returns_minus1_on_http_error(self) -> None:
        exc = urllib.error.HTTPError(
            "https://s/api/v1/protocols/delete/",
            500,
            "err",
            http.client.HTTPMessage(),
            None,
        )
        errors: list[str] = []
        with patch("urllib.request.urlopen", side_effect=exc):
            assert delete_protocol("https://s", "tok", "group", errors) == -1
        assert errors

    def test_returns_minus1_on_connection_error(self) -> None:
        with patch("urllib.request.urlopen", side_effect=OSError("refused")):
            assert delete_protocol("https://s", "tok", "group") == -1

    def test_a_refusal_says_what_the_site_answered(self) -> None:
        body = io.BytesIO(b'{"detail": "The event has no protocol section 7"}')
        exc = urllib.error.HTTPError(
            "https://s/api/v1/protocols/delete/",
            400,
            "Bad Request",
            http.client.HTTPMessage(),
            body,
        )
        errors: list[str] = []
        with patch("urllib.request.urlopen", side_effect=exc):
            assert delete_protocol("https://s", "tok", "group", errors, section=7) == -1
        assert "no protocol section 7" in errors[0]


class TestUploadLiveStats:
    def test_returns_minus1_when_site_url_empty(self) -> None:
        errors: list[str] = []
        assert upload_live_stats("", "tok", {"1": {"place_abs": "1"}}, errors) == -1
        assert errors

    def test_posts_snapshot_and_returns_count(self) -> None:
        captured: dict = {}

        def fake(req, timeout=30):
            captured["url"] = req.full_url
            captured["body"] = json.loads(req.data.decode("utf-8"))
            return _mock_json_response({"count": 2})

        stats = {"1": {"place_abs": "1"}, "7": {"place_abs": "DSQ"}}
        with patch("urllib.request.urlopen", side_effect=fake):
            assert upload_live_stats("https://s/", "tok", stats) == 2
        assert captured["url"] == "https://s/api/v1/live-stats/"
        assert captured["body"] == {"competition_token": "tok", "stats": stats}

    def test_returns_minus1_on_http_error(self) -> None:
        exc = urllib.error.HTTPError(
            "https://s/api/v1/live-stats/", 401, "err", http.client.HTTPMessage(), None
        )
        errors: list[str] = []
        with patch("urllib.request.urlopen", side_effect=exc):
            assert upload_live_stats("https://s", "tok", {}, errors) == -1
        assert errors

    def test_returns_minus1_on_connection_error(self) -> None:
        with patch("urllib.request.urlopen", side_effect=OSError("refused")):
            assert upload_live_stats("https://s", "tok", {}) == -1


class _Moved(http.server.BaseHTTPRequestHandler):
    """A site at http://localhost that sends everybody there from http://127.0.0.1, as
    one behind https does from http://."""

    #: Its answer to what is sent, and to the GET a redirect makes of it.
    sends, page = 301, 405

    def do_POST(self) -> None:
        # A body left unread resets the connection, and the answer may be lost with it.
        self.rfile.read(int(self.headers["Content-Length"]))
        port = self.headers["Host"].rpartition(":")[2]
        self.send_response(self.sends)
        self.send_header("Location", f"http://localhost:{port}{self.path}")
        self.end_headers()

    def do_GET(self) -> None:
        if self.page == 200:
            self.send_response(200)
            self.end_headers()
        else:
            self.send_error(self.page)

    def log_message(self, *_args) -> None:
        pass


@pytest.mark.parametrize(("sends", "page"), [(301, 405), (302, 200), (308, 405)])
def test_what_a_redirect_lost_names_the_address_to_use(sends: int, page: int) -> None:
    errors: list[str] = []
    site_that_moved = type("_Site", (_Moved,), {"sends": sends, "page": page})
    with http.server.HTTPServer(("127.0.0.1", 0), site_that_moved) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        port = server.server_port
        site = f"http://127.0.0.1:{port}"
        assert upload_protocol(site, "tok", "group", _local(), errors_out=errors) == -1
        assert delete_protocol(site, "tok", "group", errors) == -1
        assert upload_live_stats(site, "tok", {}, errors) == -1
        server.shutdown()
    assert [error.partition(" failed: ")[2] for error in errors] == [
        f"the Site URL redirects to http://localhost:{port}: put that there"
    ] * 3


def test_what_is_redirected_to_the_same_address_has_not_arrived() -> None:
    # urllib asks for the page there with a GET: 200 is that page's, not the upload's.
    class _Back(_Moved):
        sends, page = 302, 200

        def send_header(self, name: str, value: str) -> None:
            super().send_header(name, value.replace("//localhost:", "//127.0.0.1:"))

    errors: list[str] = []
    with http.server.HTTPServer(("127.0.0.1", 0), _Back) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{server.server_port}"
        assert upload_protocol(site, "tok", "group", _local(), errors_out=errors) == -1
        assert delete_protocol(site, "tok", "group", errors) == -1
        assert upload_live_stats(site, "tok", {}, errors) == -1
        server.shutdown()
    assert len(errors) == 3
    assert all("the site redirects to the same address" in error for error in errors)


class TestDevicesAndPriorities:
    """Each device's id, lines and priority (specs/002-source-priorities, R5)."""

    def test_a_devices_priority_is_kept_and_50_when_the_site_names_none(self) -> None:
        payload = {
            "devices": [
                {"device_id": "chrono", "priority": 10, "items": ["1#0 0:0:1#"]},
                {"device_id": "online-judge", "items": ["1#0 0:0:2#"]},
            ]
        }
        with patch("urllib.request.urlopen", return_value=_mock_json_response(payload)):
            devices = fetch_finish_times("https://x", "tok")
        assert [(d.device_id, d.priority) for d in devices] == [
            ("chrono", 10),
            ("online-judge", 50),
        ]

    @pytest.mark.parametrize("priority", [0, 100, "10", 1.5, True])
    def test_a_priority_outside_1_to_99_refuses_the_answer(self, priority) -> None:
        payload = {"devices": [{"device_id": "a", "priority": priority, "items": []}]}
        with patch("urllib.request.urlopen", return_value=_mock_json_response(payload)):
            with pytest.raises(ValueError, match="priority"):
                fetch_group_times("https://x", "tok")

    def test_a_points_devices_are_read(self) -> None:
        payload = {
            "points": [
                {
                    "point_number": 1,
                    "devices": [
                        {"device_id": "chip", "priority": 30, "items": ["1#0 0:1:0#"]},
                        {"device_id": "judge", "priority": 10, "items": ["1#0 0:1:1#"]},
                    ],
                    "items": ["1#0 0:1:0#", "1#0 0:1:1#"],
                }
            ]
        }
        with patch("urllib.request.urlopen", return_value=_mock_json_response(payload)):
            points = fetch_remote_points("https://x", "tok")
        assert [(d.device_id, d.priority) for d in points[1]] == [
            ("chip", 30),
            ("judge", 10),
        ]
