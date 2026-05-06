import zipfile
import xml.etree.ElementTree as ET
import sys
import os

def extract_docx(docx_path, out_path):
    try:
        with zipfile.ZipFile(docx_path) as docx:
            xml_content = docx.read('word/document.xml')
        tree = ET.fromstring(xml_content)
        namespaces = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        paragraphs = []
        for p in tree.findall('.//w:p', namespaces):
            texts = [node.text for node in p.findall('.//w:t', namespaces) if node.text]
            if texts:
                paragraphs.append(''.join(texts))
        
        with open(out_path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(paragraphs))
        print("Success")
    except Exception as e:
        print(f"Error: {e}")

if __name__ == '__main__':
    extract_docx(r"c:\Users\PC\Downloads\Đề-Cương-Đồ-Án-Tốt-Nghiệp-Nhóm-THT.docx", r"d:\Reputa-Demo\proposal.txt")
