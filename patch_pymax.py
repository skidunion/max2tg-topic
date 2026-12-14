"""Backport PyMax PRs #120 and #117 to the pinned 2.5.0 release."""

from importlib.metadata import distribution
from pathlib import Path
from shutil import copymode
from tempfile import TemporaryDirectory


def main() -> None:
    pymax = distribution("maxapi-python")
    if pymax.version != "2.5.0":
        raise SystemExit(f"Review the PyMax compatibility patch for {pymax.version}")

    fields = {
        "sticker.py": ("time", "int"),
        "keyboards/inline.py": ("intent", "str"),
    }
    for filename, (field, annotation) in fields.items():
        path = pymax.locate_file(f"pymax/types/domain/attachments/{filename}")
        source = path.read_text(encoding="utf-8")
        original = f"    {field}: {annotation}\n"
        optional = f"    {field}: {annotation} | None = None\n"
        if source.count(original) == 1:
            # Replace the file so that uv's hard-linked package cache stays pristine.
            with TemporaryDirectory(dir=path.parent) as tmp:
                patched = Path(tmp) / path.name
                patched.write_text(source.replace(original, optional), encoding="utf-8")
                copymode(path, patched)
                patched.replace(path)
        elif source.count(optional) != 1:
            raise SystemExit(f"Unexpected definition of {field} in {path}")


if __name__ == "__main__":
    main()
