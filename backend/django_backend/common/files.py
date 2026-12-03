"""Uploaded files (claim photos, documents, evidence, avatars) are served only through signed links.

The API is authenticated with bearer tokens, which <img> and <a> tags cannot send. So a serializer that
returns a file (only reachable by someone allowed to see the record) returns a short-lived signed URL
instead of a public /media/ path. The signature names the stored file and expires after
FILE_URL_MAX_AGE seconds; it cannot be forged or pointed at another file.

With S3 storage (USE_S3_MEDIA), the storage's own pre-signed URLs are used instead.
"""
import mimetypes
from pathlib import PurePosixPath

from django.conf import settings
from django.core import signing
from django.core.files.storage import FileSystemStorage, default_storage
from django.http import FileResponse, Http404
from django.urls import reverse
from django.views.decorators.http import require_GET

SALT = 'insurex.protected-file'


def max_age():
    return int(getattr(settings, 'FILE_URL_MAX_AGE', 600))


def protected_file_url(field_file, request=None):
    """A short-lived link to an uploaded file, or None when there is no file."""
    if not field_file or not getattr(field_file, 'name', ''):
        return None
    if not isinstance(field_file.storage, FileSystemStorage):
        return field_file.url  # S3 and similar storages sign their own URLs
    path = reverse('protected-file', args=[signing.dumps(field_file.name, salt=SALT)])
    return request.build_absolute_uri(path) if request is not None else path


@require_GET
def serve_protected_file(request, token):
    try:
        name = signing.loads(token, salt=SALT, max_age=max_age())
    except signing.BadSignature:  # also covers SignatureExpired
        raise Http404('This file link is invalid or has expired.')
    if not default_storage.exists(name):
        raise Http404('File not found.')
    filename = PurePosixPath(name).name
    content_type = mimetypes.guess_type(filename)[0] or 'application/octet-stream'
    response = FileResponse(default_storage.open(name, 'rb'), content_type=content_type,
                            as_attachment=not content_type.startswith('image/') and content_type != 'application/pdf',
                            filename=filename)
    response['Cache-Control'] = 'private, max-age=300'
    response['X-Content-Type-Options'] = 'nosniff'
    response['Content-Security-Policy'] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'"
    return response


class ProtectedFileFieldsMixin:
    """Serializer mixin: replace the listed file fields with signed links in API responses."""
    protected_file_fields = ('file',)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get('request')
        for field_name in self.protected_file_fields:
            if field_name in data:
                data[field_name] = protected_file_url(getattr(instance, field_name, None), request)
        return data
