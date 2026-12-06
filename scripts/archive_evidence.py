"""Archive every evidence file produced by the window (S16)."""
import argparse
import pathlib
import tarfile
import time


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default="evidence")
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)

    source = pathlib.Path(args.source)
    out = pathlib.Path(args.out or f"evidence/archive-{time.strftime('%Y%m%d')}.tar.gz")
    out.parent.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in source.rglob("*") if p.is_file() and p.suffix != ".gz")
    with tarfile.open(out, "w:gz") as archive:
        for path in files:
            archive.add(path, arcname=str(path.relative_to(source)))
    manifest = {
        "archive": str(out),
        "bytes": out.stat().st_size,
        "files": [str(p.relative_to(source)) for p in files],
        "count": len(files),
    }
    (source / "archive.json").write_text(
        __import__("json").dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    print(__import__("json").dumps(manifest, ensure_ascii=False))
    return 0 if manifest["count"] >= 5 else 1


if __name__ == "__main__":
    raise SystemExit(main())
