"""A stream's devices over FTP (specs/002-source-priorities, R9)."""

from __future__ import annotations

from pathlib import Path

from app.ftp_sources import KEPT_NAME, sync_sources
from app.sources import read_stream, safe_name, sources_dir


class FakeServer:
    """Files by path; a folder is any path some file lies under."""

    def __init__(self, files: dict[str, str], refuse: tuple[str, ...] = ()):
        self.files = {path: text.encode("utf-8") for path, text in files.items()}
        self.refuse = refuse
        self.deleted: list[str] = []

    def names(self, path: str) -> list[str] | None:
        if path in self.refuse:
            return None
        prefix = path.rstrip("/") + "/"
        return sorted(
            {p[len(prefix) :].split("/")[0] for p in self.files if p.startswith(prefix)}
        )

    def is_dir(self, path: str) -> bool:
        return any(p.startswith(path.rstrip("/") + "/") for p in self.files)

    def read(self, path: str) -> bytes | None:
        return self.files.get(path)

    def delete(self, path: str) -> bool:
        self.deleted.append(path)
        return self.files.pop(path, None) is not None


def _local(tmp: Path) -> Path:
    file = tmp / "finish.txt"
    file.write_text("1#0 10:00:00.000#nextLap#\n", encoding="utf-8")
    return file


SERVER = {
    "/r/finish.txt": "1#0 10:00:00.000#nextLap#\n",
    "/r/finish.source.txt": "device_id=main\npriority=10\n",
    "/r/finish.sources/backup/results.txt": "1#0 10:00:00.300#nextLap#\n",
    "/r/finish.sources/backup/results.source.txt": "device_id=backup\npriority=20\n",
}


def test_a_download_brings_the_sidecar_and_each_device(tmp_path):
    file = _local(tmp_path)
    log: list[str] = []
    assert sync_sources(FakeServer(SERVER), "/r/", str(file), "Download", False, log)
    assert log == []
    sub = sources_dir(file) / safe_name("ftp-", "backup")
    assert (sub / "lines.txt").read_text() == "1#0 10:00:00.300#nextLap#\n"
    assert "priority=20" in (sub / "lines.source.txt").read_text()
    read = read_stream(str(file), "crossings", 0)
    assert [(s.device_id, s.priority) for s in read.sources] == [
        ("main", 10),
        ("backup", 20),
    ]


def test_a_merge_adds_the_servers_lines_and_replaces_the_sidecar(tmp_path):
    file = _local(tmp_path)
    sub = sources_dir(file) / safe_name("ftp-", "backup")
    sub.mkdir(parents=True)
    (sub / "lines.txt").write_text("2#0 09:00:00.000#nextLap#\n")
    (sub / "lines.source.txt").write_text("device_id=backup\npriority=40\n")
    sync_sources(FakeServer(SERVER), "/r/", str(file), "Merge", False, [])
    assert (sub / "lines.txt").read_text().splitlines() == [
        "2#0 09:00:00.000#nextLap#",
        "1#0 10:00:00.300#nextLap#",
    ]
    assert "priority=20" in (sub / "lines.source.txt").read_text()


def test_merge_and_remove_keeps_the_sidecar_on_the_server_and_marks_the_copy(tmp_path):
    file = _local(tmp_path)
    server = FakeServer(SERVER)
    sync_sources(server, "/r/", str(file), "Merge+Remove", False, [])
    assert server.deleted == ["/r/finish.sources/backup/results.txt"]
    assert "/r/finish.sources/backup/results.source.txt" in server.files
    sub = sources_dir(file) / safe_name("ftp-", "backup")
    assert (sub / KEPT_NAME).is_file()
    # The marker does not make the sub-folder unreadable.
    assert read_stream(str(file), "crossings", 0).priorities
    # A later Download keeps the only copy, the server's data being gone.
    sync_sources(server, "/r/", str(file), "Download", False, [])
    assert (sub / "lines.txt").read_text() == "1#0 10:00:00.300#nextLap#\n"


def test_a_download_drops_the_ftp_folders_the_server_no_longer_has(tmp_path):
    file = _local(tmp_path)
    folder = sources_dir(file)
    gone = folder / safe_name("ftp-", "gone")
    kept = folder / safe_name("ftp-", "kept")
    own = folder / "laptop"
    for sub in (gone, kept, own):
        sub.mkdir(parents=True)
        (sub / "lines.txt").write_text("x\n")
    (kept / KEPT_NAME).write_text("kept\n")
    sync_sources(FakeServer(SERVER), "/r/", str(file), "Download", False, [])
    assert not gone.exists()
    assert kept.exists() and own.exists()


def test_a_server_with_no_sidecar_takes_the_local_one_away(tmp_path):
    file = _local(tmp_path)
    (tmp_path / "finish.source.txt").write_text("device_id=old\n")
    server = FakeServer({"/r/finish.txt": "1#0 10:00:00.000#nextLap#\n"})
    sync_sources(server, "/r/", str(file), "Download", False, [])
    assert not (tmp_path / "finish.source.txt").exists()


def test_a_listing_refused_leaves_everything_and_is_an_error(tmp_path):
    file = _local(tmp_path)
    (tmp_path / "finish.source.txt").write_text("device_id=old\n")
    sub = sources_dir(file) / safe_name("ftp-", "backup")
    sub.mkdir(parents=True)
    log: list[str] = []
    ok = sync_sources(
        FakeServer(SERVER, refuse=("/r/",)), "/r/", str(file), "Download", False, log
    )
    assert not ok
    assert (tmp_path / "finish.source.txt").exists() and sub.exists()
    assert log[0].startswith("ERROR")


def test_a_server_sub_folder_with_two_pairs_is_not_copied(tmp_path):
    file = _local(tmp_path)
    server = FakeServer(
        {
            "/r/finish.txt": "",
            "/r/finish.sources/two/a.txt": "1#",
            "/r/finish.sources/two/a.source.txt": "priority=1",
            "/r/finish.sources/two/b.txt": "2#",
            "/r/finish.sources/two/b.source.txt": "priority=2",
        }
    )
    log: list[str] = []
    assert not sync_sources(server, "/r/", str(file), "Download", False, log)
    assert not (sources_dir(file) / safe_name("ftp-", "two")).exists()
    assert any("two pairs" in line for line in log)


def test_a_data_file_without_a_sidecar_is_copied_alone(tmp_path):
    file = _local(tmp_path)
    server = FakeServer(
        {"/r/finish.txt": "", "/r/finish.sources/chips/results.txt": "3#\n"}
    )
    sync_sources(server, "/r/", str(file), "Download", False, [])
    sub = sources_dir(file) / safe_name("ftp-", "chips")
    assert (sub / "lines.txt").read_text() == "3#\n"
    assert not (sub / "lines.source.txt").exists()


def test_a_devices_sidecar_goes_when_the_servers_has_none(tmp_path):
    # An earlier sync wrote it; the server's sub-folder has its data file alone now.
    file = _local(tmp_path)
    sub = sources_dir(file) / safe_name("ftp-", "chips")
    sub.mkdir(parents=True)
    (sub / "lines.source.txt").write_text("device_id=chips\npriority=10\n")
    server = FakeServer(
        {"/r/finish.txt": "", "/r/finish.sources/chips/results.txt": "3#\n"}
    )
    sync_sources(server, "/r/", str(file), "Download", False, [])
    assert (sub / "lines.txt").read_text() == "3#\n"
    assert not (sub / "lines.source.txt").exists()
