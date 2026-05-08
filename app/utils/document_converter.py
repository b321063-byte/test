import os
import io
from typing import Optional, Union, BinaryIO
import docx
from docx.shared import Pt
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
import pypdf
import docx2txt

class DocumentConverter:
    @staticmethod
    def extract_text_from_file(file_path: str) -> str:
        _, ext = os.path.splitext(file_path)
        ext = ext.lower()

        if ext == '.txt':
            with open(file_path, 'r', encoding='utf-8') as f:
                return f.read()
        elif ext == '.docx':
            return docx2txt.process(file_path)
        elif ext == '.pdf':
            return DocumentConverter.extract_text_from_pdf(file_path)
        else:
            raise ValueError(f"Unsupported file format: {ext}")

    @staticmethod
    def extract_text_from_pdf(file_path: str) -> str:
        text = ""
        with open(file_path, 'rb') as file:
            pdf_reader = pypdf.PdfReader(file)
            for page_num in range(len(pdf_reader.pages)):
                page = pdf_reader.pages[page_num]
                text += page.extract_text() + "\n\n"
        return text

    @staticmethod
    def text_to_docx(text: str) -> bytes:
        doc = docx.Document()

        style = doc.styles['Normal']
        font = style.font
        font.name = 'Times New Roman'
        font.size = Pt(12)

        for paragraph in text.split('\n'):
            if paragraph.strip():
                p = doc.add_paragraph(paragraph)
                if paragraph.isupper() and len(paragraph) < 50:
                    p.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER
                    run = p.runs[0]
                    run.bold = True
            else:
                doc.add_paragraph()

        file_stream = io.BytesIO()
        doc.save(file_stream)
        file_stream.seek(0)
        return file_stream.getvalue()
