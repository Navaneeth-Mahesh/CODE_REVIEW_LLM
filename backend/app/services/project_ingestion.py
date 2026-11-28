"""Safe ingestion of loose files and ZIP archives, entirely in memory."""

import io
import stat
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from typing import BinaryIO, Iterable

from app.core.config import Settings
from app.services import file_filter

LOCKFILE_LIMIT = 4 * 1024 * 1024
MAX_EXCLUDED_LISTED = 500


class IngestionError(ValueError):
    """A problem the user can understand and fix."""


@dataclass
class IngestedFile:
    path: str
    category: str
    language: str
    size: int
    content: str

    @property
    def lines(self) -> int:
        if not self.content:
            return 0
        return self.content.count("\n") + (0 if self.content.endswith("\n") else 1)


@dataclass
class IngestionResult:
    files: dict[str, IngestedFile] = field(default_factory=dict)
    excluded: list[dict] = field(default_factory=list)
    excluded_counts: Counter = field(default_factory=Counter)
    total_bytes: int = 0

    def exclude(self, path: str, reason: str) -> None:
        self.excluded_counts[reason.split(" (")[0]] += 1
        if len(self.excluded) < MAX_EXCLUDED_LISTED:
            self.excluded.append({"path": path, "reason": reason})


class Ingestor:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.result = IngestionResult()

    def _file_limit(self, category: str) -> int:
        return LOCKFILE_LIMIT if category == "lockfile" else self.settings.max_file_kb * 1024

    def add(self, raw_path: str, size: int, read) -> None:
        """`read(limit)` returns at most `limit` bytes of the file."""
        try:
            path = file_filter.normalize_path(raw_path)
        except file_filter.UnsafePathError as exc:
            raise IngestionError(str(exc)) from exc
        reason = file_filter.exclusion_reason(path)
        if reason:
            self.result.exclude(path, reason)
            return
        category, language = file_filter.classify(path)
        limit = self._file_limit(category)
        if size > limit:
            self.result.exclude(path, f"file too large (limit {limit // 1024} KB)")
            return
        data = read(limit + 1)
        if len(data) > limit:
            self.result.exclude(path, f"file too large (limit {limit // 1024} KB)")
            return
        text = file_filter.decode_text(data)
        if text is None:
            self.result.exclude(path, "binary or non UTF-8 content")
            return
        if path in self.result.files:
            raise IngestionError(f"The upload contains the same path twice: {path}")
        if len(self.result.files) >= self.settings.max_files:
            raise IngestionError(
                f"Too many files. The limit is {self.settings.max_files} analysable files."
            )
        self.result.total_bytes += len(data)
        if self.result.total_bytes > self.settings.max_uncompressed_mb * 1024 * 1024:
            raise IngestionError(
                f"Project is larger than {self.settings.max_uncompressed_mb} MB after extraction."
            )
        self.result.files[path] = IngestedFile(path, category, language, len(data), text)

    def add_zip(self, stream: BinaryIO) -> None:
        try:
            archive = zipfile.ZipFile(stream)
            entries = archive.infolist()
        except (zipfile.BadZipFile, OSError, ValueError) as exc:
            raise IngestionError("This file is not a valid ZIP archive.") from exc
        if len(entries) > self.settings.max_files * 20:
            raise IngestionError("The archive has too many entries.")

        # Validate every entry before reading any content.
        declared = 0
        for info in entries:
            mode = info.external_attr >> 16
            try:
                file_filter.normalize_path(info.filename)
            except file_filter.UnsafePathError as exc:
                raise IngestionError(f"Unsafe archive rejected. {exc}") from exc
            if stat.S_ISLNK(mode):
                raise IngestionError(f"Unsafe archive rejected: symbolic link {info.filename!r}.")
            if info.flag_bits & 0x1:
                raise IngestionError("Password-protected archives are not supported.")
            declared += info.file_size
            if info.file_size > 1024 * 1024 and info.file_size > 200 * max(info.compress_size, 1):
                raise IngestionError("Unsafe archive rejected: suspicious compression ratio.")
        if declared > self.settings.max_uncompressed_mb * 1024 * 1024 * 10:
            raise IngestionError("Unsafe archive rejected: declared size is implausibly large.")

        for info in entries:
            if info.is_dir():
                continue

            def read(limit: int, info=info) -> bytes:
                try:
                    with archive.open(info) as handle:
                        return handle.read(limit)
                except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError, EOFError) as exc:
                    raise IngestionError(f"Could not read {info.filename!r} from the archive.") from exc

            self.add(info.filename, info.file_size, read)

    def finish(self) -> IngestionResult:
        if not self.result.files:
            raise IngestionError(
                "No analysable source files were found. Dependencies, secrets and binary files are excluded."
            )
        _strip_common_root(self.result)
        return self.result


def _strip_common_root(result: IngestionResult) -> None:
    """`repo-main/src/a.py` becomes `src/a.py` when everything shares one top folder."""
    paths: Iterable[str] = list(result.files)
    roots = {p.split("/", 1)[0] for p in paths if "/" in p}
    if len(roots) != 1 or any("/" not in p for p in paths):
        return
    prefix = roots.pop() + "/"
    result.files = {p[len(prefix):]: f for p, f in result.files.items()}
    for new_path, item in result.files.items():
        item.path = new_path
    for entry in result.excluded:
        entry["path"] = entry["path"].removeprefix(prefix)


def ingest_zip_bytes(data: bytes, settings: Settings) -> IngestionResult:
    ingestor = Ingestor(settings)
    ingestor.add_zip(io.BytesIO(data))
    return ingestor.finish()
