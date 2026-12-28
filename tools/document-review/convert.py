"""Convert a local document to Markdown for review. Never writes to source files."""
from argparse import ArgumentParser
from pathlib import Path

ALLOWED = {".pdf", ".docx", ".pptx", ".xlsx", ".html", ".txt"}
MAX_BYTES = 20 * 1024 * 1024


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    path = args.file.resolve(strict=True)
    if not path.is_file() or path.suffix.lower() not in ALLOWED:
        parser.error("provide a supported local document")
    if path.stat().st_size > MAX_BYTES:
        parser.error("document exceeds 20 MiB")
    try:
        from markitdown import MarkItDown
    except ImportError:
        parser.error("install the optional requirements first")
    print(MarkItDown().convert(str(path)).text_content)


if __name__ == "__main__":
    main()
