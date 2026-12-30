"""Static files storage: WhiteNoise's compressed manifest, with ES module imports rewritten to hashed names.

Without the rewrite, `import ... from './bodyGuide.js'` inside a hashed module keeps loading the unhashed file, which
browsers and the CDN cache for hours, so a fix to an imported module did not reach shoppers until the cache expired.
"""

from whitenoise.storage import CompressedManifestStaticFilesStorage


class ModuleManifestStaticFilesStorage(CompressedManifestStaticFilesStorage):
    support_js_module_import_aggregation = True
