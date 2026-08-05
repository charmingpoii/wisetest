import hashlib
from typing import Optional


def content_fingerprint(content: Optional[str]) -> dict[str, object]:
    encoded = (content or "").encode("utf-8")
    return {
        "sha256": hashlib.sha256(encoded).hexdigest(),
        "bytes": len(encoded),
    }


def content_change_detail(before: Optional[str], after: Optional[str]) -> dict[str, object]:
    return {
        "changed": before != after,
        "before": content_fingerprint(before),
        "after": content_fingerprint(after),
    }
