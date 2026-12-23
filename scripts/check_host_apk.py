"""Compare two local debug APKs. This does not authorize either APK for device use."""
import argparse
import hashlib
import io
from pathlib import Path
from zipfile import BadZipFile, ZipFile


CLIENT = Path(__file__).resolve().parents[1] / "probes/clients"
PI_FILES = ("interface.json", "resource/pipeline/launch.json", "resource/pipeline/lobby.json")


def digest(stream):
    result = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        result.update(block)
    return result.hexdigest()


def entries(archive):
    names = archive.namelist()
    if len(names) != len(set(names)):
        raise ValueError("duplicate archive entry")
    return names


def inspect(path):
    with path.open("rb") as stream:
        sha = digest(stream)
        print(path, sha)
        with ZipFile(stream) as apk:
            names = entries(apk)
            with ZipFile(io.BytesIO(apk.read("assets/pi.zip"))) as pi:
                if {n for n in entries(pi) if not n.endswith("/")} != set(PI_FILES):
                    raise ValueError("unexpected PI files")
                for name in PI_FILES:
                    if pi.read(name) != (CLIENT / name).read_bytes():
                        raise ValueError(f"PI mismatch: {name}")
            contents = {}
            for name in names:
                with apk.open(name) as entry:
                    contents[name] = digest(entry)
    return sha, contents


def compare(first, second):
    if first.samefile(second):
        raise ValueError("need two separate files")
    left, a = inspect(first)
    right, b = inspect(second)
    if left == right:
        print("identical APK bytes and matching PI")
        return 0
    changed = sorted(n for n in a.keys() | b.keys() if a.get(n) != b.get(n))
    if changed:
        print("changed entries:", *changed)
    elif list(a) != list(b):
        print("identical entries, different ZIP order")
    else:
        print("identical entries and order, check ZIP metadata and signing block")
    return 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    args = parser.parse_args()
    try:
        raise SystemExit(compare(args.first, args.second))
    except (OSError, BadZipFile, KeyError, ValueError) as exc:
        parser.error(str(exc))
