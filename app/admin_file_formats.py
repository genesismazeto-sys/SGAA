"""The document formats an administrator may publish in Admin -> Arquivos.

Admin files are downloadable institutional resources (forms, annexes,
spreadsheets, presentations), not request evidence: comprovantes keep
``app.comprovante_file_validation`` (PDF / PNG / JPEG).  This module owns the
admin-file extension -> MIME map and decides from the bytes alone, never from
the name or a browser-declared type, whether a file is the document its
extension claims:

* PDF, PNG and JPEG through ``app.file_validation``;
* Word, Excel and PowerPoint (OOXML) through the package rules of
  ``app.docx_validation`` with each kind's main content type: no macro-enabled
  or template package, no VBA, ActiveX, embedded OLE object or executable, no
  Excel 4.0 macro sheet, DDE link or program action, no external relationship
  but hyperlinks, no DTD, CRC-checked, bounded expansion.  An embedded Office
  package (the workbook behind a chart) is admitted only when it passes the same
  rules itself, one level deep;
* legacy Word / Excel / PowerPoint (``.doc`` / ``.xls`` / ``.ppt``) through a
  bounded Compound File reader: the kind's main stream must exist; VBA project
  storages, packaged OLE objects (``\\x01Ole10Native``, which carry arbitrary
  files) and embedded Office packages (``Package``) are refused.  Macros a
  legacy PowerPoint or a Word 6/95 file keeps inside its main stream, and Excel
  4 macro sheets of a legacy workbook, are not detected: the file is only ever
  served as an attachment, and Office opens downloaded files in Protected View;
* OpenDocument text / spreadsheet / presentation: the ODF ``mimetype`` entry
  stored first, no Basic or script folder at any depth, no encrypted package,
  no nested package, no embedded OLE object holding VBA or a packaged file,
  plus the same ZIP safety rules.

Every refusal is an ``AdminFileRejected`` with a fixed code that is also a
valid ``storage_upload_intents.rejection_code``.
"""

from __future__ import annotations

import base64
import binascii
import io
import re
import struct
import zipfile
import zlib
from xml.etree import ElementTree

from app.docx_validation import (
    DocxRejected,
    MAX_ENTRIES,
    MAX_UNCOMPRESSED_BYTES,
    validate_ooxml_package,
)
from app.file_validation import MIME_BY_EXTENSION as _MEDIA_MIME_BY_EXTENSION, detect_supported_mime

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
DOC = "application/msword"
XLS = "application/vnd.ms-excel"
PPT = "application/vnd.ms-powerpoint"
ODT = "application/vnd.oasis.opendocument.text"
ODS = "application/vnd.oasis.opendocument.spreadsheet"
ODP = "application/vnd.oasis.opendocument.presentation"

#: Extension -> MIME of every admin-file format (the media types first).
ADMIN_FILE_MIME_BY_EXTENSION = {
    **_MEDIA_MIME_BY_EXTENSION,
    "docx": DOCX, "xlsx": XLSX, "pptx": PPTX,
    "doc": DOC, "xls": XLS, "ppt": PPT,
    "odt": ODT, "ods": ODS, "odp": ODP,
}
ADMIN_FILE_MIME_TYPES = tuple(dict.fromkeys(ADMIN_FILE_MIME_BY_EXTENSION.values()))
#: The types a browser shows inline; every other admin file is served as an attachment.
INLINE_MIME_TYPES = frozenset(_MEDIA_MIME_BY_EXTENSION.values())

UNSUPPORTED_MESSAGE = (
    "Envie um arquivo PDF, PNG ou JPEG, ou um documento do Word, Excel, PowerPoint ou OpenDocument."
)
MIME_MISMATCH_MESSAGE = "A extensão não corresponde ao conteúdo do arquivo."
MALFORMED_MESSAGE = "O arquivo está vazio, protegido ou malformado."
ACTIVE_CONTENT_MESSAGE = (
    "O arquivo contém macros, objetos incorporados ou conteúdo executável, que não são aceitos. "
    "Salve-o sem macros e envie novamente."
)
EXTERNAL_CONTENT_MESSAGE = (
    "O arquivo aponta para um modelo ou objeto externo, o que não é aceito. Salve-o novamente e envie."
)
REJECTION_MESSAGES = {
    "UNSUPPORTED_FILE_TYPE": UNSUPPORTED_MESSAGE,
    "MIME_MISMATCH": MIME_MISMATCH_MESSAGE,
    "MALFORMED_FILE": MALFORMED_MESSAGE,
    "ACTIVE_CONTENT": ACTIVE_CONTENT_MESSAGE,
    "EXTERNAL_CONTENT": EXTERNAL_CONTENT_MESSAGE,
}


class AdminFileRejected(ValueError):
    """A refused admin file: a fixed ``code`` and its user-facing message."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code
        self.user_message = REJECTION_MESSAGES[code]


def mime_for_filename(filename: str) -> str | None:
    name = str(filename or "")
    extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return ADMIN_FILE_MIME_BY_EXTENSION.get(extension)


# --------------------------------------------------------------------------- OOXML

_OOXML_KINDS = {
    DOCX: ("application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml", "word"),
    XLSX: ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml", "xl"),
    PPTX: ("application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml", "ppt"),
}


#: Embedded Office packages (a chart's workbook, an embedded document): admitted only when they
#: pass these same rules themselves, one level deep.
_EMBEDDED_PACKAGE = re.compile(r"(?:^|/)embeddings/[^/]+\.(docx|xlsx|pptx)$", re.IGNORECASE)
#: Excel 4.0 macro sheets live outside VBA; DDE links and program actions start other software.
_MACRO_SHEET_PART = re.compile(r"(?:^|/)(?:macrosheets|intlmacrosheets)/", re.IGNORECASE)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _scan_xml(data: bytes, visit) -> None:
    """Stream-parse one XML part and call ``visit(local_tag, attributes, ancestors, element, event)``
    for every start and end. The values are the parsed ones -- whatever the encoding (UTF-8 or
    UTF-16) or character references -- so a check never matches raw bytes. A part that does not
    parse is MALFORMED_FILE. Each element is cleared and detached from its parent once seen, so
    memory holds only the open elements, however many siblings a part has."""
    ancestors: list[str] = []
    open_elements: list = []
    try:
        for event, element in ElementTree.iterparse(io.BytesIO(data), events=("start", "end")):
            local = _local(element.tag) if isinstance(element.tag, str) else ""
            if event == "start":
                visit(local, element.attrib, ancestors, element, event)
                ancestors.append(local)
                open_elements.append(element)
            else:
                ancestors.pop()
                open_elements.pop()
                visit(local, element.attrib, ancestors, element, event)
                element.clear()
                if open_elements:
                    # Finished siblings were detached before: this one is the parent's first child.
                    open_elements[-1].remove(element)
    except ElementTree.ParseError:
        raise AdminFileRejected("MALFORMED_FILE") from None


def _is_dde_instruction(text) -> bool:
    words = str(text or "").split()
    return bool(words) and words[0].upper() in ("DDE", "DDEAUTO")


def _ooxml_part_rules(name: str, data: bytes) -> None:
    """Excel 4.0 macro sheets, DDE links and program actions, on the parsed values of every part."""
    is_content_types = name == "[Content_Types].xml"

    # A Word field instruction that starts DDE / DDEAUTO runs another program. A complex field's
    # instruction may be split across several w:instrText runs: they are joined between the field's
    # begin and its separate / end marks (and checked once more at the end of the part).
    instruction: list[str] = []

    def visit(local, attributes, _ancestors, element, event):
        if event == "end":
            if local == "instrText":
                instruction.append(element.text or "")
            return
        if local == "fldChar":
            kind = next((str(v) for k, v in attributes.items() if _local(k) == "fldCharType"), "")
            if _is_dde_instruction("".join(instruction)):
                raise AdminFileRejected("ACTIVE_CONTENT")
            if kind in ("begin", "separate", "end"):
                instruction.clear()
        if local == "ddeLink":
            raise AdminFileRejected("ACTIVE_CONTENT")
        for key, value in attributes.items():
            lowered = str(value).strip().lower()
            if lowered.startswith("ppaction://program"):
                raise AdminFileRejected("ACTIVE_CONTENT")
            if _local(key) == "instr" and _is_dde_instruction(value):
                raise AdminFileRejected("ACTIVE_CONTENT")
            if is_content_types and _local(key) == "ContentType" and "macrosheet" in lowered:
                raise AdminFileRejected("ACTIVE_CONTENT")

    _scan_xml(data, visit)
    if _is_dde_instruction("".join(instruction)):
        raise AdminFileRejected("ACTIVE_CONTENT")


#: Cell data -- the bulk of any workbook -- carries none of the refused constructs (Excel reads DDE
#: from externalLinks, content types from [Content_Types].xml): not value-scanned, so a large valid
#: workbook verifies well inside the request time. Every other part is parsed.
_VALUE_SCANNED_EXEMPT = re.compile(r"^xl/(?:worksheets/sheet\d+|sharedStrings)\.xml$", re.IGNORECASE)


def _inspector(depth: int):
    """The admin-file rules ``validate_ooxml_package`` applies to every part it reads."""
    def inspect(name: str, data: bytes) -> None:
        if _MACRO_SHEET_PART.search(name):
            raise DocxRejected("ACTIVE_CONTENT", "")
        if name.lower().endswith((".xml", ".rels")) and not _VALUE_SCANNED_EXEMPT.search(name):
            try:
                _ooxml_part_rules(name, data)
            except AdminFileRejected as exc:
                raise DocxRejected("ACTIVE_CONTENT" if exc.code == "ACTIVE_CONTENT" else "XML_MALFORMED", "") from None
        match = _EMBEDDED_PACKAGE.search(name)
        if match and depth == 0:
            try:
                _validate_ooxml(data, ADMIN_FILE_MIME_BY_EXTENSION[match.group(1).lower()], depth=1)
            except AdminFileRejected as exc:
                code = "EXTERNAL_RELATIONSHIP" if exc.code == "EXTERNAL_CONTENT" else "ACTIVE_CONTENT"
                raise DocxRejected(code, "") from None
    return inspect


def _validate_ooxml(content: bytes, mime: str, depth: int = 0) -> None:
    main_type, folder = _OOXML_KINDS[mime]
    printer_settings = re.compile(rf"^{folder}/printerSettings/printerSettings\d+\.bin$")
    try:
        validate_ooxml_package(content, main_type, printer_settings,
                               allowed_embedded=_EMBEDDED_PACKAGE if depth == 0 else None,
                               inspect_part=_inspector(depth))
    except DocxRejected as exc:
        if exc.code == "ACTIVE_CONTENT":
            raise AdminFileRejected("ACTIVE_CONTENT") from None
        if exc.code == "EXTERNAL_RELATIONSHIP":
            raise AdminFileRejected("EXTERNAL_CONTENT") from None
        raise AdminFileRejected("MALFORMED_FILE") from None


# --------------------------------------------------------------- Compound File (legacy)

_CFB_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_FREE, _END_OF_CHAIN = 0xFFFFFFFF, 0xFFFFFFFE
_MAX_DIRECTORY_ENTRIES = 10_000
_LEGACY_MAIN_STREAMS = {
    DOC: frozenset({"worddocument"}),
    XLS: frozenset({"workbook", "book"}),
    PPT: frozenset({"powerpoint document"}),
}
#: Storage / stream names that hold a VBA project, a packaged (arbitrary) file, or an embedded
#: Office file (``Package``: it could be a macro-enabled one).
_LEGACY_ACTIVE_NAMES = frozenset({"_vba_project_cur", "_vba_project", "vba", "macros", "\x01ole10native",
                                  "package"})


def _cfb_entry_names(content: bytes) -> list[tuple[str, int]]:
    """(lower-case name, object type) of every allocated directory entry; bounded."""
    if len(content) < 512 or not content.startswith(_CFB_SIGNATURE):
        raise AdminFileRejected("MALFORMED_FILE")
    byte_order, sector_shift = struct.unpack_from("<HH", content, 0x1C)
    if byte_order != 0xFFFE or sector_shift not in (9, 12):
        raise AdminFileRejected("MALFORMED_FILE")
    sector_size = 1 << sector_shift
    fat_sector_count, first_directory = struct.unpack_from("<II", content, 0x2C)
    first_difat, difat_count = struct.unpack_from("<II", content, 0x44)
    sector_total = (len(content) - sector_size) // sector_size + (1 if (len(content) - sector_size) % sector_size else 0)
    if sector_total <= 0:
        raise AdminFileRejected("MALFORMED_FILE")

    def sector(number: int) -> bytes:
        if number >= sector_total:
            raise AdminFileRejected("MALFORMED_FILE")
        start = (number + 1) * sector_size
        return content[start:start + sector_size].ljust(sector_size, b"\x00")

    fat_sectors = [n for n in struct.unpack_from("<109I", content, 0x4C) if n not in (_FREE, _END_OF_CHAIN)]
    next_difat, seen = first_difat, set()
    for _ in range(difat_count):
        if next_difat in (_FREE, _END_OF_CHAIN) or next_difat in seen:
            break
        seen.add(next_difat)
        values = struct.unpack(f"<{sector_size // 4}I", sector(next_difat))
        fat_sectors.extend(n for n in values[:-1] if n not in (_FREE, _END_OF_CHAIN))
        next_difat = values[-1]
    # Never more allocation-table sectors than it takes to map the file: a crafted header listing
    # every sector as one would build a table of millions of entries.
    needed = -(-sector_total // (sector_size // 4)) + 1
    if not fat_sectors or len(fat_sectors) > max(fat_sector_count, 1) or len(fat_sectors) > needed:
        raise AdminFileRejected("MALFORMED_FILE")
    fat: list[int] = []
    for number in fat_sectors:
        fat.extend(struct.unpack(f"<{sector_size // 4}I", sector(number)))

    names: list[tuple[str, int]] = []
    current, visited = first_directory, set()
    while current != _END_OF_CHAIN:
        if current in visited or current >= len(fat) or len(visited) * sector_size // 128 > _MAX_DIRECTORY_ENTRIES:
            raise AdminFileRejected("MALFORMED_FILE")
        visited.add(current)
        data = sector(current)
        for offset in range(0, sector_size, 128):
            name_length, object_type = struct.unpack_from("<HB", data, offset + 0x40)
            if object_type not in (1, 2, 5):
                continue
            if name_length < 2 or name_length > 64 or name_length % 2:
                raise AdminFileRejected("MALFORMED_FILE")
            try:
                name = data[offset:offset + name_length - 2].decode("utf-16-le")
            except UnicodeDecodeError:
                raise AdminFileRejected("MALFORMED_FILE") from None
            names.append((name.lower(), object_type))
        current = fat[current]
    if not names or names[0][1] != 5:
        raise AdminFileRejected("MALFORMED_FILE")
    return names


def _validate_legacy_office(content: bytes, mime: str) -> None:
    names = _cfb_entry_names(content)
    if any(name in _LEGACY_ACTIVE_NAMES for name, _type in names):
        raise AdminFileRejected("ACTIVE_CONTENT")
    streams = {name for name, object_type in names if object_type == 2}
    if not streams & _LEGACY_MAIN_STREAMS[mime]:
        other = any(streams & main for kind, main in _LEGACY_MAIN_STREAMS.items() if kind != mime)
        raise AdminFileRejected("MIME_MISMATCH" if other else "MALFORMED_FILE")


# ------------------------------------------------------------------------ OpenDocument

_ODF_FORBIDDEN_PART = re.compile(
    r"(?:^|/)(?:Basic|Scripts)/"
    r"|\.(?:exe|dll|com|bat|cmd|scr|msi|js|jse|vbs|vbe|wsf|ps1|jar|hta|lnk|cpl)$",
    re.IGNORECASE,
)
_EXECUTABLE_SIGNATURES = (b"MZ", b"\x7fELF", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"#!")
_MAX_ENTRY_RATIO = 200


#: DDE links start other software; script and macro URLs call macros (embedded or installed).
_ODF_ACTIVE_ELEMENTS = frozenset({"dde-connection-decl", "dde-connection-decls", "dde-link", "dde-links",
                                  "dde-source", "dde-connection"})
_ODF_SCRIPT_PREFIXES = ("vnd.sun.star.script:", "vnd.sun.star.basic:", "macro:", "macro://")


def _refuse_active_ole(data: bytes) -> None:
    """An embedded OLE object: never a VBA project, a packaged file or an embedded package."""
    try:
        embedded = _cfb_entry_names(data)
    except AdminFileRejected:
        raise AdminFileRejected("ACTIVE_CONTENT") from None
    if any(name in _LEGACY_ACTIVE_NAMES for name, _type in embedded):
        raise AdminFileRejected("ACTIVE_CONTENT")


def _odf_part_rules(data: bytes) -> None:
    """On the parsed values of one ODF XML part: no DDE, no script or macro URL, no encrypted entry,
    and an OLE object stored inline (``draw:object-ole`` / ``office:binary-data``) passes the same
    Compound File check as a packaged one."""
    def visit(local, attributes, ancestors, element, event):
        if event == "start":
            if local in _ODF_ACTIVE_ELEMENTS:
                raise AdminFileRejected("ACTIVE_CONTENT")
            if local == "encryption-data":
                raise AdminFileRejected("MALFORMED_FILE")
            for key, value in attributes.items():
                if str(value).strip().lower().startswith(_ODF_SCRIPT_PREFIXES):
                    raise AdminFileRejected("ACTIVE_CONTENT")
                # An event listener naming a macro (no URL) calls an installed macro library.
                if local == "event-listener" and _local(key) == "macro-name":
                    raise AdminFileRejected("ACTIVE_CONTENT")
        elif local == "binary-data" and "object-ole" in ancestors:
            try:
                inline = base64.b64decode("".join((element.text or "").split()), validate=True)
            except (binascii.Error, ValueError):
                raise AdminFileRejected("ACTIVE_CONTENT") from None
            if not inline.startswith(_CFB_SIGNATURE):
                raise AdminFileRejected("ACTIVE_CONTENT")
            _refuse_active_ole(inline)

    _scan_xml(data, visit)


def _validate_odf(content: bytes, mime: str) -> None:
    if not content.startswith(b"PK\x03\x04"):
        raise AdminFileRejected("MALFORMED_FILE")
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except (zipfile.BadZipFile, zipfile.LargeZipFile, ValueError, OSError):
        raise AdminFileRejected("MALFORMED_FILE") from None
    with archive:
        infos = archive.infolist()
        if not infos or len(infos) > MAX_ENTRIES:
            raise AdminFileRejected("MALFORMED_FILE")
        names = [info.filename for info in infos]
        if len(set(names)) != len(names) or any(
            not name or name.startswith("/") or "\\" in name or "\x00" in name or ".." in name.split("/")
            for name in names
        ):
            raise AdminFileRejected("MALFORMED_FILE")
        if sum(info.file_size for info in infos) > MAX_UNCOMPRESSED_BYTES:
            raise AdminFileRejected("MALFORMED_FILE")
        first = infos[0]
        if first.filename != "mimetype" or first.compress_type != zipfile.ZIP_STORED:
            raise AdminFileRejected("MALFORMED_FILE")
        for info in infos:
            if info.flag_bits & 0x1:
                raise AdminFileRejected("MALFORMED_FILE")
            if info.file_size > 1024 * 1024 and info.file_size > _MAX_ENTRY_RATIO * max(info.compress_size, 1):
                raise AdminFileRejected("MALFORMED_FILE")
            if _ODF_FORBIDDEN_PART.search(info.filename):
                raise AdminFileRejected("ACTIVE_CONTENT")
        manifest = None
        for info in infos:
            if info.is_dir():
                continue
            try:
                data = archive.read(info)
            except (zipfile.BadZipFile, zlib.error, NotImplementedError, OSError, EOFError, RuntimeError):
                raise AdminFileRejected("MALFORMED_FILE") from None
            if data.startswith(_EXECUTABLE_SIGNATURES) or data.startswith(b"PK\x03\x04"):
                # An executable, or a nested package (an embedded Office file) inside the document.
                raise AdminFileRejected("ACTIVE_CONTENT")
            if data.startswith(_CFB_SIGNATURE):
                _refuse_active_ole(data)
            if info.filename.lower().endswith(".xml"):
                _odf_part_rules(data)
            if info.filename == "mimetype":
                declared = data.decode("ascii", "replace").strip()
            elif info.filename == "META-INF/manifest.xml":
                manifest = data
    if manifest is None:
        raise AdminFileRejected("MALFORMED_FILE")
    if declared != mime:
        odf_types = {ODT, ODS, ODP}
        raise AdminFileRejected("MIME_MISMATCH" if declared in odf_types else "MALFORMED_FILE")


# ----------------------------------------------------------------------------- entry

def validate_admin_file(content: bytes, mime: str) -> None:
    """Return when ``content`` is a valid document of ``mime``; raise ``AdminFileRejected``."""
    if mime not in ADMIN_FILE_MIME_TYPES:
        raise AdminFileRejected("UNSUPPORTED_FILE_TYPE")
    if not content:
        raise AdminFileRejected("MALFORMED_FILE")
    if mime in INLINE_MIME_TYPES:
        sniffed = detect_supported_mime(content)
        if sniffed is None:
            raise AdminFileRejected("MALFORMED_FILE")
        if sniffed != mime:
            raise AdminFileRejected("MIME_MISMATCH")
        return
    try:
        if mime in _OOXML_KINDS:
            _validate_ooxml(content, mime)
        elif mime in _LEGACY_MAIN_STREAMS:
            _validate_legacy_office(content, mime)
        else:
            _validate_odf(content, mime)
    except AdminFileRejected as exc:
        # A PDF or an image named as a document is a mismatch, not a damaged file.
        if exc.code == "MALFORMED_FILE" and detect_supported_mime(content) is not None:
            raise AdminFileRejected("MIME_MISMATCH") from None
        raise


__all__ = [
    "ADMIN_FILE_MIME_BY_EXTENSION",
    "ADMIN_FILE_MIME_TYPES",
    "AdminFileRejected",
    "INLINE_MIME_TYPES",
    "REJECTION_MESSAGES",
    "UNSUPPORTED_MESSAGE",
    "mime_for_filename",
    "validate_admin_file",
]
