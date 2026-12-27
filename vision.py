"""Kemiripan tampilan: pHash screenshot. Bukti pendukung (kelas 'visual'), bukan pengganti ciri persis."""
from PIL import Image, ImageDraw, ImageFont
import imagehash
import os


def phash(png):
    with Image.open(png) as im:
        return str(imagehash.phash(im.convert('RGB')))


def to_jpeg(png, jpg, width=1000, url='', captured_at=''):
    """Kecilkan screenshot untuk dossier; pita bukti URL/waktu ditambahkan setelah pHash dihitung."""
    with Image.open(png) as im:
        im = im.convert('RGB')
        if im.width > width:
            im = im.resize((width, round(im.height * width / im.width)))
        if url and captured_at:
            im = label_image(im, url, captured_at)
        im.save(jpg, 'JPEG', quality=70, optimize=True)


def label_image(im, url, captured_at):
    label = f'URL: {url}\nScreenshot: {captured_at}'
    font = ImageFont.truetype('arial.ttf', 19) if os.name == 'nt' else ImageFont.load_default()
    band = Image.new('RGB', (im.width, im.height + 56), '#ffffff')
    band.paste(im, (0, 56))
    ImageDraw.Draw(band).text((10, 5), label, fill='#111111', font=font)
    return band


def _page(seed, accent):
    im = Image.new('RGB', (640, 480), 'white')
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 640, 70), fill=accent)
    for i in range(6):
        d.rectangle((20 + (i % 3) * 205, 100 + (i // 3) * 170, 200 + (i % 3) * 205, 250 + (i // 3) * 170), fill=(seed * 40 % 255, 90, 160))
    return im


if __name__ == '__main__':
    import os
    import tempfile
    a, b = _page(1, 'gold'), _page(1, 'goldenrod')        # template sama, warna header beda
    c = Image.new('RGB', (640, 480), 'white')
    ImageDraw.Draw(c).ellipse((100, 50, 540, 430), fill='navy')  # tampilan berbeda
    paths = []
    for n, im in (('a', a), ('b', b), ('c', c)):
        p = os.path.join(tempfile.gettempdir(), f'hydra-vision-{n}.png')
        im.save(p)
        paths.append(p)
    ha, hb, hc = (imagehash.hex_to_hash(phash(p)) for p in paths)
    print('sama:', ha - hb, 'beda:', ha - hc)
    assert ha - hb < ha - hc and ha - hb <= 7
    print('ok vision')
