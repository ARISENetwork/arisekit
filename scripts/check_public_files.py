"""Compare release inputs and built outputs with the public file list."""
from pathlib import Path, PurePosixPath
import argparse
import subprocess
import tarfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "toolkits/noharmkit/app/dist/tutorial-site"


def compare(label, actual, expected):
    if actual != expected:
        raise SystemExit(f"{label}: {len(actual - expected)} unexpected and {len(expected - actual)} missing paths")
    print(f"{label}: {len(actual)} files")


def check_build(path, allowed):
    if path.name.endswith(".whl"):
        with zipfile.ZipFile(path) as archive:
            paths = archive.namelist()
            metadata, = {name.split("/")[0] for name in paths if ".dist-info/" in name}
            expected = {name.removeprefix("benchmarks/") for name in allowed
                        if name.startswith(("arisekit/", "benchmarks/noharm_reference/"))}
            expected |= {metadata + "/" + name for name in
                         ("METADATA", "WHEEL", "entry_points.txt", "licenses/LICENSE", "RECORD")}
    elif path.name.endswith(".tar.gz"):
        with tarfile.open(path) as archive:
            members = archive.getmembers()
            if any(not entry.isfile() for entry in members):
                raise SystemExit("Unexpected archive entry type")
            paths = [str(PurePosixPath(entry.name).relative_to(path.name[:-7])) for entry in members]
            expected = {name for name in allowed if name.startswith(("arisekit/", "benchmarks/noharm_reference/"))}
            expected |= {".gitignore", "pyproject.toml", "README.md", "VERSION", "LICENSE", "PKG-INFO"}
    else:
        raise SystemExit("Unknown package type")
    if len(paths) != len(set(paths)):
        raise SystemExit("Duplicate archive path")
    compare(path.name, set(paths), expected)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--site", action="store_true")
    parser.add_argument("archives", type=Path, nargs="*")
    args = parser.parse_args()
    allowed = set((ROOT / "public-files.txt").read_text().splitlines())
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")[:-1]
    compare("Repository", set(tracked), allowed)
    if any((ROOT / name).is_symlink() for name in tracked):
        raise SystemExit("Unexpected link in public files")
    if args.site:
        paths = list(SITE.rglob("*"))
        if any(p.is_symlink() for p in paths):
            raise SystemExit("Unexpected link in site")
        compare("Tutorial", {p.relative_to(SITE).as_posix() for p in paths if p.is_file()},
                {"index.html", "rubric-editor/index.html", "rubric-editor.webp"})
    for path in args.archives:
        check_build(path, allowed)


if __name__ == "__main__":
    main()
