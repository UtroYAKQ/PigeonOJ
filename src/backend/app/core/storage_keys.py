"""Classification by exact internal object key, never by a URL substring."""

import re

_BLOB = re.compile(r"blobs/(public|private|inbox)/[0-9a-f]{64}")
_PRIVATE_VARIANT = re.compile(r"(blobs/(?:private|inbox)/[0-9a-f]{64})(?:[@./_-].*)")
_THUMB = re.compile(r"(blobs/public/[0-9a-f]{64})@w(?:96|192|384|640|960|1280)\.webp")


def managed_blob_kind_and_base(key: str) -> tuple[str, str]:
    if match := _BLOB.fullmatch(key):
        return match.group(1), key
    if match := _THUMB.fullmatch(key):
        return "thumbnail", match.group(1)
    if match := _PRIVATE_VARIANT.fullmatch(key):
        return "other", match.group(1)
    return "other", key
