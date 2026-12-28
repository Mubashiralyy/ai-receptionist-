"""Optional pinned multilingual DistilBERT ONNX assets, stored outside Git."""

import hashlib
import shutil
from pathlib import Path
from urllib.request import urlopen

BASE = "https://huggingface.co/onnx-community/distilbert-base-multilingual-cased-ONNX/resolve/2e7303d946cfc9194a939e02efb46824eb440379/"
CACHE = Path(__file__).resolve().parents[2] / ".local/distilbert"
EXPECTED = {
    "tokenizer.json": "bf1b59b7b11c95f194f51708d918eea378e09d05f84c0e1656dc5180e8117088",
    "onnx/model_quantized.onnx": "4fa42d6f6e7d00dd734cdff3fd55b446dec3439de3f8c2e1d162e056969be343",
}


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fetch():
    CACHE.mkdir(exist_ok=True, parents=True)
    for name, digest in EXPECTED.items():
        target = CACHE / Path(name).name
        if target.exists():
            if checksum(target) != digest:
                raise ValueError(
                    f"Unexpected file at {target}. Existing file preserved."
                )
            continue
        tmp = target.with_suffix(".pending")
        with urlopen(BASE + name, timeout=120) as source, tmp.open("wb") as out:
            shutil.copyfileobj(source, out, 1024 * 1024)
        if checksum(tmp) != digest:
            raise ValueError(f"Invalid download for {name}")
        tmp.replace(target)


if __name__ == "__main__":
    fetch()
