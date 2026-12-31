from whitenoise.storage import CompressedManifestStaticFilesStorage


class StaticStorage(CompressedManifestStaticFilesStorage):
    """
    Puts a fingerprint in each file name (style.4f2a.css), so browsers can keep files forever
    and still get the new version after a release. JavaScript imports are rewritten to match.
    """

    support_js_module_import_aggregation = True
