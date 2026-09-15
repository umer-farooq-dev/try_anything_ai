"""Generate revised roadmap with original roadmap preserved as historical appendix."""
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.enums import TA_LEFT
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak
from pypdf import PdfReader, PdfWriter

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT.parent
OUT = WORKSPACE / 'output/pdf/TryAnything_AI_Phased_Implementation_Roadmap_v2.pdf'
TEMP = WORKSPACE / 'tmp/pdfs/roadmap-v2-revision.pdf'
TEMP.parent.mkdir(parents=True, exist_ok=True)
styles = getSampleStyleSheet()
styles['BodyText'].fontSize = 10
styles['BodyText'].leading = 15
styles['BodyText'].spaceAfter = 9
styles['BodyText'].alignment = TA_LEFT
styles['Heading1'].textColor = colors.HexColor('#4338a5')
story = []
source = Path(__file__).with_name('revision-2.md').read_text(encoding='utf-8')
for block in source.split('\n\n'):
    block = block.strip()
    if not block:
        continue
    if block.startswith('# '):
        story.append(Paragraph(escape(block[2:]), styles['Title']))
        story.append(Spacer(1, 14))
    elif block.startswith('## '):
        story.append(Paragraph(escape(block[3:]), styles['Heading1']))
    elif block.startswith('- '):
        for line in block.split('\n- '):
            story.append(Paragraph(escape(line.removeprefix('- ')), styles['BodyText'], bulletText='-'))
    else:
        story.append(Paragraph(escape(block.replace('\n', ' ')), styles['BodyText']))
story += [PageBreak(), Paragraph('Historical reference appendix', styles['Title']),
          Paragraph('The following 28 pages preserve every original feature and phase detail. Revision 2 above supersedes the old Next.js choice, stock Django admin choice, English/currency defaults and business-discovery development gates. Use the revised phase map for implementation. Original page numbers belong to the historical document.', styles['BodyText'])]
def footer(canvas, doc):
    canvas.setFont('Helvetica', 9)
    canvas.setFillColor(colors.HexColor('#64748b'))
    canvas.drawString(44, 25, 'TryAnything AI | Revised implementation plan | 16 Sep 2026')
    canvas.drawRightString(550, 25, str(doc.page))
SimpleDocTemplate(str(TEMP), rightMargin=44, leftMargin=44, topMargin=42, bottomMargin=48).build(story, onFirstPage=footer, onLaterPages=footer)
writer = PdfWriter()
writer.append(PdfReader(TEMP))
writer.append(PdfReader(WORKSPACE / 'output/pdf/TryAnything_AI_Phased_Implementation_Roadmap.pdf'))
writer.add_metadata({'/Title': 'TryAnything AI - Revised Roadmap v2', '/Author': 'TryAnything AI'})
with OUT.open('wb') as stream:
    writer.write(stream)
print(OUT)
print('Revision pages:', len(PdfReader(TEMP).pages), 'Total:', len(PdfReader(OUT).pages))
