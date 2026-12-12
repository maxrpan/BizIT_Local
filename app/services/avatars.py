from io import BytesIO

from PIL import Image, ImageOps

MAX_BYTES = 5 * 1024 * 1024
FORMATS = {'image/jpeg': 'JPEG', 'image/png': 'PNG', 'image/webp': 'WEBP'}


def normalize(data, mime):
    """Keep only the pixels of a bounded, square image."""
    try:
        with Image.open(BytesIO(data), formats=[FORMATS[mime]]) as source:
            if source.width * source.height > 20_000_000 or getattr(source, 'n_frames', 1) != 1:
                raise ValueError('Выберите неподвижное фото до 20 мегапикселей.')
            oriented = ImageOps.exif_transpose(source)
            pixels = ImageOps.fit(oriented.convert('RGBA'), (256, 256), Image.Resampling.LANCZOS)
            clean = Image.new('RGBA', pixels.size)
            clean.paste(pixels)
            result = BytesIO()
            clean.save(result, format='WEBP', quality=86)
            return result.getvalue()
    except (OSError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise ValueError('Не удалось открыть фото. Выберите JPG, PNG или WebP.') from error
