"""Documents as small offices really have them: scans, odd exports, part numbers."""

import io
import re
import shutil
import zipfile

import numpy as np
import openpyxl
import pytest
from docx import Document as DocxDocument
from docx.oxml import parse_xml
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter

import document_processor
from document_processor import (
    DocumentProcessor,
    EncryptedPDFError,
    LoaderError,
    PDFDocumentLoader,
)

W = (
    'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
    'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
)
needs_tesseract = pytest.mark.skipif(
    not (document_processor.OCR_AVAILABLE and shutil.which("tesseract") and shutil.which("pdftoppm")),
    reason="needs Tesseract and Poppler",
)


@pytest.fixture(scope="module")
def processor():
    return DocumentProcessor()


def text_of(processor, path, **kwargs):
    return "\n".join(processor.process(str(path), **kwargs).get_chunk_texts())


def page_image(*lines):
    image = Image.new("RGB", (1240, 1600), "white")
    draw = ImageDraw.Draw(image)
    for index, line in enumerate(lines):
        draw.text((120, 150 + 90 * index), line, font=ImageFont.load_default(size=46), fill="black")
    return image


def scan_pdf(*pages):
    data = io.BytesIO()
    pages[0].save(data, "PDF", save_all=True, append_images=list(pages[1:]), resolution=150)
    return PdfReader(data)


# --- Spreadsheets ---

@pytest.mark.parametrize("line_end", ["\n", "\r\n", "\r"])
def test_text_is_split_between_paragraphs(processor, tmp_path, line_end):
    paragraphs = [f"{word} first line\n{word} second line " * 4 for word in ("alpha", "bravo", "delta")]
    (tmp_path / "a.txt").write_bytes("\n\n".join(paragraphs).replace("\n", line_end).encode())
    chunks = processor.process(str(tmp_path / "a.txt")).get_chunk_texts()
    assert all(len({word for word in ("alpha", "bravo", "delta") if word in c}) == 1 for c in chunks)
    assert len(chunks) >= 3 and not any("\r" in chunk for chunk in chunks)


def test_every_sheet_is_read_and_keeps_leading_zeros(processor, tmp_path):
    book = openpyxl.Workbook()
    book.active.append(["Dept", "Budget"])
    book.active.append(["Sales", 50000])
    sheet = book.create_sheet("Inventory")
    sheet.append(["SKU", "Item"])
    sheet.append(["00932", "Copper kettle"])
    book.save(tmp_path / "book.xlsx")

    text = text_of(processor, tmp_path / "book.xlsx")

    assert "Dept: Sales, Budget: 50000" in text
    assert "Sheet Inventory, Row 1: SKU: 00932, Item: Copper kettle" in text


def test_title_above_the_table_is_not_taken_for_column_names(processor, tmp_path):
    (tmp_path / "a.csv").write_text("Report of 2026-12-01\n\nName,City\nEudora Vance,Salem\n")

    text = text_of(processor, tmp_path / "a.csv")

    assert "Report of 2026-12-01" in text
    assert "Row 1: Name: Eudora Vance, City: Salem" in text


def test_csv_saved_by_european_excel(processor, tmp_path):
    (tmp_path / "a.csv").write_bytes("Kunde;Zip;Betrag\nMüller;02139;1,50\n".encode("cp1252"))

    assert "Kunde: Müller, Zip: 02139, Betrag: 1,50" in text_of(processor, tmp_path / "a.csv")


@pytest.mark.parametrize("notes", ['"red;green;blue"', "red;green;blue", '"red;green"'])
def test_csv_with_lists_inside_a_column(processor, tmp_path, notes):
    (tmp_path / "a.csv").write_text("name,notes\n" + f"Ann,{notes}\n" * 60)
    expected = "name: Ann, notes: " + notes.strip('"')
    assert text_of(processor, tmp_path / "a.csv").count(expected) == 60


def test_csv_without_a_header_and_with_quoted_lists(processor, tmp_path):
    (tmp_path / "a.csv").write_text('Ann,"red;green;blue"\n' * 60)
    assert "Ann: Ann, red;green;blue: red;green;blue" in text_of(processor, tmp_path / "a.csv")


def test_tab_separated_file_with_json(processor, tmp_path):
    (tmp_path / "a.csv").write_text('name\tnotes\n' + 'Ann\t["red","green"]\n' * 2)
    assert "name: Ann, notes: [" in text_of(processor, tmp_path / "a.csv")


def test_csv_with_several_lines_in_a_quoted_value(processor, tmp_path):
    data = 'name,notes\n' + 'Ann,"red;green\nblue;""dark"""\n' * 60
    (tmp_path / "a.csv").write_bytes(data.encode())
    text = text_of(processor, tmp_path / "a.csv")
    assert text.count('name: Ann, notes: red;green\nblue;"dark"') == 60


def test_csv_with_line_separators_inside_a_value(processor, tmp_path):
    data = "name,notes\n" + "Ann,red\u2028green;blue\u2028black;white\n" * 2
    (tmp_path / "a.csv").write_bytes(data.encode())
    assert text_of(processor, tmp_path / "a.csv").count("name: Ann, notes: red") == 2


@pytest.mark.parametrize("table, expected", [
    ("name,notes\n" + "Ann,red;green\n" * 60, "name: Ann, notes: red;green"),
    ("item;price;tax\n" + "Nail;1,5;2,5\n" * 60, "item: Nail, price: 1,5, tax: 2,5"),
    # Values, titles, names and notes with the other separator
    ("name,notes,extra\n" + "Ann,red;green,x\n" * 2 + "Cat,red;green;blue\nDog,red;green;blue;yellow\n",
     "name: Dog, notes: red;green;blue;yellow"),
    ("name,notes\nAnn;Smith\n" + "Bob,red;green\n" * 3, "name: Bob, notes: red;green"),
    ("Acme, Berlin\nReport, 2026\nitem;price;tax\n" + "Nail;1,5;2\n" * 30 + "Bolt;2,5;3,5\n" * 30,
     "item: Nail, price: 1,5, tax: 2"),
    ("Acme, Berlin\nReport, 2026\nitem;code;price\n" + "Nail;02139;1,5\n" * 60,
     "item: Nail, code: 02139, price: 1,5"),
    ("See Bob, Ann\nAsk Joe, Jim, or Al\nby mail, please\n" * 25 + "Name;Amount\n" + "Ann;123\n" * 60,
     "Name: Ann, Amount: 123"),
    ("Acme, Berlin, Germany\nReport, 2026\nitem;code;price\n" + "Nail;02139;1,5\n" * 60,
     "item: Nail, code: 02139, price: 1,5"),
    ("item;price;tax\n" + "Nail;5;2\n" * 20 + "Sum, net, in EUR\n", "item: Nail, price: 5, tax: 2"),
    ("Acme, Berlin\nReport, 2026\nitem;price, net;tax\n" + "Nail;1,5;2,5\n" * 10,
     "item: Nail, price, net: 1,5, tax: 2,5"),
    ("item;price;tax\n" + "Nail;1,5;2,5\n" * 50 + "Note: in EUR, net\n" + "Bolt;2,5;3,5\n" * 50,
     "item: Bolt, price: 2,5, tax: 3,5"),
    ("See Bob, Ann\nAsk Joe, Jim, or Al\nby mail, please\nName;Amount\nAnn;123\nJoe;5\n",
     "Name: Ann, Amount: 123"),
    ("item;price;tax\n" + "Nail;1,5;2,5\n" * 60 + "Bolt;2,5;3,5;note\n" * 2, "item: Nail, price: 1,5, tax: 2,5"),
    ("item;price;note\n" + "Nail;1,50;ok\n" * 59 + "Bolt;2,50;ok;extra\n" * 2,
     "item: Nail, price: 1,50, note: ok"),
    ('name,notes\nAnn,ok\nBob,ok\n"Cat;Smith;Jones"\n' + "Dog,red;green;blue\n" * 4,
     "name: Dog, notes: red;green;blue"),
    ('"Report, 2026"\nitem;price,net;tax\n' + "Nail;1,5;2\n" * 60, "item: Nail, price,net: 1,5, tax: 2"),
    ("Report, 2026\nitem;price,net;tax\n" + 'Nail;"1,5 ""EUR""";2\n' * 60,
     'item: Nail, price,net: 1,5 "EUR", tax: 2'),
    ('"Report; Q1"\nitem;price, net;tax\n' + "Nail;1,50;2\n" * 60, "item: Nail, price, net: 1,50, tax: 2"),
    ('"Report, 2026"\nname,notes\n' + 'Ann,"red;green;blue"\n' * 60, "name: Ann, notes: red;green;blue"),
    ("Report, 2026\nitem;size, mm;note\n" + 'Nail;10;"red, green" \n' * 60,
     "item: Nail, size, mm: 10, note: red, green"),
    ("Report, 2026\nitem;size, mm;note\n" + 'Nail;10;"red\nblue, green"\n' * 60,
     "item: Nail, size, mm: 10, note: red\nblue, green"),
    ("name,notes\n" + 'Ann,"a|b|c|d;e;f"\n' * 60, "name: Ann, notes: a|b|c|d;e;f"),
    ("Report, 2026\nitem;size, mm;note;price\n" + "Nail;10;ok;1,50\n" * 60,
     "item: Nail, size, mm: 10, note: ok, price: 1,50"),
    ("Report, 2026\nitem;price,net;tax\n" + 'Nail;"1,5 ";2\n' * 60, "item: Nail, price,net: 1,5, tax: 2"),
    ("a,b,c,d,e,f,g,h;i,j;k,l\n" + '1,2,3,4,5,6,7,x;a,b;y,"a,b"\n' * 60, "a: 1, b: 2, c: 3"),
    ("id\ta\tb\tc\tname\tprice, eur\n" + '1\tx\tx\tx\ta,"b\t5"\n' + "2\tx\tx\tx\tok\t1,5\n" * 59,
     "id: 2, a: x, b: x, c: x, name: ok, price, eur: 1,5"),
    ("item;code;price, net;currency\n" + '"Bolt; M8";02139;1,50;EUR\n' * 60,
     "item: Bolt; M8, code: 02139, price, net: 1,50, currency: EUR"),
    ("name,tags;more,team,city\n" + '"Smith, John",red;green,sales,Boston\n' * 60,
     "name: Smith, John, tags;more: red;green, team: sales, city: Boston"),
    ("id\ta\tb\tc\tname\tprice, eur\n" + '1\tx\tx\tx\ta,"b\t5"\n' * 60, "id: 1, a: x, b: x, c: x, name: a"),
    ("Report, 2026\ncode;price, net;tax\n" + ';"1,50";2\n' * 60, "price, net: 1,50, tax: 2"),
    ("Report, 2026\nitem;price, net;note\n" + '"Bolt; M8";1,50;ok\n' * 60,
     "item: Bolt; M8, price, net: 1,50, note: ok"),
    ("Report; 2026\nname,tags;more\n" + '"Smith, John",red;green\n' * 60,
     "name: Smith, John, tags;more: red;green"),
    # Quotation marks that don't enclose a value
    ("id\tcol1\tcol2\n1\ta,\"b\t1,5\n2\tok\t2,5\n3\tok\t3,5\n4\tok\tc\",d\n5\ta,b\t5,5\n",
     "id: 2, col1: ok, col2: 2,5"),
    ("name,notes\n" + 'Ann;Smith,"5"" pipe"\n' * 3, 'name: Ann;Smith, notes: 5" pipe'),
    ("name,notes\n" + 'Ann;5" pipe,"6"";ok"\n' * 3, 'name: Ann;5" pipe, notes: 6";ok'),
    ("size;text\n" + '5", galvanized;a,b\n' * 3, 'size: 5", galvanized, text: a,b'),
    ("size;text\n" + '5" pipe;a, b\n' * 60, 'size: 5" pipe, text: a, b'),
    # A space after the closing quotation mark
    ("name,notes\n" + 'Ann,"red;green;blue" \n' * 2 + 'Bob,"red;green;blue,tag" \n' * 2,
     "name: Bob, notes: red;green;blue,tag"),
    ("id;text\n" + "1;yes, no\n" * 40 + "2;a, b, c\n" * 40, "id: 2, text: a, b, c"),
])
def test_csv_separator(processor, tmp_path, table, expected):
    (tmp_path / "a.csv").write_bytes(table.encode())
    assert expected in text_of(processor, tmp_path / "a.csv")


def test_csv_with_long_notes_above_the_table(processor, tmp_path):
    (tmp_path / "a.csv").write_text("Report\n" * 2000 + "Name;Amount\nAnn;123\n")
    assert "Name: Ann, Amount: 123" in text_of(processor, tmp_path / "a.csv")


def test_csv_row_longer_than_its_column_names(processor, tmp_path):
    (tmp_path / "a.csv").write_text('Name,City\n"Renn, Tobias",Dayton,extra\n')

    assert "Name: Renn, Tobias, City: Dayton, Column 3: extra" in text_of(processor, tmp_path / "a.csv")


def test_table_with_an_empty_corner(processor, tmp_path):
    (tmp_path / "a.csv").write_text(",Amount\nSalem,410\nDayton,82\n")

    assert "Column 1: Dayton, Amount: 82" in text_of(processor, tmp_path / "a.csv")


# --- Word ---

def test_word_text_outside_the_main_paragraphs(processor, tmp_path):
    doc = DocxDocument()
    doc.sections[0].header.paragraphs[0].text = "Matter No. GR-2026-0457"
    doc.add_paragraph("Before the table")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Senior consultant"
    table.cell(0, 1).text = "$215"
    table.cell(0, 1).add_table(1, 1).cell(0, 0).text = "Surcharge $48"
    paragraph = doc.add_paragraph("After the table ")._p
    paragraph.append(parse_xml(f'<w:ins {W}><w:r><w:t>inserted</w:t></w:r></w:ins>'))
    paragraph.append(parse_xml(f'<w:del {W}><w:r><w:delText>deleted</w:delText></w:r></w:del>'))
    box = '<w:txbxContent><w:p><w:r><w:t>In a box</w:t></w:r></w:p></w:txbxContent>'
    paragraph.append(parse_xml(
        f'<w:r {W}><mc:AlternateContent><mc:Choice Requires="wps">{box}</mc:Choice>'
        f'<mc:Fallback>{box}</mc:Fallback></mc:AlternateContent></w:r>'
    ))
    doc.save(tmp_path / "a.docx")

    text = text_of(processor, tmp_path / "a.docx", ocr_mode="skip")

    assert "GR-2026-0457" in text
    assert "Senior consultant\t$215 Surcharge $48" in text
    assert text.index("Before the table") < text.index("$215") < text.index("After the table inserted")
    assert "deleted" not in text
    assert text.count("In a box") == 1


def test_word_footnotes(processor, tmp_path):
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part

    doc = DocxDocument()
    doc.add_paragraph("Fees apply")
    notes = f'<w:footnotes {W}><w:footnote><w:p><w:r><w:t>Except Tamarack</w:t></w:r></w:p></w:footnote></w:footnotes>'
    part = Part(
        PackURI("/word/footnotes.xml"),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml",
        notes.encode(), doc.part.package,
    )
    doc.part.relate_to(
        part, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes"
    )
    doc.save(tmp_path / "a.docx")

    assert "Except Tamarack" in text_of(processor, tmp_path / "a.docx", ocr_mode="skip")


def test_word_merged_cell_is_not_repeated(processor, tmp_path):
    doc = DocxDocument()
    table = doc.add_table(rows=1, cols=3)
    table.cell(0, 0).merge(table.cell(0, 2)).text = "Merged"
    doc.save(tmp_path / "a.docx")

    assert text_of(processor, tmp_path / "a.docx", ocr_mode="skip").count("Merged") == 1


# --- Other formats ---

def test_web_page_needs_no_download(processor, tmp_path):
    (tmp_path / "a.html").write_text(
        "<title>Hours</title><style>p{}</style><p>The <b>Salt</b>marsh branch</p>"
        "<table><tr><td>Mon</td><td>7:45</td></tr></table><script>var a</script>"
    )

    assert text_of(processor, tmp_path / "a.html") == "Hours\nThe Saltmarsh branch\nMon\t7:45"


def test_windows_text_keeps_its_punctuation(processor, tmp_path):
    (tmp_path / "a.txt").write_bytes("Café — “Noiret”".encode("cp1252"))
    (tmp_path / "b.txt").write_bytes("Zoë — Łódź".encode("utf-16"))

    assert text_of(processor, tmp_path / "a.txt") == "Café — “Noiret”"
    assert text_of(processor, tmp_path / "b.txt") == "Zoë — Łódź"


# --- Files that can't be read are explained ---

@pytest.mark.parametrize("table, expected", [
    # One row with a remark far to the right
    ("Name,City,Pay\n" + "Ann,Ohio,5\n" * 4 + "Bob,Iowa,7,see,also,the,other,file,ok\n",
     "Name: Ann, City: Ohio, Pay: 5"),
    # A title of several cells, also above years
    ("Payroll report,2026,Final\nName,City,Pay,Tax,Hours,Dept,Role,ID\n" + "Ann,Ohio,5,1,40,IT,Lead,7\n" * 3,
     "Name: Ann, City: Ohio, Pay: 5"),
    ("Payroll report,Europe,Final\nName,2020,2021,2022,2023,2024,2025,2026\n" + "Ann,1,2,3,4,5,6,7\n" * 3,
     "Name: Ann, 2020: 1, 2021: 2"),
    ("Company:,Acme,Date:,2026\nName,City,Pay,Tax,Hours,Dept,Role,ID\nAnn,Ohio,5,1,40,IT,Lead,7\n",
     "Name: Ann, City: Ohio, Pay: 5"),
    ("Report,2026\nAuthor,Alice\nName,City,Pay,Dept,Role\nAnn,Ohio,5,IT,Lead\n",
     "Name: Ann, City: Ohio, Pay: 5"),
    ("Payroll report,2026,Final\nName,City,Pay,Tax,Hours,Dept,Role,ID\n" + "Ann,Ohio,5,,,,,\n" * 3,
     "Name: Ann, City: Ohio, Pay: 5"),
    ("Company,Acme,2026\nReport,Payroll,Final\nName,City,Pay,Tax,Hours,Dept,Role,ID\n"
     "Ann,Ohio,5,1,40,IT,Lead,7\n" + "Bob,Iowa,7,,,,,\n" * 5, "Name: Ann, City: Ohio, Pay: 5"),
    ("Company,Acme,2026\n" * 5 + "Name,City,Pay,Tax,Hours,Dept,Role,ID\n" + "Ann,Ohio,5,1,40,IT,Lead,7\n" * 3,
     "Name: Ann, City: Ohio, Pay: 5"),
    # A column without a name
    ("Name,City,\nAnn,,5\nBob,,7\n", "Name: Ann, Column 3: 5"),
    # Most cells empty
    ("Payroll report,Final\nName,City,Pay,Tax,Hours,Dept,Role,ID\n" + "Ann,,5,,,,,\n" * 9,
     "Name: Ann, Pay: 5"),
])
def test_column_names_are_found(processor, tmp_path, table, expected):
    (tmp_path / "a.csv").write_text(table)
    assert expected in text_of(processor, tmp_path / "a.csv")


@pytest.mark.parametrize("name", ["a.txt", "a.pdf", "a.docx", "a.xlsx", "a.csv", "a.jpg"])
def test_empty_file(processor, tmp_path, name):
    (tmp_path / name).touch()

    with pytest.raises(LoaderError, match="empty"):
        processor.process(str(tmp_path / name))


def test_damaged_and_locked_office_files(processor, tmp_path):
    (tmp_path / "a.docx").write_bytes(b"PK\x03\x04 cut off")
    (tmp_path / "b.xlsx").write_bytes(bytes.fromhex("d0cf11e0a1b11ae1") + bytes(600))

    with pytest.raises(LoaderError, match="damaged"):
        processor.process(str(tmp_path / "a.docx"))
    with pytest.raises(LoaderError, match="password-protected"):
        processor.process(str(tmp_path / "b.xlsx"))


# --- PDF ---

def typed_pdf(tmp_path, user_password):
    """A PDF with typed text, locked with the given password."""
    writer = PdfWriter()
    page = writer.add_blank_page(612, 792)
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 72 700 Td (The Everglade account holds eighteen thousand dollars as of today) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({
        NameObject("/F1"): DictionaryObject({
            NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
    })})
    writer.encrypt(user_password, "owner")
    path = tmp_path / "typed.pdf"
    writer.write(path)
    return path


def test_pdf_that_only_restricts_printing_is_read(processor, tmp_path):
    assert "Everglade" in text_of(processor, typed_pdf(tmp_path, ""))


def test_pdf_that_needs_a_password_is_refused(processor, tmp_path):
    with pytest.raises(EncryptedPDFError):
        processor.process(str(typed_pdf(tmp_path, "secret")))


def mixed_pdf(tmp_path):
    """A typed cover page and a scanned page."""
    writer = PdfWriter(clone_from=typed_pdf(tmp_path, ""))
    writer.add_page(scan_pdf(page_image("Osterhaus contract", "Penalty 2750 dollars")).pages[0])
    writer.write(tmp_path / "mixed.pdf")
    return tmp_path / "mixed.pdf"


def test_only_the_scanned_pages_of_a_mixed_pdf_go_to_ocr(processor, tmp_path, monkeypatch):
    pages = []
    monkeypatch.setattr(document_processor, "OCR_AVAILABLE", True)
    monkeypatch.setattr(
        PDFDocumentLoader, "_ocr_page",
        staticmethod(lambda _path, page: pages.append(page) or "Scanned words"),
    )

    text = text_of(processor, mixed_pdf(tmp_path))

    assert pages == [2]
    assert "Everglade" in text and "Scanned words" in text
    assert "Scanned words" not in text_of(processor, mixed_pdf(tmp_path), ocr_mode="skip")


def test_unread_scanned_page_is_reported(processor, tmp_path, monkeypatch):
    def fail(_path, _page):
        raise RuntimeError("timeout")

    monkeypatch.setattr(document_processor, "OCR_AVAILABLE", True)
    monkeypatch.setattr(PDFDocumentLoader, "_ocr_page", staticmethod(fail))

    document = processor.process(str(mixed_pdf(tmp_path)))

    assert document.metadata["extraction_warning"] == "Scanned pages that could not be read: 2."
    assert "Everglade" in document.get_chunk_texts()[0]


# --- Real OCR ---

@needs_tesseract
def test_scanned_pages_sideways_and_behind_a_cover(processor, tmp_path):
    assert "Osterhaus" in text_of(processor, mixed_pdf(tmp_path))

    lines = ["Equipment rental contract", "Renter: Quillfeather Bakery", "Return it to the warehouse"]
    page_image(*lines).rotate(90, expand=True).save(tmp_path / "side.jpg")
    assert "Quillfeather" in text_of(processor, tmp_path / "side.jpg")


@needs_tesseract
def test_every_page_of_a_fax(processor, tmp_path):
    pages = [page_image("Sender Fennimore"), page_image("Allergy cashew nuts"), page_image("")]
    pages[0].save(tmp_path / "fax.tiff", save_all=True, append_images=pages[1:])

    document = processor.process(str(tmp_path / "fax.tiff"))

    text = "\n".join(document.get_chunk_texts())
    assert "Fennimore" in text and "cashew" in text
    assert "1 of 3 pages" in document.metadata["extraction_warning"]


@needs_tesseract
def test_scan_pasted_into_word(processor, tmp_path):
    page_image("Received by Clementine").save(tmp_path / "scan.png")
    doc = DocxDocument()
    doc.add_picture(str(tmp_path / "scan.png"))
    doc.save(tmp_path / "a.docx")

    assert "Clementine" in text_of(processor, tmp_path / "a.docx")


@needs_tesseract
def test_picture_without_text_is_reported(processor, tmp_path):
    Image.new("RGB", (900, 900), "green").save(tmp_path / "a.jpg")

    document = processor.process(str(tmp_path / "a.jpg"))

    assert document.metadata["extraction_warning"] == document_processor.NO_TEXT_WARNING


def screenshot(background, colours, size):
    """A program window with text in several colours, one per row."""
    image = Image.new("RGB", (1280, 700), background)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size)
    words = "invoice payment customer delivery contract balance meeting report".split()
    for row in range(24):
        draw.text((40, 20 + row * 27), " ".join(words[row % 8:] + words[:row % 8]), font=font,
                  fill=colours[row % len(colours)])
    return image, 24 * len(words)


@needs_tesseract
@pytest.mark.parametrize("background, colours", [
    ((31, 31, 31), [(150, 150, 150), (206, 145, 120), (86, 156, 214), (106, 153, 85)]),  # dark theme
    ("white", [(60, 60, 60), (150, 205, 255), (255, 190, 90)]),  # some pale letters
])
def test_screenshots_are_read_nearly_completely(processor, tmp_path, background, colours):
    image, count = screenshot(background, colours, 12)
    image.save(tmp_path / "screen.png")
    found = re.findall(
        "invoice|payment|customer|delivery|contract|balance|meeting|report",
        text_of(processor, tmp_path / "screen.png"),
    )
    assert len(found) >= 0.95 * count


@needs_tesseract
def test_photo_with_a_shadow_is_read_to_the_dark_side(processor, tmp_path):
    image, count = screenshot("white", ["black"], 28)
    shadow = np.linspace(1, 0.2, image.width)[None, :, None]
    Image.fromarray((np.asarray(image) * shadow).astype("uint8")).save(tmp_path / "photo.png")
    found = re.findall(
        "invoice|payment|customer|delivery|contract|balance|meeting|report",
        text_of(processor, tmp_path / "photo.png"),
    )
    assert len(found) >= 0.95 * count


@pytest.mark.parametrize("scores, kept", [([9, 5], 0), ([5, 9], 1)])
def test_best_reading_is_kept(monkeypatch, scores, kept):
    image = Image.new("RGB", (40, 20), "white")
    seen = []

    def read(_copy, _config, layout, _timeout):
        seen.append(layout)
        return f"copy {len(seen) - 1}", scores[len(seen) - 1]

    monkeypatch.setattr(document_processor, "_read_with_score", read)
    assert document_processor.ocr_image(image, document_processor.get_config()) == f"copy {kept}"
    assert seen == [3, 1]  # as it is, without detecting the direction, and evened


@needs_tesseract
def test_upside_down_scan(processor, tmp_path):
    image, count = screenshot("white", ["black"], 28)
    image.rotate(180).save(tmp_path / "upside_down.png")
    assert text_of(processor, tmp_path / "upside_down.png").count("invoice") >= 20


def test_reading_without_long_words_beats_an_empty_one(monkeypatch):
    def read(_copy, layout, **_kwargs):
        words = ["12", "34", "56"] if "1" in layout else []
        same = [1] * len(words)
        return {"text": words, "conf": [90] * len(words),
                "block_num": same, "par_num": same, "line_num": same}

    monkeypatch.setattr(
        document_processor.pytesseract, "image_to_data",
        lambda image, config, **kwargs: read(image, config),
    )
    image = Image.new("RGB", (40, 20), "white")
    assert document_processor.ocr_image(image, document_processor.get_config()) == "12 34 56"


def test_all_readings_of_a_picture_share_the_time_limit(monkeypatch):
    clock, limits = [0.0], []

    def read(_copy, _config, _layout, timeout):
        limits.append(timeout)
        clock[0] += timeout
        raise RuntimeError("timeout")

    monkeypatch.setattr(document_processor.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(document_processor, "_read_with_score", read)
    config = document_processor.get_config()
    with pytest.raises(RuntimeError):
        document_processor.ocr_image(Image.new("RGB", (40, 20), "white"), config)
    assert len(limits) == 2 and sum(limits) <= config.ocr.timeout
