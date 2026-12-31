from io import BytesIO

from django.core.files.base import ContentFile
from django.utils.crypto import get_random_string
from PIL import Image, ImageOps


def prepare_photo(upload, max_size=1200):
    """
    Turns any uploaded photo into a small WebP file, so pages load quickly. Re-saving also drops
    hidden data that phones add, such as the GPS position where the photo was taken.
    """
    upload.seek(0)
    image = ImageOps.exif_transpose(Image.open(upload))  # turn sideways phone photos upright
    image = image.convert("RGBA" if image.has_transparency_data else "RGB")
    image.thumbnail((max_size, max_size))
    output = BytesIO()
    image.save(output, "WEBP", quality=82)
    return ContentFile(output.getvalue(), name=f"{get_random_string(12)}.webp")
