"""Synthetic office documents for the admin-file format tests -- built in memory.

* ``make_ooxml(kind)``: the smallest Word / Excel / PowerPoint package of each
  kind (content types, package relationships, one main part); one keyword per
  hostile trait.
* ``make_cfb(streams)``: a minimal Compound File (the legacy ``.doc`` / ``.xls``
  / ``.ppt`` container) whose directory holds exactly the named entries.
* ``make_odf(mime)``: an OpenDocument package (``mimetype`` stored first).

No real document is used: the bytes carry institutional-looking text only.
"""
from __future__ import annotations

import io
import struct
import zipfile

from app import admin_file_formats as formats

_RELS_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_OFFICE_DOCUMENT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
_OLE_OBJECT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/oleObject"

OOXML_PARTS = {
    "docx": ("word/document.xml",
             "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
             '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
             "<w:body><w:p><w:r><w:t>Formulário de solicitação</w:t></w:r></w:p></w:body></w:document>"),
    "xlsx": ("xl/workbook.xml",
             "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml",
             '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheets/></workbook>'),
    "pptx": ("ppt/presentation.xml",
             "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
             '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"/>'),
}
MACRO_MAIN = {
    "docx": "application/vnd.ms-word.document.macroEnabled.main+xml",
    "xlsx": "application/vnd.ms-excel.sheet.macroEnabled.main+xml",
    "pptx": "application/vnd.ms-powerpoint.presentation.macroEnabled.main+xml",
}


def make_ooxml(kind: str, *, main_type: str | None = None, vba_project: bool = False,
               ole_object: bool = False, external_link: bool = False, printer_settings: bool = False,
               macro_sheet: bool = False, dde_link: bool = False, program_action: bool = False,
               embedded: dict | None = None) -> bytes:
    part, default_type, body = OOXML_PARTS[kind]
    folder = part.split("/", 1)[0]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            f'<Override PartName="/{part}" ContentType="{main_type or default_type}"/></Types>',
        )
        package.writestr(
            "_rels/.rels",
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="{_RELS_NS}">'
            f'<Relationship Id="rId1" Type="{_OFFICE_DOCUMENT}" Target="{part}"/></Relationships>',
        )
        package.writestr(part, '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + body)
        rels = []
        if external_link:
            rels.append(f'<Relationship Id="rId7" Type="{_OLE_OBJECT}" Target="https://example.test/objeto.bin"'
                        ' TargetMode="External"/>')
        if rels:
            name = part.rsplit("/", 1)[1]
            package.writestr(f"{folder}/_rels/{name}.rels",
                             f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                             f'<Relationships xmlns="{_RELS_NS}">' + "".join(rels) + "</Relationships>")
        if vba_project:
            package.writestr(f"{folder}/vbaProject.bin", b"\xd0\xcf\x11\xe0fake-vba")
        if ole_object:
            package.writestr(f"{folder}/embeddings/oleObject1.bin", b"\xd0\xcf\x11\xe0fake-ole")
        if printer_settings:
            package.writestr(f"{folder}/printerSettings/printerSettings1.bin", b"\x00\x01printer")
        if macro_sheet:
            package.writestr(f"{folder}/macrosheets/sheet1.xml", '<xm:macrosheet xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main"/>')
        if dde_link:
            package.writestr(f"{folder}/externalLinks/externalLink1.xml",
                             '<externalLink><ddeLink ddeService="cmd" ddeTopic="/c calc"/></externalLink>')
        if program_action:
            package.writestr(f"{folder}/slides/slide1.xml",
                             '<p:sld xmlns:p="urn:p" xmlns:a="urn:a" xmlns:r="urn:r"><a:hlinkClick r:id="rId2" action="ppaction://program"/></p:sld>')
        for name, inner in (embedded or {}).items():
            # The workbook behind a chart, as Word and PowerPoint store it.
            package.writestr(f"{folder}/embeddings/{name}", inner)
    return buffer.getvalue()


def replace_parts(content: bytes, parts: dict) -> bytes:
    """The same package with ``parts`` (name -> bytes) replacing or added to its entries, order kept."""
    source = zipfile.ZipFile(io.BytesIO(content))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as package:
        for info in source.infolist():
            data = parts.pop(info.filename, None)
            package.writestr(info, source.read(info) if data is None else data)
        for name, data in parts.items():
            package.writestr(name, data)
    return buffer.getvalue()


# ----------------------------------------------------------------- Compound File

_FREE, _END, _FATSECT = 0xFFFFFFFF, 0xFFFFFFFE, 0xFFFFFFFD
STORAGE, STREAM = 1, 2


def _entry(name: str, object_type: int) -> bytes:
    encoded = name.encode("utf-16-le")
    entry = bytearray(128)
    entry[0:len(encoded)] = encoded
    struct.pack_into("<HBB", entry, 0x40, len(encoded) + 2, object_type, 1)
    struct.pack_into("<III", entry, 0x44, _FREE, _FREE, _FREE)
    struct.pack_into("<I", entry, 0x74, _END)
    return bytes(entry)


def make_cfb(entries) -> bytes:
    """A v3 Compound File whose directory is Root Entry plus ``entries`` ((name, type) pairs)."""
    directory = _entry("Root Entry", 5) + b"".join(_entry(name, kind) for name, kind in entries)
    directory += b"\x00" * (-len(directory) % 512)
    directory_sectors = len(directory) // 512
    fat = [_FATSECT] + [n + 1 for n in range(1, directory_sectors)] + [_END]
    fat += [_FREE] * (128 - len(fat))
    header = bytearray(512)
    header[0:8] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    struct.pack_into("<HHHHH", header, 0x18, 0x3E, 3, 0xFFFE, 9, 6)
    struct.pack_into("<IIIIIIIII", header, 0x28, 0, 1, 1, 0, 4096, _END, 0, _END, 0)
    struct.pack_into("<109I", header, 0x4C, 0, *([_FREE] * 108))
    return bytes(header) + struct.pack("<128I", *fat) + directory


LEGACY_DOC = [("WordDocument", STREAM), ("1Table", STREAM), ("\x05SummaryInformation", STREAM)]
LEGACY_XLS = [("Workbook", STREAM), ("\x05SummaryInformation", STREAM)]
LEGACY_PPT = [("PowerPoint Document", STREAM), ("Current User", STREAM)]


# ------------------------------------------------------------------ OpenDocument

def make_odf(mime: str, *, declared: str | None = None, macro: bool = False, encrypted: bool = False,
             mimetype_first: bool = True, executable: bool = False, nested_macro: bool = False,
             objects: dict | None = None) -> bytes:
    manifest = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0">'
        f'<manifest:file-entry manifest:full-path="/" manifest:media-type="{mime}"/>'
        + ('<manifest:file-entry manifest:full-path="content.xml"><manifest:encryption-data/>'
           "</manifest:file-entry>" if encrypted else "")
        + "</manifest:manifest>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as package:
        if not mimetype_first:
            package.writestr("content.xml", '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"/>')
        package.writestr("mimetype", declared or mime, compress_type=zipfile.ZIP_STORED)
        package.writestr("META-INF/manifest.xml", manifest)
        if mimetype_first:
            package.writestr("content.xml", '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0">Orientações do estágio</office:document-content>')
        if macro:
            package.writestr("Basic/Standard/Module1.xml", "<script:module/>")
        if executable:
            package.writestr("Pictures/imagem.png", b"MZ\x90\x00 not an image")
        if nested_macro:
            package.writestr("Object 1/Basic/Standard/Module1.xml", "<script:module/>")
        for name, inner in (objects or {}).items():
            # An embedded object entry (an OLE container or a nested package).
            package.writestr(name, inner)
    return buffer.getvalue()


VALID_SAMPLES = {
    "docx": lambda: make_ooxml("docx"),
    "xlsx": lambda: make_ooxml("xlsx", printer_settings=True),
    "pptx": lambda: make_ooxml("pptx"),
    "doc": lambda: make_cfb(LEGACY_DOC),
    "xls": lambda: make_cfb(LEGACY_XLS),
    "ppt": lambda: make_cfb(LEGACY_PPT),
    "odt": lambda: make_odf(formats.ODT),
    "ods": lambda: make_odf(formats.ODS),
    "odp": lambda: make_odf(formats.ODP),
}
