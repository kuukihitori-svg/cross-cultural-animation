"""Read and repackage observed Jianying JY-signature ZIP archives.

The source archive uses classic ZIP headers with ``PK`` replaced by ``JY``.
This module follows central-directory offsets, never replaces arbitrary bytes,
and does not decrypt or interpret Jianying project payloads. Container validity
does not establish acceptance by any version of the Jianying client.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
import json
import os
from pathlib import Path, PurePosixPath
import struct
from typing import Iterable, Mapping
import zlib

LOCAL = struct.Struct("<4s5H3I2H")
CENTRAL = struct.Struct("<4s6H3I5H2I")
END = struct.Struct("<4s4H2IH")
CHUNK = 4 * 1024 * 1024
LIMIT32 = 0xFFFFFFFF


class ArchiveError(ValueError):
    """The archive is malformed or uses an unsupported ZIP feature."""


def _exact(handle, size: int) -> bytes:
    value = handle.read(size)
    if len(value) != size:
        raise ArchiveError(f"Short read: expected {size}, got {len(value)}")
    return value


def _safe_name(name: str) -> str:
    path = PurePosixPath(name.replace("\\", "/"))
    if (not name or "\0" in name or path.is_absolute()
            or any(x in ("", ".", "..") or ":" in x for x in path.parts)):
        raise ArchiveError(f"Unsafe archive path: {name!r}")
    return str(path)


def _decode_name(raw: bytes, flags: int) -> str:
    # Observed Chinese names are UTF-8 even though bit 11 is unset.
    if flags & 0x800:
        return raw.decode("utf-8")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp437")


@dataclass(frozen=True)
class Entry:
    name: str
    raw_name: bytes
    version_made: int
    version_needed: int
    flags: int
    method: int
    dos_time: int
    dos_date: int
    crc32: int
    compressed_size: int
    size: int
    disk_start: int
    internal_attributes: int
    external_attributes: int
    local_offset: int
    central_extra: bytes
    comment: bytes
    local_extra: bytes = b""
    local_header: bytes = b""
    data_offset: int = 0

    def summary(self) -> dict:
        return {"name": self.name, "compressed": self.compressed_size,
                "bytes": self.size, "flags": self.flags, "method": self.method,
                "crc32": f"{self.crc32:08x}", "local_offset": self.local_offset,
                "data_offset": self.data_offset,
                "local_extra_bytes": len(self.local_extra),
                "central_extra_bytes": len(self.central_extra),
                "raw_name_hex": self.raw_name.hex()}


class Archive:
    """Strict classic-ZIP reader supporting JY and ordinary PK signatures.

    ``entries`` is in central-directory order. ``read`` verifies an entry's
    uncompressed length and CRC. ``extract`` streams without loading media into
    memory. ZIP64, encryption, multi-disk archives and data descriptors are
    explicitly rejected; none occurs in the 956-entry source archive.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path).resolve()
        self.file_size = self.path.stat().st_size
        self.entries: list[Entry] = []
        with self.path.open("rb") as handle:
            tail_size = min(self.file_size, 65535 + END.size)
            handle.seek(self.file_size - tail_size)
            tail = _exact(handle, tail_size)
            found = None
            for i in range(len(tail) - END.size, -1, -1):
                if tail[i:i + 4] not in (b"JY\x05\x06", b"PK\x05\x06"):
                    continue
                fields = END.unpack_from(tail, i)
                if i + END.size + fields[-1] == len(tail):
                    found = (i, fields)
                    break
            if found is None:
                raise ArchiveError("No complete JY/PK end-of-central-directory record")
            at, end = found
            self.signature = end[0][:2].decode("ascii")
            self.end_offset = self.file_size - tail_size + at
            _, disk, central_disk, disk_count, count, cd_size, cd_offset, comment_len = end
            if disk or central_disk or disk_count != count:
                raise ArchiveError("Multi-disk archives are not supported")
            if count == 0xFFFF or cd_size == LIMIT32 or cd_offset == LIMIT32:
                raise ArchiveError("ZIP64 is not supported")
            if cd_offset + cd_size != self.end_offset:
                raise ArchiveError("Unexpected gap/record between central directory and EOCD")
            self.comment = tail[at + END.size:at + END.size + comment_len]
            self.central_offset, self.central_size = cd_offset, cd_size
            handle.seek(cd_offset)
            central = _exact(handle, cd_size)
            cursor = 0
            for _ in range(count):
                if cursor + CENTRAL.size > len(central):
                    raise ArchiveError("Truncated central directory")
                h = CENTRAL.unpack_from(central, cursor)
                if h[0] != self.signature.encode() + b"\x01\x02":
                    raise ArchiveError("Wrong central-directory signature")
                (_, made, needed, flags, method, tm, date, crc, csize, usize,
                 nlen, xlen, clen, disk_start, iattr, eattr, offset) = h
                stop = cursor + CENTRAL.size + nlen + xlen + clen
                if stop > len(central):
                    raise ArchiveError("Truncated central-directory variable fields")
                if disk_start or csize == LIMIT32 or usize == LIMIT32 or offset == LIMIT32:
                    raise ArchiveError("ZIP64/multi-disk entry is unsupported")
                if flags & 1 or flags & 8:
                    raise ArchiveError("Encrypted ZIP/data-descriptor entries unsupported")
                if method not in (0, 8):
                    raise ArchiveError(f"Unsupported compression method {method}")
                start = cursor + CENTRAL.size
                raw_name = central[start:start + nlen]
                extra = central[start + nlen:start + nlen + xlen]
                comment = central[start + nlen + xlen:stop]
                name = _decode_name(raw_name, flags)
                _safe_name(name)
                self.entries.append(Entry(name, raw_name, made, needed, flags, method,
                                          tm, date, crc, csize, usize, disk_start, iattr,
                                          eattr, offset, extra, comment))
                cursor = stop
            if cursor != len(central):
                raise ArchiveError("Unparsed bytes after the central directory")
            if len({e.name for e in self.entries}) != len(self.entries):
                raise ArchiveError("Duplicate decoded entry names")
            completed = []
            for entry in self.entries:
                handle.seek(entry.local_offset)
                header = _exact(handle, LOCAL.size)
                h = LOCAL.unpack(header)
                if h[0] != self.signature.encode() + b"\x03\x04":
                    raise ArchiveError(f"Wrong local-header signature: {entry.name}")
                if h[1:9] != (entry.version_needed, entry.flags, entry.method,
                               entry.dos_time, entry.dos_date, entry.crc32,
                               entry.compressed_size, entry.size):
                    raise ArchiveError(f"Local/central fields disagree: {entry.name}")
                raw_name, extra = _exact(handle, h[9]), _exact(handle, h[10])
                if raw_name != entry.raw_name:
                    raise ArchiveError(f"Local/central names disagree: {entry.name}")
                data_offset = handle.tell()
                if data_offset + entry.compressed_size > cd_offset:
                    raise ArchiveError(f"Entry overlaps central directory: {entry.name}")
                completed.append(replace(entry, local_header=header + raw_name + extra,
                                         local_extra=extra, data_offset=data_offset))
            self.entries = completed
            ordered = sorted(self.entries, key=lambda e: e.local_offset)
            expected = 0
            for entry in ordered:
                if entry.local_offset != expected:
                    raise ArchiveError("Unexpected prefix, gap or overlapping local records")
                expected = entry.data_offset + entry.compressed_size
            if expected != cd_offset:
                raise ArchiveError("Unexpected bytes before central directory")
        self.by_name = {entry.name: entry for entry in self.entries}

    def _entry(self, value: str | Entry) -> Entry:
        return self.by_name[value] if isinstance(value, str) else value

    def iter_bytes(self, value: str | Entry):
        entry = self._entry(value)
        crc = total = 0
        decoder = zlib.decompressobj(-15) if entry.method == 8 else None
        with self.path.open("rb") as handle:
            handle.seek(entry.data_offset)
            remaining = entry.compressed_size
            while remaining:
                block = _exact(handle, min(CHUNK, remaining))
                remaining -= len(block)
                data = decoder.decompress(block) if decoder else block
                total += len(data)
                crc = zlib.crc32(data, crc)
                if data:
                    yield data
            if decoder:
                data = decoder.flush()
                total += len(data)
                crc = zlib.crc32(data, crc)
                if data:
                    yield data
                if not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
                    raise ArchiveError(f"Incomplete/extra raw-DEFLATE stream: {entry.name}")
        if total != entry.size or crc & LIMIT32 != entry.crc32:
            raise ArchiveError(f"Size/CRC mismatch: {entry.name}")

    def read(self, value: str | Entry) -> bytes:
        return b"".join(self.iter_bytes(value))

    def extract(self, value: str | Entry, destination: str | Path, *, overwrite=False) -> Path:
        entry = self._entry(value)
        root = Path(destination).resolve()
        target = root / _safe_name(entry.name)
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.resolve().is_relative_to(root):
            raise ArchiveError(f"Extraction target escapes destination: {entry.name}")
        if target.exists() and not overwrite:
            raise FileExistsError(target)
        partial = target.with_name(target.name + ".partial")
        try:
            with partial.open("wb") as handle:
                for block in self.iter_bytes(entry):
                    handle.write(block)
            os.replace(partial, target)
        finally:
            partial.unlink(missing_ok=True)
        return target

    def verify(self, names: Iterable[str] | None = None) -> dict:
        entries = self.entries if names is None else [self.by_name[n] for n in names]
        total = 0
        for entry in entries:
            for block in self.iter_bytes(entry):
                total += len(block)
        return {"path": str(self.path), "signature": self.signature,
                "entry_count": len(entries), "uncompressed_bytes": total,
                "all_payload_crc32_verified": True,
                "client_import_tested": False}


def _payload(value: bytes | str | Path) -> bytes:
    return value if isinstance(value, bytes) else Path(value).read_bytes()


def _copy(handle_in, handle_out, offset: int, size: int) -> None:
    handle_in.seek(offset)
    while size:
        block = _exact(handle_in, min(CHUNK, size))
        handle_out.write(block)
        size -= len(block)


def _central(entry: Entry, signature: bytes) -> bytes:
    return CENTRAL.pack(signature + b"\x01\x02", entry.version_made,
                        entry.version_needed, entry.flags, entry.method,
                        entry.dos_time, entry.dos_date, entry.crc32,
                        entry.compressed_size, entry.size, len(entry.raw_name),
                        len(entry.central_extra), len(entry.comment), 0,
                        entry.internal_attributes, entry.external_attributes,
                        entry.local_offset) + entry.raw_name + entry.central_extra + entry.comment


def repack(source: str | Path | Archive, output: str | Path, *,
           replacements: Mapping[str, bytes | str | Path] | None = None,
           additions: Mapping[str, bytes | str | Path] | None = None,
           removals: Iterable[str] = (), signature: str = "JY",
           overwrite: bool = False, verify: bool = True,
           normalize_utf8: bool = False) -> dict:
    """Rebuild a JY package or ordinary ZIP, preserving untouched compressed bytes.

    Replacement/addition values are bytes or paths to files. Existing header
    metadata (including UTF-8 names with legacy flags, extras, timestamps and
    permissions) are retained. New entries use UTF-8 flag 11 and raw DEFLATE.
    ``normalize_utf8=True`` encodes every filename as UTF-8 and sets flag 11 in
    both headers, so conventional ZIP readers decode legacy Chinese names.
    No Jianying encryption is synthesized, and no import compatibility claimed.
    """
    archive = source if isinstance(source, Archive) else Archive(source)
    output = Path(output).resolve()
    if output == archive.path:
        raise ArchiveError("Refusing to overwrite the original archive")
    if output.exists() and not overwrite:
        raise FileExistsError(output)
    if signature not in ("JY", "PK"):
        raise ArchiveError("signature must be JY or PK")
    replacements, additions = dict(replacements or {}), dict(additions or {})
    removals = set(removals)
    if (set(replacements) | removals) - archive.by_name.keys():
        raise ArchiveError("Replacement/removal name is absent from the source")
    if set(replacements) & removals or set(additions) & archive.by_name.keys():
        raise ArchiveError("Ambiguous replacement/addition/removal names")
    for name in [*replacements, *additions]:
        _safe_name(name)
    sig = signature.encode("ascii")
    output.parent.mkdir(parents=True, exist_ok=True)
    partial = output.with_name(output.name + ".partial")
    entries = []
    copied = changed = 0
    try:
        with archive.path.open("rb") as src, partial.open("wb") as dst:
            def write_payload(entry: Entry, data: bytes) -> None:
                nonlocal changed
                compressor = zlib.compressobj(9, zlib.DEFLATED, -15)
                compressed = compressor.compress(data) + compressor.flush() if entry.method == 8 else data
                offset = dst.tell()
                entry = replace(entry, crc32=zlib.crc32(data) & LIMIT32,
                                compressed_size=len(compressed), size=len(data),
                                local_offset=offset)
                if max(offset, entry.compressed_size, entry.size) >= LIMIT32:
                    raise ArchiveError("Output requires unsupported ZIP64")
                header = LOCAL.pack(sig + b"\x03\x04", entry.version_needed,
                                    entry.flags, entry.method, entry.dos_time,
                                    entry.dos_date, entry.crc32, entry.compressed_size,
                                    entry.size, len(entry.raw_name), len(entry.local_extra))
                dst.write(header + entry.raw_name + entry.local_extra)
                dst.write(compressed)
                entries.append(entry)
                changed += 1

            for entry in sorted(archive.entries, key=lambda e: e.local_offset):
                if entry.name in removals:
                    continue
                if normalize_utf8:
                    entry = replace(entry, raw_name=entry.name.encode("utf-8"),
                                    flags=entry.flags | 0x800)
                if entry.name in replacements:
                    write_payload(entry, _payload(replacements[entry.name]))
                else:
                    offset = dst.tell()
                    if offset >= LIMIT32:
                        raise ArchiveError("Output requires unsupported ZIP64")
                    if normalize_utf8:
                        dst.write(LOCAL.pack(sig + b"\x03\x04", entry.version_needed,
                                            entry.flags, entry.method, entry.dos_time,
                                            entry.dos_date, entry.crc32,
                                            entry.compressed_size, entry.size,
                                            len(entry.raw_name), len(entry.local_extra))
                                  + entry.raw_name + entry.local_extra)
                    else:
                        dst.write(sig + entry.local_header[2:])
                    _copy(src, dst, entry.data_offset, entry.compressed_size)
                    entries.append(replace(entry, local_offset=offset))
                    copied += 1
            for name, value in additions.items():
                raw_name = name.encode("utf-8")
                # Use a valid DOS date (1980-01-01); creation time is not invented.
                entry = Entry(name, raw_name, 0x0314, 20, 0x802, 8, 0, 33,
                              0, 0, 0, 0, 0, 0o100644 << 16, 0, b"", b"")
                write_payload(entry, _payload(value))
            cd_offset = dst.tell()
            for entry in entries:
                dst.write(_central(entry, sig))
            cd_size = dst.tell() - cd_offset
            if len(entries) >= 0xFFFF or max(cd_offset, cd_size) >= LIMIT32:
                raise ArchiveError("Output requires unsupported ZIP64")
            dst.write(END.pack(sig + b"\x05\x06", 0, 0, len(entries), len(entries),
                               cd_size, cd_offset, len(archive.comment)) + archive.comment)
        result = Archive(partial)
        verification = result.verify() if verify else {"all_payload_crc32_verified": False}
        os.replace(partial, output)
        if "path" in verification:
            verification["path"] = str(output)
    finally:
        partial.unlink(missing_ok=True)
    return {"output": str(output), "bytes": output.stat().st_size,
            "signature": signature, "entries": len(entries),
            "untouched_compressed_payloads_copied": copied,
            "replacement_or_addition_payloads_written": changed,
            "removed_entries": len(removals), **verification,
            "filename_utf8_flags_normalized": normalize_utf8,
            "client_import_tested": False}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    sub = parser.add_subparsers(dest="command", required=True)
    index = sub.add_parser("index")
    index.add_argument("--output", type=Path)
    sub.add_parser("verify")
    extract = sub.add_parser("extract")
    extract.add_argument("destination", type=Path)
    extract.add_argument("--name", action="append")
    extract.add_argument("--json-only", action="store_true")
    extract.add_argument("--overwrite", action="store_true")
    pack = sub.add_parser("repack")
    pack.add_argument("output", type=Path)
    pack.add_argument("--signature", choices=("JY", "PK"), default="JY")
    pack.add_argument("--replacements-json", type=Path,
                      help="JSON object mapping existing entry names to payload file paths")
    pack.add_argument("--additions-json", type=Path)
    pack.add_argument("--remove", action="append", default=[])
    pack.add_argument("--overwrite", action="store_true")
    pack.add_argument("--normalize-utf8", action="store_true")
    args = parser.parse_args()
    archive = Archive(args.archive)
    if args.command == "index":
        result = {"signature": archive.signature, "bytes": archive.file_size,
                  "entries": [entry.summary() for entry in archive.entries]}
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
            print(json.dumps({"entries": len(archive.entries), "output": str(args.output)}))
        else:
            print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.command == "verify":
        print(json.dumps(archive.verify(), ensure_ascii=False))
    elif args.command == "extract":
        names = args.name or [e.name for e in archive.entries
                              if not args.json_only or e.name.endswith((".json", ".json.bak"))]
        for name in names:
            archive.extract(name, args.destination, overwrite=args.overwrite)
        print(json.dumps({"entries": len(names), "destination": str(args.destination)}))
    else:
        replacements = json.loads(args.replacements_json.read_text()) if args.replacements_json else {}
        additions = json.loads(args.additions_json.read_text()) if args.additions_json else {}
        result = repack(archive, args.output, replacements=replacements,
                        additions=additions, removals=args.remove,
                        signature=args.signature, overwrite=args.overwrite,
                        normalize_utf8=args.normalize_utf8)
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
