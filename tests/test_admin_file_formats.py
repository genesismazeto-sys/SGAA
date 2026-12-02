# coding: utf-8
"""ADMIN-FILES-01: editable document formats for Admin -> Arquivos.

Admin files are downloadable institutional resources (forms, annexes,
spreadsheets, presentations); comprovantes keep PDF / PNG / JPEG.  The detector
decides from the bytes, never from the name, and refuses macros, packaged
objects, executables, external content and mismatched extensions.  The whole
pipeline is exercised: issue -> direct upload -> verification -> create ->
listing (Tipo) -> admin Visualizar and student download, byte-identical under
the original name.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import main
from app import admin_file_formats as formats
from app.admin_file_formats import AdminFileRejected, mime_for_filename, validate_admin_file
from app.comprovante_file_validation import MIME_BY_EXTENSION as COMPROVANTE_MIME_BY_EXTENSION
from app.prod1_storage_ddl import BUSINESS_DOCUMENT_MIME_TYPES, COMPROVANTE_MIME_TYPES
from app.storage import upload_intents as intents
from tests.office_test_support import (
    LEGACY_DOC,
    LEGACY_PPT,
    LEGACY_XLS,
    MACRO_MAIN,
    STORAGE,
    STREAM,
    VALID_SAMPLES,
    make_cfb,
    make_odf,
    make_ooxml,
    replace_parts,
)
from tests.storage_s3a_support import PDF, PNG, browser_upload, declaration
from tests.test_storage_s3b_arquivos import (  # noqa: F401 -- ``env`` is a fixture
    SLOTS,
    _as_admin,
    _as_student,
    _capability,
    _create,
    _issue,
    _submission,
    _upload,
    env,
)
from tests.storage_s3b_support import STUDENT_DOWNLOAD_URL, STUDENT_VIEW_URL, VIEW_URL

ROOT = Path(__file__).resolve().parents[1]
DOCX = formats.DOCX


def _refusal(content: bytes, filename: str) -> str:
    with pytest.raises(AdminFileRejected) as refused:
        validate_admin_file(content, mime_for_filename(filename))
    return refused.value.code


# --------------------------------------------------------------------- the detector


@pytest.mark.parametrize("extension", sorted(VALID_SAMPLES))
def test_every_editable_format_is_accepted_by_its_bytes(extension):
    validate_admin_file(VALID_SAMPLES[extension](), mime_for_filename(f"anexo.{extension}"))


@pytest.mark.parametrize(("content", "filename"), [(PDF, "regulamento.pdf"), (PNG, "fluxo.png")])
def test_pdf_and_images_keep_their_rules(content, filename):
    validate_admin_file(content, mime_for_filename(filename))


@pytest.mark.parametrize("mime", ["application/msword", "application/vnd.ms-excel", "application/vnd.ms-powerpoint"])
def test_legacy_binary_office_is_not_an_admin_format(mime):
    """Owner decision 2026-12-02: DOC / XLS / PPT are deferred (their in-stream macros are undetectable)."""
    xlwt = pytest.importorskip("xlwt")
    import io

    book = xlwt.Workbook()
    book.add_sheet("Horas").write(0, 0, "Monitoria")
    buffer = io.BytesIO()
    book.save(buffer)
    for extension in ("doc", "xls", "ppt"):
        assert mime_for_filename(f"anexo.{extension}") is None
    with pytest.raises(AdminFileRejected) as refused:
        validate_admin_file(buffer.getvalue(), mime)
    assert refused.value.code == "UNSUPPORTED_FILE_TYPE"
    assert mime not in BUSINESS_DOCUMENT_MIME_TYPES


@pytest.mark.parametrize("kind", ["docx", "xlsx", "pptx"])
def test_macro_enabled_ooxml_is_refused(kind):
    assert _refusal(make_ooxml(kind, main_type=MACRO_MAIN[kind]), f"x.{kind}") == "ACTIVE_CONTENT"
    assert _refusal(make_ooxml(kind, vba_project=True), f"x.{kind}") == "ACTIVE_CONTENT"
    assert _refusal(make_ooxml(kind, ole_object=True), f"x.{kind}") == "ACTIVE_CONTENT"
    assert _refusal(make_ooxml(kind, external_link=True), f"x.{kind}") == "EXTERNAL_CONTENT"


@pytest.mark.parametrize(
    "entries",
    [
        LEGACY_DOC + [("Macros", STORAGE), ("VBA", STORAGE)],
        LEGACY_XLS + [("_VBA_PROJECT_CUR", STORAGE)],
        LEGACY_DOC + [("ObjectPool", STORAGE), ("Ole10Native", STREAM)],
        LEGACY_PPT + [("Ole10Native", STREAM)],
        LEGACY_DOC + [("ObjectPool", STORAGE), ("Package", STREAM)],
    ],
)
def test_an_embedded_ole_object_with_vba_or_a_packaged_file_is_refused(entries):
    """The Compound File reader guards OLE objects embedded in OpenDocument files."""
    with pytest.raises(AdminFileRejected) as refused:
        formats._refuse_active_ole(make_cfb(entries))
    assert refused.value.code == "ACTIVE_CONTENT"
    formats._refuse_active_ole(make_cfb([("Equation Native", STREAM)]))


def test_a_damaged_or_cyclic_compound_file_is_refused_not_followed():
    for content in (make_cfb(LEGACY_DOC)[:600], bytes(1024)):
        with pytest.raises(AdminFileRejected):
            formats._cfb_entry_names(content)
    content = bytearray(make_cfb(LEGACY_DOC))
    content[512 + 4:512 + 8] = (1).to_bytes(4, "little")  # sector 1 points to itself
    with pytest.raises(AdminFileRejected):
        formats._cfb_entry_names(bytes(content))


def test_opendocument_rules():
    assert _refusal(make_odf(formats.ODT, macro=True), "x.odt") == "ACTIVE_CONTENT"
    assert _refusal(make_odf(formats.ODT, executable=True), "x.odt") == "ACTIVE_CONTENT"
    assert _refusal(make_odf(formats.ODT, encrypted=True), "x.odt") == "MALFORMED_FILE"
    assert _refusal(make_odf(formats.ODT, mimetype_first=False), "x.odt") == "MALFORMED_FILE"
    assert _refusal(make_odf(formats.ODS), "x.odt") == "MIME_MISMATCH"


def test_excel_4_macro_sheets_dde_links_and_program_actions_are_refused():
    assert _refusal(make_ooxml("xlsx", macro_sheet=True), "x.xlsx") == "ACTIVE_CONTENT"
    assert _refusal(make_ooxml("xlsx", dde_link=True), "x.xlsx") == "ACTIVE_CONTENT"
    assert _refusal(make_ooxml("pptx", program_action=True), "x.pptx") == "ACTIVE_CONTENT"


@pytest.mark.parametrize("kind", ["docx", "pptx"])
def test_a_chart_workbook_is_admitted_when_it_passes_the_same_rules(kind):
    """Word and PowerPoint keep a chart's data as embeddings/Microsoft_Excel_Worksheet.xlsx."""
    chart = make_ooxml("xlsx")
    validate_admin_file(make_ooxml(kind, embedded={"Microsoft_Excel_Worksheet.xlsx": chart}),
                        mime_for_filename(f"x.{kind}"))
    for hostile in (make_ooxml("xlsx", vba_project=True), make_ooxml("xlsx", macro_sheet=True),
                    make_ooxml("xlsx", embedded={"inner.docx": make_ooxml("docx")}), b"MZ not a workbook"):
        content = make_ooxml(kind, embedded={"Microsoft_Excel_Worksheet.xlsx": hostile})
        assert _refusal(content, f"x.{kind}") in ("ACTIVE_CONTENT", "MALFORMED_FILE")
    assert _refusal(make_ooxml(kind, embedded={"Pacote.xlsm": chart}), f"x.{kind}") == "ACTIVE_CONTENT"


def test_an_opendocument_never_smuggles_a_package_or_a_macro():
    packaged = make_cfb([("\x01Ole10Native", STREAM), ("\x01CompObj", STREAM)])
    macro_doc = make_cfb(LEGACY_DOC + [("Macros", STORAGE)])
    for objects in ({"Object 1": packaged}, {"Object 2": macro_doc}, {"Object 3": make_ooxml("docx")}):
        assert _refusal(make_odf(formats.ODT, objects=objects), "x.odt") == "ACTIVE_CONTENT", objects
    assert _refusal(make_odf(formats.ODT, nested_macro=True), "x.odt") == "ACTIVE_CONTENT"


_TYPES = ('<?xml version="1.0" encoding="{enc}"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/xl/workbook.xml" '
          'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
          '<Override PartName="/xl/worksheets/sheet9.xml" ContentType="{macro}"/></Types>')
_DDE = '<?xml version="1.0" encoding="{enc}"?><externalLink><ddeLink ddeService="cmd" ddeTopic="calc"/></externalLink>'


@pytest.mark.parametrize("encoding", ["UTF-8", "UTF-16"])
def test_macro_sheets_and_dde_links_are_found_by_their_parsed_value(encoding):
    """The review's bypasses: a character reference or UTF-16 hides the raw bytes, never the value."""
    for macro in ("application/vnd.ms-excel.macrosheet+xml", "application/vnd.ms-excel.&#109;acrosheet+xml"):
        types = _TYPES.format(enc=encoding, macro=macro).encode(encoding.lower().replace("-", ""))
        content = replace_parts(make_ooxml("xlsx"), {"[Content_Types].xml": types,
                                                    "xl/worksheets/sheet9.xml": b"<x/>"})
        assert _refusal(content, "x.xlsx") == "ACTIVE_CONTENT", (encoding, macro)
    dde = _DDE.format(enc=encoding).encode(encoding.lower().replace("-", ""))
    content = replace_parts(make_ooxml("xlsx"), {"xl/externalLinks/externalLink1.xml": dde})
    assert _refusal(content, "x.xlsx") == "ACTIVE_CONTENT"


def test_a_program_action_is_found_through_a_character_reference():
    slide = b'<p:sld xmlns:p="urn:p" xmlns:a="urn:a"><a:hlinkClick action="ppaction://&#112;rogram"/></p:sld>'
    content = replace_parts(make_ooxml("pptx"), {"ppt/slides/slide1.xml": slide})
    assert _refusal(content, "x.pptx") == "ACTIVE_CONTENT"


def test_an_opendocument_inline_ole_dde_or_macro_url_is_refused():
    import base64

    def odt_with(content_xml: str) -> bytes:
        return replace_parts(make_odf(formats.ODT), {"content.xml": content_xml.encode("utf-8")})

    ns = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
          'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
          'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
          'xmlns:script="urn:oasis:names:tc:opendocument:xmlns:script:1.0" '
          'xmlns:xlink="http://www.w3.org/1999/xlink"')
    packaged = base64.b64encode(make_cfb([("\x01Ole10Native", STREAM)])).decode()
    clean = base64.b64encode(make_cfb([("Equation Native", STREAM)])).decode()
    inline = ('<office:document-content {ns}><draw:object-ole><office:binary-data>{data}'
              '</office:binary-data></draw:object-ole></office:document-content>')
    assert _refusal(odt_with(inline.format(ns=ns, data=packaged)), "x.odt") == "ACTIVE_CONTENT"
    validate_admin_file(odt_with(inline.format(ns=ns, data=clean)), formats.ODT)
    dde = f'<office:document-content {ns}><text:dde-connection-decl/></office:document-content>'
    assert _refusal(odt_with(dde), "x.odt") == "ACTIVE_CONTENT"
    url = (f'<office:document-content {ns}><script:event-listener '
           'xlink:href="vnd.sun.star.script:Standard.Module1.Main?language=Basic&amp;location=application"/>'
           '</office:document-content>')
    assert _refusal(odt_with(url), "x.odt") == "ACTIVE_CONTENT"


_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


@pytest.mark.parametrize("body", [
    f'<w:document {_W}><w:body><w:p><w:fldSimple w:instr=" DDEAUTO c:\\\\windows\\\\system32\\\\cmd.exe calc"/>'
    '</w:p></w:body></w:document>',
    f'<w:document {_W}><w:body><w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r>'
    '<w:r><w:instrText>DD</w:instrText></w:r><w:r><w:instrText>EAUTO cmd calc</w:instrText></w:r>'
    '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p></w:body></w:document>',
])
def test_a_word_dde_field_is_refused_even_split_across_runs(body):
    content = replace_parts(make_ooxml("docx"), {"word/document.xml": body.encode("utf-8")})
    assert _refusal(content, "x.docx") == "ACTIVE_CONTENT"


def test_an_ordinary_word_field_is_accepted():
    body = (f'<w:document {_W}><w:body><w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r>'
            '<w:r><w:instrText> PAGE </w:instrText></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>'
            '</w:p></w:body></w:document>')
    validate_admin_file(replace_parts(make_ooxml("docx"), {"word/document.xml": body.encode()}), DOCX)


def test_an_opendocument_macro_listener_is_refused():
    content = ('<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
               'xmlns:script="urn:oasis:names:tc:opendocument:xmlns:script:1.0">'
               '<script:event-listener script:macro-name="Standard.Module1.Main"/></office:document-content>')
    odt = replace_parts(make_odf(formats.ODT), {"content.xml": content.encode()})
    assert _refusal(odt, "x.odt") == "ACTIVE_CONTENT"


def test_scanning_a_large_part_keeps_memory_bounded():
    import tracemalloc

    rows = "".join(f'<row r="{i}"><c r="A{i}"><v>{i}</v></c></row>' for i in range(100_000))
    sheet = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
             + rows + "</sheetData></worksheet>").encode()
    tracemalloc.start()
    formats._ooxml_part_rules("xl/externalLinks/externalLink1.xml", sheet)
    _current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    # Detached elements: well under a quarter of the part (kept children would take ~1.5 times it).
    assert peak < len(sheet) // 4, (peak, len(sheet))


def test_cell_data_parts_are_not_value_scanned():
    """Worksheet cells and shared strings are the bulk of a workbook and carry none of the refused
    constructs (Excel reads DDE from externalLinks only): they are not parsed, so a large valid
    workbook verifies quickly."""
    assert not formats._VALUE_SCANNED_EXEMPT.search("[Content_Types].xml")
    assert not formats._VALUE_SCANNED_EXEMPT.search("xl/externalLinks/externalLink1.xml")
    assert formats._VALUE_SCANNED_EXEMPT.search("xl/worksheets/sheet12.xml")
    assert formats._VALUE_SCANNED_EXEMPT.search("xl/sharedStrings.xml")


def test_a_crafted_allocation_table_is_refused_before_it_is_built():
    import struct
    import time

    content = bytearray(make_cfb(LEGACY_DOC)) + bytes(16 * 1024 * 1024 - 2048)
    # 363 allocation-table sectors (109 in the header, 254 through two DIFAT sectors) for a file that
    # needs at most 257: the bound refuses it; an unbounded reader would build a 46k-entry table, and
    # with every sector listed, millions.
    struct.pack_into("<I", content, 0x2C, 363)
    struct.pack_into("<109I", content, 0x4C, *range(109))
    struct.pack_into("<II", content, 0x44, 1000, 2)
    struct.pack_into("<128I", content, 1001 * 512, *range(109, 236), 1001)
    struct.pack_into("<128I", content, 1002 * 512, *range(236, 363), 0xFFFFFFFE)
    started = time.perf_counter()
    with pytest.raises(AdminFileRejected):
        formats._cfb_entry_names(bytes(content))
    assert time.perf_counter() - started < 1.0


@pytest.mark.parametrize(
    ("content", "filename", "code"),
    [
        (PDF, "formulario.docx", "MIME_MISMATCH"),
        (make_ooxml("docx"), "planilha.xlsx", "MALFORMED_FILE"),
        (b"MZ\x90\x00\x03" + b"\x00" * 64, "anexo.docx", "MALFORMED_FILE"),
        (make_ooxml("docx"), "anexo.pdf", "MALFORMED_FILE"),
        (b"", "anexo.docx", "MALFORMED_FILE"),
    ],
)
def test_the_name_never_decides(content, filename, code):
    assert _refusal(content, filename) == code


@pytest.mark.parametrize("filename", ["programa.exe", "script.js", "pagina.html", "modelo.docm",
                                      "formulario.doc", "planilha.xls", "apresentacao.ppt",
                                      "atalho.gdoc", "sem-extensao"])
def test_other_types_are_unsupported(filename):
    assert mime_for_filename(filename) is None


# ---------------------------------------------------------- one list, every layer


def test_one_list_from_the_validator_to_the_schema_and_the_browser():
    assert formats.ADMIN_FILE_MIME_TYPES == BUSINESS_DOCUMENT_MIME_TYPES
    assert set(COMPROVANTE_MIME_TYPES) == set(COMPROVANTE_MIME_BY_EXTENSION.values())
    script = (ROOT / "static" / "js" / "direct-upload.js").read_text(encoding="utf-8")
    block = re.search(r"ADMIN_MIME_BY_EXTENSION = \{(.*?)\};", script, re.S).group(1)
    assert dict(re.findall(r"(\w+): '([^']+)'", block)) == formats.ADMIN_FILE_MIME_BY_EXTENSION
    comprovantes = re.search(r"var MIME_BY_EXTENSION = \{(.*?)\};", script, re.S).group(1)
    assert dict(re.findall(r"(\w+): '([^']+)'", comprovantes)) == COMPROVANTE_MIME_BY_EXTENSION
    template = (ROOT / "templates" / "admin_arquivos.html").read_text(encoding="utf-8")
    accept = re.search(r'id="admin-arquivo-input" type="file" accept="([^"]+)"', template).group(1)
    assert accept.split(",") == [f".{ext}" for ext in formats.ADMIN_FILE_MIME_BY_EXTENSION]
    for name in ("aluno_nova_requisicao.html", "aluno_requisicao_detalhe.html", "admin_requisicoes.html"):
        assert 'accept=".pdf,.png,.jpg,.jpeg"' in (ROOT / "templates" / name).read_text(encoding="utf-8"), name


def test_a_comprovante_intent_never_declares_an_editable_document():
    with pytest.raises(ValueError, match="comprovante"):
        intents.issue_intent(
            None, actor_user_id=1, purpose="comprovante", operation_id="op:1", bucket="b",
            declared_mime_type=DOCX, declared_size_bytes=10, declared_sha256="a" * 64,
            now="2026-12-02 10:00:00",
        )


# ------------------------------------------------------------------- the pipeline


def _publish(env, content: bytes, filename: str, titulo: str) -> int:
    _as_admin(env)
    submission = _submission(env)
    intent_id = _upload(env, submission, SLOTS[0], content, filename, mime_for_filename(filename))
    response = _create(env, submission, [intent_id], titulo=titulo)
    assert response.status_code == 302, getattr(response, "status_code", response)
    with main.app.app_context():
        row = main.get_db_connection().execute(
            "SELECT id, original_filename, mime_type, size_bytes FROM admin_arquivos WHERE titulo=?", (titulo,)
        ).fetchone()
    assert row is not None
    return dict(row)


def _served_bytes(env, response) -> tuple[bytes, str]:
    """Follow a signed redirect into the fake store, or take the proxied body."""
    if response.status_code == 302:
        download = env["store"].downloads[-1]
        content = env["store"].read(download["bucket"], download["key"], max_bytes=16 * 1024 * 1024)
        return content, str(download["download_name"])
    disposition = response.headers.get("Content-Disposition", "")
    return response.data, disposition


def test_a_docx_is_published_listed_as_docx_and_downloaded_intact_by_a_student(env):
    content = make_ooxml("docx")
    row = _publish(env, content, "Anexo 3 - Leitura de livro.docx", "Anexo 3 — Leitura de livro/filme")
    assert row["mime_type"] == DOCX and row["size_bytes"] == len(content)
    assert row["original_filename"] == "Anexo 3 - Leitura de livro.docx"

    page = env["client"].get("/admin/arquivos")
    assert page.status_code == 200
    assert re.search(r">\s*DOCX\s*<", page.get_data(as_text=True)), "Tipo de arquivo must read DOCX"

    view = env["client"].get(VIEW_URL.format(id=row["id"]))
    assert view.status_code == 302 and env["store"].downloads[-1]["download_name"] == "Anexo_3_-_Leitura_de_livro.docx"

    _as_student(env)
    listing = env["client"].get("/aluno/arquivos")
    assert "Anexo 3 — Leitura de livro/filme" in listing.get_data(as_text=True)
    assert re.search(r">\s*DOCX\s*<", listing.get_data(as_text=True))
    served, name = _served_bytes(env, env["client"].get(STUDENT_DOWNLOAD_URL.format(id=row["id"])))
    assert served == content and name.endswith(".docx")
    viewed, view_name = _served_bytes(env, env["client"].get(STUDENT_VIEW_URL.format(id=row["id"])))
    assert viewed == content and view_name.endswith(".docx"), "Visualizar of a DOCX downloads it under its name"


@pytest.mark.parametrize("extension", ["xlsx", "pptx", "odt", "ods", "odp"])
def test_every_other_editable_format_completes_the_pipeline(env, extension):
    content = VALID_SAMPLES[extension]()
    row = _publish(env, content, f"modelo.{extension}", f"Modelo {extension}")
    assert row["mime_type"] == mime_for_filename(f"x.{extension}")
    _as_student(env)
    served, name = _served_bytes(env, env["client"].get(STUDENT_DOWNLOAD_URL.format(id=row["id"])))
    assert served == content and name.endswith(f".{extension}")


def test_a_pdf_still_opens_inline_from_visualizar(env):
    row = _publish(env, PDF, "regulamento.pdf", "Regulamento")
    env["client"].get(VIEW_URL.format(id=row["id"]))
    assert env["store"].downloads[-1]["download_name"] is None


def test_a_macro_document_is_refused_after_upload_and_never_published(env):
    _as_admin(env)
    submission = _submission(env)
    content = make_ooxml("docx", vba_project=True)
    cap = _capability(_issue(env, submission, SLOTS[0], content, "anexo.docx", DOCX))
    browser_upload(env["store"], cap, content, DOCX)
    finalized = env["client"].post(f"/storage/upload-intents/{cap['intent_id']}/finalize")
    body = finalized.get_json()
    assert finalized.status_code == 422 and body["error"] == "ACTIVE_CONTENT", body
    assert "macros" in body["message"]


@pytest.mark.parametrize(("filename", "mime"), [
    ("programa.exe", "application/x-msdownload"),
    ("formulario.doc", "application/msword"),
    ("planilha.xls", "application/vnd.ms-excel"),
    ("apresentacao.ppt", "application/vnd.ms-powerpoint"),
])
def test_an_executable_or_a_legacy_office_file_is_refused_at_issue(env, filename, mime):
    _as_admin(env)
    submission = _submission(env)
    response = _issue(env, submission, SLOTS[0], b"\xd0\xcf\x11\xe0 not accepted", filename, mime)
    assert response.status_code in (400, 415, 422) and response.get_json()["error"] == "UNSUPPORTED_FILE_TYPE"


def test_a_docx_is_still_refused_as_a_comprovante(env):
    _as_student(env)
    page = env["client"].get("/aluno/nova_requisicao")
    from tests.storage_s3a_support import SUBMISSION_FIELD, hidden_value

    submission = hidden_value(page.data, SUBMISSION_FIELD)
    assert submission
    content = make_ooxml("docx")
    response = env["client"].post("/storage/upload-intents", json={
        "purpose": "comprovante", "submission_id": submission, "upload_slot_id": SLOTS[0],
        **declaration(content, "comprovante.docx", DOCX)})
    assert response.status_code in (400, 415, 422), response.status_code
    assert response.get_json()["error"] == "UNSUPPORTED_FILE_TYPE"
