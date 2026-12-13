from django import template

register = template.Library()


@register.filter
def cld_thumb(image, width=640):
    """Resized, auto-format/quality HTTPS Cloudinary URL for a CloudinaryField.

    Blog images are uploaded at full size; serving those raw made cards load
    ~10x more bytes than they display.
    """
    if not image:
        return ""
    return image.build_url(
        width=int(width),
        crop="limit",
        quality="auto",
        fetch_format="auto",
        secure=True,
    )
