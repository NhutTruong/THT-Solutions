"""
Script to convert Markdown file to DOCX with proper UTF-8 encoding
Creates DOCX using direct XML manipulation (no external dependencies)
"""
from pathlib import Path
import re
import zipfile
import xml.etree.ElementTree as ET
from xml.dom import minidom

def escape_xml(text):
    """Escape XML special characters"""
    return (text
        .replace('&', '&amp;')
        .replace('<', '&lt;')
        .replace('>', '&gt;')
        .replace('"', '&quot;')
        .replace("'", '&apos;'))

def parse_markdown(content):
    """Parse Markdown content into structured elements"""
    lines = content.split('\n')
    elements = []
    
    for line in lines:
        stripped = line.strip()
        
        # Heading
        if stripped.startswith('#'):
            level = len(line) - len(line.lstrip('#'))
            text = stripped.lstrip('#').strip()
            if text:
                elements.append(('heading', level, text))
        
        # List item
        elif stripped.startswith('- ') or stripped.startswith('* '):
            text = stripped[2:].strip()
            if text:
                elements.append(('list', text))
        
        # Numbered list
        elif re.match(r'^\d+\.\s', stripped):
            text = re.sub(r'^\d+\.\s', '', stripped)
            if text:
                elements.append(('numbered', text))
        
        # Table row (simple detection)
        elif '|' in line and line.count('|') >= 2 and not stripped.startswith('|---'):
            elements.append(('table_row', stripped))
        
        # Empty line
        elif not stripped:
            elements.append(('empty',))
        
        # Regular paragraph
        else:
            if stripped:
                # Check if it's a quote
                if stripped.startswith('>'):
                    text = stripped[1:].strip()
                    elements.append(('quote', text))
                else:
                    elements.append(('paragraph', stripped))
    
    return elements

def create_docx_xml(elements):
    """Create Word document XML from parsed elements"""
    # Create root element with namespace
    w_ns = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
    
    root = ET.Element(f'{{{w_ns}}}document')
    root.set('xmlns:w', w_ns)
    body = ET.SubElement(root, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}body')
    
    for elem in elements:
        if elem[0] == 'heading':
            level = elem[1]
            text = elem[2]
            
            para = ET.SubElement(body, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p')
            
            # Heading style
            pPr = ET.SubElement(para, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}pPr')
            pStyle = ET.SubElement(pPr, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}pStyle')
            if level == 1:
                pStyle.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val', 'Heading1')
            elif level == 2:
                pStyle.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val', 'Heading2')
            else:
                pStyle.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val', 'Heading3')
            
            run = ET.SubElement(para, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}r')
            rPr = ET.SubElement(run, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rPr')
            b = ET.SubElement(rPr, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}b')
            sz = ET.SubElement(rPr, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}sz')
            sz.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val', '28' if level == 1 else '24' if level == 2 else '20')
            
            t = ET.SubElement(run, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t')
            t.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
            t.text = escape_xml(text)
        
        elif elem[0] in ('list', 'numbered'):
            text = elem[1]
            para = ET.SubElement(body, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p')
            
            pPr = ET.SubElement(para, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}pPr')
            if elem[0] == 'list':
                numPr = ET.SubElement(pPr, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}numPr')
                ilvl = ET.SubElement(numPr, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}ilvl')
                ilvl.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val', '0')
                numId = ET.SubElement(numPr, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}numId')
                numId.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val', '1')
            
            run = ET.SubElement(para, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}r')
            t = ET.SubElement(run, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t')
            t.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
            t.text = escape_xml(text)
        
        elif elem[0] == 'paragraph':
            text = elem[1]
            para = ET.SubElement(body, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p')
            run = ET.SubElement(para, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}r')
            t = ET.SubElement(run, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t')
            t.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
            t.text = escape_xml(text)
        
        elif elem[0] == 'quote':
            text = elem[1]
            para = ET.SubElement(body, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p')
            pPr = ET.SubElement(para, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}pPr')
            indent = ET.SubElement(pPr, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}ind')
            indent.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}left', '720')
            
            run = ET.SubElement(para, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}r')
            rPr = ET.SubElement(run, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rPr')
            i = ET.SubElement(rPr, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}i')
            t = ET.SubElement(run, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t')
            t.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
            t.text = escape_xml(text)
        
        elif elem[0] == 'table_row':
            # For simplicity, just add as paragraph
            text = elem[1]
            para = ET.SubElement(body, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p')
            run = ET.SubElement(para, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}r')
            rPr = ET.SubElement(run, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rPr')
            rFonts = ET.SubElement(rPr, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rFonts')
            rFonts.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}ascii', 'Courier New')
            rFonts.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}eastAsia', 'Courier New')
            sz = ET.SubElement(rPr, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}sz')
            sz.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val', '20')
            t = ET.SubElement(run, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t')
            t.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
            t.text = escape_xml(text)
        
        elif elem[0] == 'empty':
            para = ET.SubElement(body, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p')
    
    # Section properties
    sectPr = ET.SubElement(body, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}sectPr')
    pgSz = ET.SubElement(sectPr, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}pgSz')
    pgSz.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}w', '11906')  # A4 width in twips
    pgSz.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}h', '16838')  # A4 height in twips
    pgMar = ET.SubElement(sectPr, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}pgMar')
    pgMar.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}top', '1440')
    pgMar.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}right', '1440')
    pgMar.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}bottom', '1440')
    pgMar.set('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}left', '1440')
    
    return root

def create_docx(md_path, docx_path):
    """Create DOCX file from Markdown"""
    # Read Markdown with UTF-8 encoding
    with open(md_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # Parse Markdown
    elements = parse_markdown(content)
    
    # Create document XML
    root = create_docx_xml(elements)
    
    # Convert to string
    xml_str = ET.tostring(root, encoding='utf-8', method='xml', xml_declaration=True)
    
    # Create DOCX (ZIP archive)
    with zipfile.ZipFile(docx_path, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        # [Content_Types].xml
        content_types = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>'''
        z.writestr('[Content_Types].xml', content_types.encode('utf-8'))
        
        # _rels/.rels
        rels = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>'''
        z.writestr('_rels/.rels', rels.encode('utf-8'))
        
        # word/document.xml
        z.writestr('word/document.xml', xml_str)
        
        # word/_rels/document.xml.rels
        doc_rels = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
</Relationships>'''
        z.writestr('word/_rels/document.xml.rels', doc_rels.encode('utf-8'))
        
        # word/styles.xml (basic styles)
        styles = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:style w:type="paragraph" w:styleId="Normal">
<w:name w:val="Normal"/>
<w:rPr>
<w:rFonts w:ascii="Times New Roman" w:eastAsia="Times New Roman" w:hAnsi="Times New Roman"/>
<w:sz w:val="24"/>
</w:rPr>
</w:style>
<w:style w:type="paragraph" w:styleId="Heading1">
<w:name w:val="heading 1"/>
<w:basedOn w:val="Normal"/>
<w:rPr>
<w:b/>
<w:sz w:val="32"/>
</w:rPr>
</w:style>
<w:style w:type="paragraph" w:styleId="Heading2">
<w:name w:val="heading 2"/>
<w:basedOn w:val="Normal"/>
<w:rPr>
<w:b/>
<w:sz w:val="28"/>
</w:rPr>
</w:style>
<w:style w:type="paragraph" w:styleId="Heading3">
<w:name w:val="heading 3"/>
<w:basedOn w:val="Normal"/>
<w:rPr>
<w:b/>
<w:sz w:val="24"/>
</w:rPr>
</w:style>
</w:styles>'''
        z.writestr('word/styles.xml', styles.encode('utf-8'))
    
    print(f'✓ Đã tạo file DOCX: {docx_path}')

if __name__ == '__main__':
    src = Path(r'D:\Reputa-Demo\docs\KE_HOACH_TRIEN_KHAI_KLTN.md')
    out = Path(r'D:\Reputa-Demo\docs\KE_HOACH_TRIEN_KHAI_KLTN_NEW.docx')
    
    if not src.exists():
        print(f'❌ Không tìm thấy file: {src}')
        exit(1)
    
    try:
        create_docx(src, out)
        print('✓ Hoàn thành!')
    except Exception as e:
        print(f'❌ Lỗi: {e}')
        import traceback
        traceback.print_exc()
        exit(1)
