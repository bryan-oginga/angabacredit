from django.conf import settings


def tenant_prefixed_path(schema: str, *parts: str) -> str:
    return "/".join([settings.CLOUDINARY_FOLDER_PREFIX, schema, *parts])
