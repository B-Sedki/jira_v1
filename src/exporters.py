from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import PatternFill, Font, Alignment
from docx import Document
from docx.shared import Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.text import WD_BREAK

HEADERS = [
    "Ticket",
    "Date",
    "Description de l’incident",
    "Actions résolution",
    "Qui",
    "Statut",
]
EXCEL_HEADERS = ["Ticket", "Ticket client", "Date", "Description", "Actions", "Qui", "Statut"]


def _set_word_font(doc):
    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Calibri"
    normal_style.font.size = Pt(8.5)
    normal_style._element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
    for style_name in ("Title", "Heading 1", "Heading 2", "Heading 3", "Hyperlink"):
        if style_name in doc.styles:
            style = doc.styles[style_name]
            style.font.name = "Calibri"
            style.font.size = Pt(8.5)
            style._element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")


def rows(tickets):
    for ticket in tickets:
        key = f"{ticket.client}\n{ticket.key}" if ticket.client else ticket.key
        yield [
            key,
            ticket.client_ticket,
            ticket.date,
            ticket.description,
            ticket.actions,
            ticket.assignee,
            ticket.status,
        ]


def _add_hyperlink(paragraph, text, url):
    relationship_id = paragraph.part.relate_to(
        url,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
        is_external=True,
    )
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), relationship_id)
    run = OxmlElement("w:r")
    properties = OxmlElement("w:rPr")
    fonts = OxmlElement("w:rFonts")
    for font_type in ("ascii", "hAnsi", "cs", "eastAsia"):
        fonts.set(qn(f"w:{font_type}"), "Calibri")
    properties.append(fonts)
    size = OxmlElement("w:sz")
    size.set(qn("w:val"), "17")
    properties.append(size)
    complex_size = OxmlElement("w:szCs")
    complex_size.set(qn("w:val"), "17")
    properties.append(complex_size)
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "0563C1")
    properties.append(color)
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    properties.append(underline)
    run.append(properties)
    text_element = OxmlElement("w:t")
    text_element.text = text
    run.append(text_element)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


def _fill_ticket_cell(cell, ticket):
    cell.text = ""
    paragraph = cell.paragraphs[0]
    if ticket.client:
        client_run = paragraph.add_run(ticket.client)
        client_run.bold = True
        paragraph.add_run().add_break(WD_BREAK.LINE)
    _add_hyperlink(paragraph, ticket.key, ticket.url)


def _ticket_values(ticket):
    return (
        ticket.date,
        ticket.description,
        ticket.actions,
        ticket.assignee,
        ticket.status,
    )


def _add_ticket_tables(doc, tickets):
    for title, category in (
        ("2.1.1. Incidents", "Incident"),
        ("2.1.2. Les demandes", "Demande"),
    ):
        doc.add_heading(title, level=2)
        subset = [ticket for ticket in tickets if ticket.category == category]
        table = doc.add_table(rows=1, cols=len(HEADERS))
        table.style = "Table Grid"
        for index, heading in enumerate(HEADERS):
            cell = table.rows[0].cells[index]
            cell.text = heading
            for run in cell.paragraphs[0].runs:
                run.bold = True
                run.font.color.rgb = RGBColor(255, 255, 255)
            shading = OxmlElement("w:shd")
            shading.set(qn("w:fill"), "1F4E78")
            cell._tc.get_or_add_tcPr().append(shading)
        for ticket in subset:
            cells = table.add_row().cells
            _fill_ticket_cell(cells[0], ticket)
            for index, value in enumerate(_ticket_values(ticket), start=1):
                cells[index].text = str(value or "")


def export_excel(tickets, path):
    wb = Workbook(); wb.remove(wb.active)
    for category in ("Incidents", "Demandes", "À classer"):
        wanted = category[:-1] if category.endswith("s") else category
        subset = [t for t in tickets if t.category == wanted]
        ws = wb.create_sheet(category); ws.append(EXCEL_HEADERS)
        for row in rows(subset): ws.append(row)
        for cell in ws[1]:
            cell.fill = PatternFill("solid", fgColor="1F4E78"); cell.font = Font(color="FFFFFF", bold=True)
        widths = [24, 18, 13, 45, 65, 22, 16]
        for i, width in enumerate(widths, 1): ws.column_dimensions[chr(64+i)].width = width
        for row in ws.iter_rows():
            for cell in row: cell.alignment = Alignment(wrap_text=True, vertical="top")
        ws.freeze_panes = "A2"; ws.auto_filter.ref = ws.dimensions
    wb.save(path)

def export_word(tickets, path):
    doc = Document()
    _set_word_font(doc)
    doc.add_heading("Compte rendu hebdomadaire - V1", 0)
    doc.add_paragraph(f"Nombre total de tickets collectés : {len(tickets)}")
    recognized = [ticket for ticket in tickets if ticket.category in ("Incident", "Demande")]
    doc.add_paragraph(f"Nombre de tickets exclus (type non reconnu) : {len(tickets) - len(recognized)}")
    _add_ticket_tables(doc, tickets)
    doc.save(path)


def export_jira_test_word(jql, connection_status, search_status, tickets, path):
    doc = Document()
    _set_word_font(doc)
    doc.add_heading("Test de collecte Jira", 0)
    doc.add_paragraph(f"Connexion Jira : {connection_status}")
    doc.add_paragraph(f"HTTP status de la recherche : {search_status}")
    doc.add_paragraph(f"JQL exécutée : {jql}")
    doc.add_paragraph(f"Nombre de tickets collectés : {len(tickets)}")
    _add_ticket_tables(doc, tickets)
    doc.save(path)
