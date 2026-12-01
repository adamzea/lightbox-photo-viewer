"""Synthetic test photos: JPG (Pillow), NEF-like and DNG files (a small TIFF
writer), and Lightroom-style XMP sidecars."""

import io
import struct

from PIL import Image

BYTE, ASCII, SHORT, LONG, RATIONAL, UNDEFINED, SRATIONAL = 1, 2, 3, 4, 5, 7, 10


def _encode(typ, value):
    if typ == ASCII:
        data = value.encode("ascii") + b"\0"
        return data, len(data)
    if typ in (BYTE, UNDEFINED):
        data = bytes(value)
        return data, len(data)
    values = value if isinstance(value, (list, tuple)) else [value]
    if typ == SHORT:
        return struct.pack("<%dH" % len(values), *values), len(values)
    if typ == LONG:
        return struct.pack("<%dI" % len(values), *values), len(values)
    if typ in (RATIONAL, SRATIONAL):
        fmt = "<II" if typ == RATIONAL else "<ii"
        return b"".join(struct.pack(fmt, n, d) for n, d in values), len(values)
    raise ValueError(typ)


class TiffBuilder:
    """Little-endian TIFF writer. Add blobs and IFDs, then finish(ifd0)."""

    def __init__(self):
        self.buf = bytearray(b"II*\x00\x00\x00\x00\x00")

    def _align(self):
        if len(self.buf) % 2:
            self.buf += b"\x00"

    def blob(self, data):
        self._align()
        offset = len(self.buf)
        self.buf += data
        return offset

    def ifd(self, entries):
        entries = sorted(entries, key=lambda e: e[0])
        self._align()
        offset = len(self.buf)
        overflow_at = offset + 2 + 12 * len(entries) + 4
        head = bytearray(struct.pack("<H", len(entries)))
        overflow = bytearray()
        for tag, typ, value in entries:
            data, count = _encode(typ, value)
            if len(data) <= 4:
                field = data.ljust(4, b"\x00")
            else:
                if (overflow_at + len(overflow)) % 2:
                    overflow += b"\x00"
                field = struct.pack("<I", overflow_at + len(overflow))
                overflow += data
            head += struct.pack("<HHI", tag, typ, count) + field
        head += struct.pack("<I", 0)
        self.buf += head + overflow
        return offset

    def finish(self, ifd0):
        struct.pack_into("<I", self.buf, 4, ifd0)
        return bytes(self.buf)


def pattern_image(size, color_left=(220, 30, 30), color_right=(30, 30, 220)):
    """Left half one color, right half another, with a green top-left marker."""
    width, height = size
    img = Image.new("RGB", size, color_left)
    img.paste(color_right, (width // 2, 0, width, height))
    img.paste((30, 200, 30), (0, 0, max(1, width // 10), max(1, height // 10)))
    return img


def jpeg_bytes(img, quality=90):
    out = io.BytesIO()
    img.save(out, "JPEG", quality=quality)
    return out.getvalue()


def make_jpeg(path, size=(600, 400), orientation=1, exif=True, img=None):
    img = img or pattern_image(size)
    kwargs = {}
    if exif:
        e = Image.Exif()
        e[0x010F] = "TestMaker"
        e[0x0110] = "TestCam 1"
        e[0x0112] = orientation
        sub = e.get_ifd(0x8769)
        sub[0x9003] = "2024:05:01 10:30:00"
        kwargs["exif"] = e.tobytes()
    img.save(path, "JPEG", quality=90, **kwargs)
    return path


def _xmp_packet(attrs=""):
    return (
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">'
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        '<rdf:Description rdf:about="" xmlns:xmp="http://ns.adobe.com/xap/1.0/" %s/>'
        '</rdf:RDF></x:xmpmeta>' % attrs
    ).encode("utf-8")


def _exif_ifd(builder, date="2024:06:02 08:15:00"):
    return builder.ifd([
        (0x829A, RATIONAL, [(1, 250)]),          # ExposureTime
        (0x829D, RATIONAL, [(28, 10)]),          # FNumber
        (0x8827, SHORT, 400),                    # ISO
        (0x9003, ASCII, date),                   # DateTimeOriginal
        (0x920A, RATIONAL, [(50, 1)]),           # FocalLength
        (0xA434, ASCII, "NIKKOR Z 50mm f/1.8 S"),  # LensModel
    ])


def make_nef(path, size=(600, 400), orientation=1, embedded_xmp=None):
    """A NEF-like TIFF: small RGB thumbnail in IFD0, full JPEG in a SubIFD."""
    full = pattern_image(size)
    thumb = full.resize((160, max(1, 160 * size[1] // size[0])))
    b = TiffBuilder()
    thumb_off = b.blob(thumb.tobytes())
    jpg = jpeg_bytes(full)
    jpg_off = b.blob(jpg)
    sub = b.ifd([
        (0x00FE, LONG, 1),
        (0x0103, SHORT, 6),
        (0x0201, LONG, jpg_off),
        (0x0202, LONG, len(jpg)),
    ])
    exif = _exif_ifd(b)
    entries = [
        (0x00FE, LONG, 1),
        (0x0100, LONG, thumb.size[0]),
        (0x0101, LONG, thumb.size[1]),
        (0x0102, SHORT, [8, 8, 8]),
        (0x0103, SHORT, 1),
        (0x0106, SHORT, 2),
        (0x010F, ASCII, "NIKON CORPORATION"),
        (0x0110, ASCII, "NIKON Z 6_2"),
        (0x0111, LONG, thumb_off),
        (0x0112, SHORT, orientation),
        (0x0115, SHORT, 3),
        (0x0116, LONG, thumb.size[1]),
        (0x0117, LONG, len(thumb.tobytes())),
        (0x014A, LONG, [sub]),
        (0x8769, LONG, exif),
    ]
    if embedded_xmp:
        entries.append((0x02BC, BYTE, _xmp_packet(embedded_xmp)))
    with open(path, "wb") as f:
        f.write(b.finish(b.ifd(entries)))
    return path


def make_dng(path, size=(64, 48), adobe_preview=False, orientation=1,
             preview_size=(600, 400), made_at="2024-05-01T12:00:00+00:00",
             embedded_xmp=None, preview_in_strip=False, exposure_in_ifd0=False):
    """A small valid DNG: RGB preview in IFD0, 16-bit RGGB CFA raw in SubIFD 1,
    and a JPEG preview in SubIFD 2 (marked as made by Lightroom when
    adobe_preview is set)."""
    width, height = size
    scene = pattern_image(size)
    pixels = scene.load()
    cfa = bytearray()
    for y in range(height):
        for x in range(width):
            r, g, bl = pixels[x, y]
            channel = (r, g, g, bl)[(y % 2) * 2 + (x % 2)]
            cfa += struct.pack("<H", channel * 16)
    small = scene.resize((32, 24))
    preview = pattern_image(preview_size)
    jpg = jpeg_bytes(preview)

    b = TiffBuilder()
    small_off = b.blob(small.tobytes())
    raw_off = b.blob(bytes(cfa))
    jpg_off = b.blob(jpg)
    raw_ifd = b.ifd([
        (0x00FE, LONG, 0),
        (0x0100, LONG, width),
        (0x0101, LONG, height),
        (0x0102, SHORT, 16),
        (0x0103, SHORT, 1),
        (0x0106, SHORT, 32803),
        (0x0111, LONG, raw_off),
        (0x0115, SHORT, 1),
        (0x0116, LONG, height),
        (0x0117, LONG, len(cfa)),
        (0x011C, SHORT, 1),
        (0x828D, SHORT, [2, 2]),                 # CFARepeatPatternDim
        (0x828E, BYTE, [0, 1, 1, 2]),            # CFAPattern RGGB
        (0xC616, BYTE, [0, 1, 2]),               # CFAPlaneColor
        (0xC617, SHORT, 1),                      # CFALayout
        (0xC61A, LONG, 0),                       # BlackLevel
        (0xC61D, LONG, 4095),                    # WhiteLevel
    ])
    if preview_in_strip:
        # The way phones (and Adobe) store DNG previews: a JPEG-compressed
        # TIFF strip (Compression 7, YCbCr), not a JPEGInterchangeFormat block.
        preview_ifd = b.ifd([
            (0x00FE, LONG, 1),
            (0x0100, LONG, preview_size[0]),
            (0x0101, LONG, preview_size[1]),
            (0x0102, SHORT, [8, 8, 8]),
            (0x0103, SHORT, 7),
            (0x0106, SHORT, 6),
            (0x0111, LONG, jpg_off),
            (0x0115, SHORT, 3),
            (0x0116, LONG, preview_size[1]),
            (0x0117, LONG, len(jpg)),
            (0x011C, SHORT, 1),
            (0x0212, SHORT, [2, 2]),                 # YCbCrSubSampling
        ])
    else:
        preview_ifd = b.ifd([
            (0x00FE, LONG, 1),
            (0x0100, LONG, preview_size[0]),
            (0x0101, LONG, preview_size[1]),
            (0x0103, SHORT, 6),
            (0x0201, LONG, jpg_off),
            (0x0202, LONG, len(jpg)),
        ])
    if exposure_in_ifd0:
        # Like phone DNGs: exposure details in IFD0 (TIFF/EP), not the EXIF IFD.
        exif = b.ifd([(0x9003, ASCII, "2024:06:02 08:15:00")])
    else:
        exif = _exif_ifd(b)
    entries = [
        (0x00FE, LONG, 1),
        (0x0100, LONG, 32),
        (0x0101, LONG, 24),
        (0x0102, SHORT, [8, 8, 8]),
        (0x0103, SHORT, 1),
        (0x0106, SHORT, 2),
        (0x010F, ASCII, "TestMaker"),
        (0x0110, ASCII, "TestCam DNG"),
        (0x0111, LONG, small_off),
        (0x0112, SHORT, orientation),
        (0x0115, SHORT, 3),
        (0x0116, LONG, 24),
        (0x0117, LONG, len(small.tobytes())),
        (0x014A, LONG, [raw_ifd, preview_ifd]),
        (0x8769, LONG, exif),
        (0xC612, BYTE, [1, 4, 0, 0]),            # DNGVersion
        (0xC613, BYTE, [1, 1, 0, 0]),            # DNGBackwardVersion
        (0xC614, ASCII, "TestMaker TestCam DNG"),  # UniqueCameraModel
        (0xC621, SRATIONAL, [(10000, 10000), (0, 10000), (0, 10000),
                             (0, 10000), (10000, 10000), (0, 10000),
                             (0, 10000), (0, 10000), (10000, 10000)]),  # ColorMatrix1
        (0xC628, RATIONAL, [(1, 1), (1, 1), (1, 1)]),  # AsShotNeutral
        (0xC65A, SHORT, 21),                     # CalibrationIlluminant1 (D65)
    ]
    if exposure_in_ifd0:
        entries += [
            (0x829A, RATIONAL, [(24999, 1000000)]),   # ExposureTime (about 1/40 s)
            (0x829D, RATIONAL, [(17, 10)]),           # FNumber
            (0x8827, SHORT, 261),                     # ISO
            (0x920A, RATIONAL, [(871, 100)]),         # FocalLength
        ]
    if adobe_preview:
        entries += [
            (0xC716, ASCII, "Adobe Photoshop Lightroom Classic"),  # PreviewApplicationName
            (0xC717, ASCII, "13.0"),                               # PreviewApplicationVersion
            (0xC71B, ASCII, made_at),                              # PreviewDateTime
        ]
    if embedded_xmp:
        entries.append((0x02BC, BYTE, _xmp_packet(embedded_xmp)))
    with open(path, "wb") as f:
        f.write(b.finish(b.ifd(entries)))
    return path


def write_sidecar(path, attrs="", body=""):
    """A Lightroom-style sidecar (no xpacket wrapper), like Lightroom writes."""
    text = (
        '<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="Adobe XMP Core 7.0-c000">\n'
        ' <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n'
        '  <rdf:Description rdf:about=""\n'
        '    xmlns:xmp="http://ns.adobe.com/xap/1.0/"\n'
        '    xmlns:tiff="http://ns.adobe.com/tiff/1.0/"\n'
        '    xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/"\n'
        '    xmlns:dc="http://purl.org/dc/elements/1.1/"\n'
        '    xmlns:lr="http://ns.adobe.com/lightroom/1.0/"\n'
        '   %s>\n'
        '   %s\n'
        '  </rdf:Description>\n'
        ' </rdf:RDF>\n'
        '</x:xmpmeta>\n' % (attrs, body)
    )
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path
