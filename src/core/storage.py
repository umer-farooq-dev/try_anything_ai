from django.contrib.staticfiles.storage import HashedFilesMixin
from whitenoise.storage import CompressedManifestStaticFilesStorage


class ThemeStaticStorage(CompressedManifestStaticFilesStorage):
    """Vendor distributions omit debug maps; all actual CSS/import URLs remain strict."""

    patterns = tuple(
        (extension, tuple(
            pattern for pattern in patterns
            if "sourceMappingURL" not in (pattern if isinstance(pattern, str) else pattern[0])
        ))
        for extension, patterns in HashedFilesMixin.patterns
    )
