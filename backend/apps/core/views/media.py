"""Serve uploaded activity files as downloads.

Uploads stay public under MEDIA_URL because the front proxy can serve them,
but anything Django serves must download instead of rendering in the site's
origin. The route only answers when DEBUG or SERVE_MEDIA is on.
"""
from pathlib import Path
from urllib.parse import quote

from django.conf import settings
from django.http import Http404
from django.views.static import serve


def serve_media(request, path):
    """Serve one media file as an attachment when media serving is enabled."""
    if not (settings.DEBUG or settings.SERVE_MEDIA):
        raise Http404
    response = serve(request, path, document_root=settings.MEDIA_ROOT)
    filename = Path(path).name
    response["Content-Disposition"] = (
        "attachment; filename*=UTF-8''" + quote(filename)
    )
    response["X-Content-Type-Options"] = "nosniff"
    return response
