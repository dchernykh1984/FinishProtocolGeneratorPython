"""A stream's devices over FTP (specs/002-source-priorities, research R9).

Where a stream is downloaded from FTP, the server's ``X.source.txt`` comes with
``X.txt`` and each sub-folder of the server's ``X.sources/`` is kept locally as
``X.sources/ftp-<safe name>-<hash>/``, its pair under the fetch's own names. The
server is reached through :class:`Server`, so the rules are tested without one.
"""

from __future__ import annotations

import ftplib
import io
import shutil
from pathlib import Path, PurePosixPath
from typing import Protocol

from app.ftp_io import _apply_merge, _parse_ftp_url
from app.paths import app_path
from app.sources import (
    DATA_NAME,
    FTP_PREFIX,
    SIDECAR_NAME,
    SourceError,
    data_file_of,
    is_fetch_name,
    lone_data_file,
    safe_name,
    sidecar_path,
    sources_dir,
    write_lines,
)

#: A sub-folder a Merge+Remove wrote into: its lines are the only copy, so a
#: Download never removes it. Named as a side file of ``lines.txt`` so the
#: sub-folder still reads as one device.
KEPT_NAME = "lines.kept.txt"
_MERGES = ("Merge", "Merge+Remove")


class Server(Protocol):
    def names(self, path: str) -> list[str] | None:
        """The entries of a folder, None when the listing is refused."""

    def is_dir(self, path: str) -> bool: ...

    def read(self, path: str) -> bytes | None:
        """A file's bytes, None when it cannot be read."""

    def delete(self, path: str) -> bool: ...


def _decode(data: bytes) -> list[str]:
    for encoding in ("utf-8-sig", "cp1251", "latin-1"):
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        return [line for line in text.splitlines() if line.strip()]
    return []


def _base(entry: str) -> str:
    return PurePosixPath(entry).name


def _pair(names: list[str]) -> tuple[str | None, str | None]:
    """A server sub-folder's sidecar and data file; SourceError for two pairs."""
    sidecars = [name for name in names if name.lower().endswith(".source.txt")]
    pairs = [
        (side, data)
        for side in sidecars
        if (data := data_file_of(Path(side), names)) is not None
    ]
    if len(pairs) > 1:
        raise SourceError("two pairs of a data file and its sidecar")
    if pairs:
        return pairs[0]
    if sidecars:
        return sidecars[0], None
    return None, lone_data_file(names)


class _Sync:
    def __init__(self, server: Server, action: str, by_id: bool, log: list[str]):
        self.server = server
        self.action = action
        self.by_id = by_id
        self.log = log
        self.ok = True

    def error(self, text: str) -> None:
        self.log.append(f"ERROR: {text}")
        self.ok = False

    def read(self, path: str) -> list[str] | None:
        data = self.server.read(path)
        if data is None:
            self.error(f"cannot download {path}")
            return None
        return _decode(data)

    def device(self, remote: str, local: Path) -> None:
        listing = self.server.names(remote)
        if listing is None:
            self.error(f"cannot list {remote}; its device is left as it is")
            return
        try:
            sidecar, data = _pair(sorted(_base(entry) for entry in listing))
        except SourceError as exc:
            self.error(f"{remote} cannot be read ({exc}); it is not copied")
            return
        if sidecar is None:
            # Gone with the server's, as the stream's own: R4 rule 4 reads it at 50.
            (local / SIDECAR_NAME).unlink(missing_ok=True)
        else:
            lines = self.read(f"{remote}/{sidecar}")
            if lines is None:
                return
            write_lines(local / SIDECAR_NAME, lines)
        if data is not None:
            self.data(f"{remote}/{data}", local)

    def data(self, remote: str, local: Path) -> None:
        lines = self.read(remote)
        if lines is None:
            return
        target = local / DATA_NAME
        if self.action in _MERGES and target.is_file():
            old = _decode(target.read_bytes())
            lines, _ = _apply_merge(old, lines, self.by_id)
        write_lines(target, lines)
        if self.action == "Merge+Remove":
            write_lines(local / KEPT_NAME, ["written by Merge+Remove: the only copy"])
            if not self.server.delete(remote):
                self.error(f"cannot remove {remote} from the server")


def _own_sidecar(sync: _Sync, base: str, names: set[str], local: Path) -> None:
    """The server's ``X.source.txt``: replaced, never merged; gone with the server's."""
    sidecar = sidecar_path(local)
    if sidecar.name not in names:
        sidecar.unlink(missing_ok=True)
        return
    lines = sync.read(base + sidecar.name)
    if lines is not None:
        write_lines(sidecar, lines)


def _drop_gone(folder: Path, seen: set[str]) -> None:
    """A Download's way: the ``ftp-`` sub-folders the server no longer has go."""
    if not folder.is_dir():
        return
    for sub in folder.iterdir():
        if not sub.is_dir() or not is_fetch_name(FTP_PREFIX, sub.name):
            continue
        if sub.name not in seen and not (sub / KEPT_NAME).is_file():
            shutil.rmtree(sub)


def sync_sources(
    server: Server,
    base: str,
    local_path: str,
    action: str,
    by_id: bool,
    log: list[str],
) -> bool:
    """Bring a stream's sidecar and devices from the server's folder ``base`` (R9).

    Called before the stream's own file is downloaded, so its devices are written
    first. False when anything failed; each failure is an ERROR in ``log``.
    """
    local = app_path(local_path)
    sync = _Sync(server, action, by_id, log)
    listing = server.names(base)
    if listing is None:
        sync.error(f"cannot list {base}; the stream's devices are left as they are")
        return False
    names = {_base(entry) for entry in listing}
    _own_sidecar(sync, base, names, local)
    folder = sources_dir(local)
    if folder.name not in names:
        if action == "Download":
            _drop_gone(folder, set())
        return sync.ok
    remote_folder = base + folder.name
    entries = server.names(remote_folder)
    if entries is None:
        sync.error(f"cannot list {remote_folder}; its devices are left as they are")
        return False
    seen: set[str] = set()
    for entry in sorted(_base(entry) for entry in entries):
        remote = f"{remote_folder}/{entry}"
        if server.is_dir(remote):
            name = safe_name(FTP_PREFIX, entry)
            seen.add(name)
            sync.device(remote, folder / name)
    if action == "Download":
        _drop_gone(folder, seen)
    return sync.ok


class FtpServer:  # pragma: no cover - a real server
    """:class:`Server` over one ``ftplib`` connection."""

    def __init__(self, ftp: ftplib.FTP) -> None:
        self.ftp = ftp

    def names(self, path: str) -> list[str] | None:
        try:
            return self.ftp.nlst(path)
        except ftplib.all_errors:
            return None

    def is_dir(self, path: str) -> bool:
        here = self.ftp.pwd()
        try:
            self.ftp.cwd(path)
        except ftplib.all_errors:
            return False
        self.ftp.cwd(here)
        return True

    def read(self, path: str) -> bytes | None:
        buffer = io.BytesIO()
        try:
            self.ftp.retrbinary(f"RETR {path}", buffer.write)
        except ftplib.all_errors:
            return None
        return buffer.getvalue()

    def delete(self, path: str) -> bool:
        try:
            self.ftp.delete(path)
        except ftplib.all_errors:
            return False
        return True


def download_sources(  # pragma: no cover - a real server
    ftp_path: str,
    login: str,
    password: str,
    local_path: str,
    action: str,
    by_id: bool,
    log: list[str],
) -> bool:
    """:func:`sync_sources` over a connection to the server at ``ftp_path``."""
    try:
        host, port, base = _parse_ftp_url(ftp_path)
        with ftplib.FTP() as ftp:  # noqa: S321
            ftp.connect(host, port, timeout=10)
            ftp.login(login or "anonymous", password or "")
            return sync_sources(FtpServer(ftp), base, local_path, action, by_id, log)
    except (ValueError, ftplib.Error, OSError, EOFError) as exc:
        log.append(f"ERROR: the stream's devices over FTP: {exc}")
        return False
