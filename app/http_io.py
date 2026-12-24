"""HTTP I/O with the cycling-site API: protocol upload and start-list download."""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass

from app.config import FIRST_SECTION
from app.models import DEFAULT_PRIORITY
from app.paths import app_path


def _get_json(site_url: str, endpoint: str, token: str) -> dict:
    """The site's JSON object for one stream; every way of not getting one is a
    ValueError, which the caller logs before the run goes on with the local file.

    urllib wraps a failure to connect in URLError, but not a failure after the site
    has taken the request: a reply that does not come within the timeout, or a
    connection dropped in the middle of the answer, arrives as a bare OSError or an
    http.client error -- and escaping, it stopped the download step without a word.
    """
    if urllib.parse.urlparse(site_url).scheme not in ("http", "https"):
        # Otherwise urlopen's refusal reads as a bad answer from a site never asked.
        raise ValueError(f"Bad site URL {site_url!r}: it needs http:// or https://")
    url = (
        site_url.rstrip("/")
        + f"/api/v1/{endpoint}/?"
        + urllib.parse.urlencode({"competition_token": token})
    )
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:  # noqa: S310
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise ValueError(_hide(f"HTTP {exc.code}: {exc.reason}", token)) from exc
    except urllib.error.URLError as exc:
        raise ValueError(_hide(f"Connection error: {exc.reason}", token)) from exc
    except (OSError, http.client.HTTPException) as exc:
        reason = str(exc) or type(exc).__name__
        raise ValueError(_hide(f"Connection error: {reason}", token)) from exc
    except ValueError as exc:
        raise ValueError(_hide(f"Invalid response: {exc}", token)) from exc
    if not isinstance(data, dict):
        raise ValueError("Invalid response: not a JSON object")
    return data


def _hide(text: str, token: str) -> str:
    """The text without the competition's token, a secret that some errors repeat.

    http.client refuses a URL with a space by quoting the whole path, token and all,
    and the message goes to the run log. Only the URL's parameter is blanked, so a short
    token cannot garble the rest of the message.
    """
    if not token:
        return text
    shown = urllib.parse.urlencode({"competition_token": token})
    return text.replace(shown, "competition_token=<token>")


def _entries(data: dict, key: str) -> list[dict]:
    """The objects listed under ``key``, or a ValueError when they are not that."""
    if key not in data:
        # {} or {"detail": ...}: written as an empty stream it would wipe the file.
        raise ValueError(f"Invalid response: no {key}")
    entries = data[key]
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        raise ValueError(f"Invalid response: {key} is not a list of objects")
    return entries


def _lines(entry: dict, what: str) -> list[str]:
    """An entry's lines; anything but a list of strings would be written as garbage."""
    if "items" not in entry:
        # An empty stream it is not: written as one it would wipe the local file.
        raise ValueError(f"Invalid response: {what} has no items")
    items = entry["items"]
    if not isinstance(items, list) or not all(isinstance(i, str) for i in items):
        raise ValueError(f"Invalid response: the items of {what} are not lines")
    return items


def _device_lines(data: dict) -> list[str]:
    """Every device's lines, merged in the order the site lists the devices."""
    return joined(_devices(data, "devices"))


@dataclass(frozen=True)
class SiteDevice:
    """One device of a timing stream as the site gives it (specs/002, R5)."""

    device_id: str
    priority: int
    lines: list[str]


def joined(devices: list[SiteDevice]) -> list[str]:
    """The devices' lines one after another, in the site's order: the stream's file."""
    return [line for device in devices for line in device.lines]


def _priority(entry: dict) -> int:
    """A device's priority: 50 when the site names none, else a whole number 1-99."""
    if "priority" not in entry or entry["priority"] is None:
        return DEFAULT_PRIORITY
    value = entry["priority"]
    if type(value) is not int or not 1 <= value <= 99:
        raise ValueError(f"Invalid response: priority {value!r} is not 1-99")
    return value


def _devices(data: dict, key: str) -> list[SiteDevice]:
    devices = []
    for entry in _entries(data, key):
        device_id = entry.get("device_id", "")
        if not isinstance(device_id, str):
            raise ValueError(f"Invalid response: device id {device_id!r}")
        devices.append(
            SiteDevice(device_id, _priority(entry), _lines(entry, "a device"))
        )
    return devices


def fetch_start_list(site_url: str, token: str) -> list[str]:
    """Fetch every device's start list for a competition and merge them into one list.

    The site stores a separate list per ``device_id`` (each StartProtocolMaker uploads
    its own); the merge here concatenates them in device-id order -- the generator-side
    combination the protocol is then built from.

    Args:
        site_url: Base URL of the site, e.g. "https://example.com".
        token: Upload token (UUID) from the competition detail page.

    Returns:
        The merged start-protocol lines (one per competitor).

    Raises:
        ValueError: On an HTTP or network error, a reply that times out, or an answer
            that is not the JSON object of lines the site sends.
    """
    return _device_lines(_get_json(site_url, "start-list", token))


def _fetch_stream(site_url: str, token: str, endpoint: str) -> list[SiteDevice]:
    """A per-device timing stream (group/finish): each device with its priority."""
    return _devices(_get_json(site_url, endpoint, token), "devices")


def fetch_group_times(site_url: str, token: str) -> list[SiteDevice]:
    """Every device's group-start times for a competition, in the site's order."""
    return _fetch_stream(site_url, token, "group-times")


def fetch_finish_times(site_url: str, token: str) -> list[SiteDevice]:
    """Every device's finish (point 0) times for a competition, in the site's order."""
    return _fetch_stream(site_url, token, "finish-times")


def _point_number(raw: object) -> int:
    # A whole number only: int() would make 1.5 or true point 1 and overwrite it,
    # and refuse a digit like a superscript that isdigit() still lets through.
    text = str(raw) if type(raw) is int else raw
    if not (isinstance(text, str) and text.isascii() and text.isdecimal()):
        raise ValueError(
            f"Invalid response: point number {raw!r} is not a whole number from 0"
        )
    return int(text)


def fetch_remote_points(site_url: str, token: str) -> dict[int, list[SiteDevice]]:
    """Remote control points as ``{point_number: devices}``.

    A point's devices come in the site's order, which is the order of its joined
    ``items``; a site that names a point's lines but not its devices gives them as
    one device with no id, which a fetch writes into the stream's file alone.
    """
    points: dict[int, list[SiteDevice]] = {}
    for point in _entries(_get_json(site_url, "remote-points", token), "points"):
        number = _point_number(point.get("point_number"))
        if number in points:
            # The site merges a point's devices; a second entry would overwrite it.
            raise ValueError(f"Invalid response: point {number} is listed twice")
        if "devices" in point:
            points[number] = _devices(point, "devices")
        else:
            lines = _lines(point, f"point {number}")
            points[number] = [SiteDevice("", DEFAULT_PRIORITY, lines)]
    return points


def upload_protocol(  # noqa: C901
    site_url: str,
    upload_token: str,
    protocol_type: str,
    local_path: str,
    is_live: bool = True,
    stage_label: str = "",
    errors_out: list[str] | None = None,
    document: dict | None = None,
    send_html: bool = True,
    warnings_out: list[str] | None = None,
    section: int = FIRST_SECTION,
) -> int:
    """Upload a protocol to the cycling-site web API via HTTP POST, into *section*.

    Sends the HTML file at *local_path* (unless *send_html* is off) and, when given, the
    structured *document* -- together they are one run, and the site shows the
    document. A site that could not accept the document keeps the HTML and says why;
    that reason goes to *warnings_out*, since the protocol is still published.

    Returns 0 on success, -1 on error, ``REFUSED_DATA`` when only the document was
    sent and the site refused it (the reason goes to *warnings_out*). Appends a
    human-readable message to *errors_out* on failure when provided.
    """
    if not site_url or (send_html and not local_path):
        if errors_out is not None:
            errors_out.append("HTTP site URL or local file path is empty")
        return -1
    if not send_html and document is None:
        if errors_out is not None:
            errors_out.append("Nothing to upload: no HTML and no protocol data")
        return -1

    local = app_path(local_path) if send_html else None
    if local is not None and not local.exists():
        if errors_out is not None:
            errors_out.append(f"File not found: {local_path}")
        return -1

    upload_url = site_url.rstrip("/") + "/api/v1/protocols/upload/"

    try:
        boundary = uuid.uuid4().hex

        def _field(name: str, value: str) -> bytes:
            return (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
                f"{value}\r\n"
            ).encode()

        parts: list[bytes] = [
            _field("competition_token", upload_token),
            _field("protocol_type", protocol_type),
            _field("is_live", "true" if is_live else "false"),
            _field("stage_label", stage_label),
            _field("section", str(section)),
        ]
        if local is not None:
            parts.append(
                (
                    f"--{boundary}\r\n"
                    'Content-Disposition: form-data; name="html_file";'
                    f' filename="{local.name}"\r\n'
                    "Content-Type: text/html\r\n\r\n"
                ).encode()
                + local.read_bytes()
                + b"\r\n"
            )
        if document is not None:
            parts.append(
                (
                    f"--{boundary}\r\n"
                    'Content-Disposition: form-data; name="document";'
                    ' filename="protocol.json"\r\n'
                    "Content-Type: application/json\r\n\r\n"
                ).encode()
                + json.dumps(document, ensure_ascii=False).encode("utf-8")
                + b"\r\n"
            )
        parts.append(f"--{boundary}--\r\n".encode())
        body = b"".join(parts)

        req = urllib.request.Request(  # noqa: S310
            upload_url,
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
            if moved := _redirect(resp, req):
                raise ValueError(moved)
            if not (200 <= resp.status < 300):
                if errors_out is not None:
                    errors_out.append(
                        f"HTTP upload to {upload_url} failed: status {resp.status}"
                    )
                return -1
            answer = resp.read()
        _note_document_error(answer, warnings_out)
        return 0

    except urllib.error.HTTPError as exc:
        if exc.code == 400 and document is not None and local is None:
            # The site refused the data, and nothing else was sent: the caller can
            # still publish the HTML. Not an error yet -- a warning with the reason.
            if warnings_out is not None:
                warnings_out.append(
                    f"The site refused the protocol data: {_detail(exc)}"
                )
            return REFUSED_DATA
        if errors_out is not None:
            reason = _redirect(exc, req) or f"{exc.code} {_detail(exc)}"
            errors_out.append(f"HTTP upload to {upload_url} failed: {reason}")
        return -1
    except Exception as exc:
        if errors_out is not None:
            errors_out.append(f"HTTP upload to {upload_url} failed: {exc}")
        return -1


#: upload_protocol's answer when the site refused a data-only upload (HTTP 400).
REFUSED_DATA = -2


def _detail(exc: urllib.error.HTTPError) -> str:
    """The site's own reason for a refusal, when it gave one."""
    try:
        return str(json.loads(exc.read().decode("utf-8")).get("detail") or exc.reason)
    # An answer cut off or unreadable leaves the status's own reason.
    except ValueError, AttributeError, TypeError, OSError, http.client.HTTPException:
        return str(exc.reason)


def _redirect(
    answer: urllib.error.HTTPError | http.client.HTTPResponse,
    req: urllib.request.Request,
) -> str:
    """Where what was sent in *req* was redirected to, or "" when it was not.

    urllib follows a redirect with a GET: what was sent is lost on the way, and the
    site's answer blames the request, or is the page it ended on. A 307 or a 308 it
    does not follow, and the address is in the answer.
    """
    url = answer.url
    if answer.status in (307, 308):
        url = urllib.parse.urljoin(req.full_url, answer.headers.get("Location", ""))
    if url == req.full_url:
        # urllib's own mark of a redirect it followed: to the same address, by a GET.
        followed = hasattr(req, "redirect_dict")
        return "the site redirects to the same address" if followed else ""
    to = urllib.parse.urlsplit(url)
    return f"the Site URL redirects to {to.scheme}://{to.netloc}: put that there"


def _note_document_error(answer: bytes, warnings_out: list[str] | None) -> None:
    """Pass on the site's reason for not taking the protocol data, if it gave one."""
    # An older site answers without the field, or not in JSON at all: the upload
    # still succeeded.
    try:
        reason = json.loads(answer.decode("utf-8")).get("document_error")
    except ValueError, AttributeError, TypeError:
        return
    if reason and warnings_out is not None:
        warnings_out.append(
            f"The site did not accept the protocol data ({reason}); it shows the HTML"
        )


def delete_protocol(
    site_url: str,
    upload_token: str,
    protocol_type: str,
    errors_out: list[str] | None = None,
    section: int = FIRST_SECTION,
) -> int:
    """Delete a protocol of *section* from the site so its link disappears.

    Used when a protocol is no longer published (its checkbox is off, the other on).
    The endpoint is idempotent, so deleting one that was never uploaded still succeeds.
    Returns 0 on success, -1 on error (a message is appended to *errors_out*).
    """
    if not site_url:
        if errors_out is not None:
            errors_out.append("HTTP site URL is empty")
        return -1

    delete_url = site_url.rstrip("/") + "/api/v1/protocols/delete/"
    body = urllib.parse.urlencode(
        {
            "competition_token": upload_token,
            "protocol_type": protocol_type,
            "section": str(section),
        }
    ).encode()
    req = urllib.request.Request(  # noqa: S310
        delete_url,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
            if moved := _redirect(resp, req):
                raise ValueError(moved)
            if not (200 <= resp.status < 300):
                if errors_out is not None:
                    errors_out.append(
                        f"HTTP delete to {delete_url} failed: status {resp.status}"
                    )
                return -1
        return 0
    except urllib.error.HTTPError as exc:
        if errors_out is not None:
            reason = _redirect(exc, req) or f"{exc.code} {_detail(exc)}"
            errors_out.append(f"HTTP delete to {delete_url} failed: {reason}")
        return -1
    except Exception as exc:
        if errors_out is not None:
            errors_out.append(f"HTTP delete to {delete_url} failed: {exc}")
        return -1


def upload_live_stats(
    site_url: str,
    upload_token: str,
    stats: dict[str, dict[str, str]],
    errors_out: list[str] | None = None,
) -> int:
    """Push the per-competitor live-standings snapshot (bib -> dict) to the site.

    The whole snapshot replaces the previous one for this competition. Returns how many
    competitors the site stored, or -1 on error (a message is appended to *errors_out*).
    """
    if not site_url:
        if errors_out is not None:
            errors_out.append("HTTP site URL is empty")
        return -1

    url = site_url.rstrip("/") + "/api/v1/live-stats/"
    body = json.dumps({"competition_token": upload_token, "stats": stats}).encode(
        "utf-8"
    )
    req = urllib.request.Request(  # noqa: S310
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
            if moved := _redirect(resp, req):
                raise ValueError(moved)
            data = json.loads(resp.read().decode("utf-8"))
        return int(data.get("count", len(stats)))
    except urllib.error.HTTPError as exc:
        if errors_out is not None:
            reason = _redirect(exc, req) or f"{exc.code} {exc.reason}"
            errors_out.append(f"HTTP live-stats upload failed: {reason}")
        return -1
    except Exception as exc:
        if errors_out is not None:
            errors_out.append(f"HTTP live-stats upload failed: {exc}")
        return -1
