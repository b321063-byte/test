import pdfplumber
from typing import List, Dict, Tuple, Optional
import re
from docx import Document as DocxDocument


class PDFPlumberExtractor:
    def __init__(
        self,
        preserve_layout: bool = True,
        extract_tables: bool = True,
        detect_alignment: bool = True
    ):
        self.preserve_layout = preserve_layout
        self.extract_tables = extract_tables
        self.detect_alignment = detect_alignment
    
    def extract(self, pdf_path: str) -> str:
        markdown_text = ""
        
        with pdfplumber.open(pdf_path) as pdf:
            total_pages = len(pdf.pages)
            print(f"Processing {total_pages} pages with pdfplumber...")
            
            for page_num, page in enumerate(pdf.pages, 1):
                if page_num % 5 == 0 or page_num == total_pages:
                    print(f"Progress: {page_num}/{total_pages} pages")
                
                page_content = self._process_page(page)
                markdown_text += page_content + "\n\n"
        
        return markdown_text.strip()
    
    def _process_page(self, page) -> str:
        page_markdown = ""
        
        if self.extract_tables:
            tables = page.extract_tables()
            if tables:
                for table in tables:
                    page_markdown += self._format_table(table)
                    page_markdown += "\n"
        
        if self.preserve_layout:
            text = page.extract_text(layout=True)
        else:
            text = page.extract_text()
        
        if text:
            if self.detect_alignment:
                text = self._detect_formatting(text, page)
            
            page_markdown += text
        
        return page_markdown
    
    def _format_table(self, table: List[List]) -> str:
        if not table or len(table) == 0:
            return ""
        
        markdown = "\n"
        
        for row_idx, row in enumerate(table):
            cells = []
            for cell in row:
                if cell is None:
                    cells.append("")
                else:
                    cell_text = str(cell).strip()
                    cell_text = re.sub(r'\s+', ' ', cell_text)
                    cells.append(cell_text)
            
            row_text = "| " + " | ".join(cells) + " |"
            markdown += row_text + "\n"
            
            if row_idx == 0:
                separator = "| " + " | ".join(["---" for _ in cells]) + " |"
                markdown += separator + "\n"
        
        markdown += "\n"
        return markdown
    
    def _detect_formatting(self, text: str, page) -> str:
        lines = text.split('\n')
        formatted_lines = []
        
        page_width = page.width
        
        try:
            words = page.extract_words(extra_attrs=['fontname', 'size'])
        except:
            words = []
        
        for line in lines:
            if not line.strip():
                formatted_lines.append(line)
                continue
            
            formatted_line = line
            stripped = line.strip()
            
            if self._is_likely_header(stripped):
                formatted_line = f"## {stripped}"
            
            elif self._is_centered(line, stripped):
                formatted_line = f"<div align='center'>{stripped}</div>"
            
            elif self._is_right_aligned(stripped):
                formatted_line = f"<div align='right'>{stripped}</div>"
            
            else:
                formatted_line = line
            
            formatted_lines.append(formatted_line)
        
        return '\n'.join(formatted_lines)
    
    def _is_likely_header(self, text: str) -> bool:
        if text.isupper() and 5 < len(text) < 80:
            if not re.match(r'^\d+\.', text):
                return True
        return False
    
    def _is_centered(self, line: str, stripped: str) -> bool:
        if not stripped:
            return False
        
        leading = len(line) - len(line.lstrip())
        trailing = len(line) - len(line.rstrip())
        
        if leading > 10 and trailing > 10:
            return True
        
        center_patterns = [
            r'^IN THE .+ COURT',
            r'^ORIGINAL JURISDICTION',
            r'^VERSUS$',
            r'^vs\.?$',
        ]
        
        for pattern in center_patterns:
            if re.match(pattern, stripped, re.IGNORECASE):
                return True
        
        return False
    
    def _is_right_aligned(self, text: str) -> bool:
        right_patterns = [
            r'^Filed on:',
            r'^Date:',
            r'^Dated:',
            r'^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$',
            r'^Signature',
            r'^Place:',
        ]
        
        for pattern in right_patterns:
            if re.match(pattern, text, re.IGNORECASE):
                return True
        
        return False
    
    def extract_docx(self, docx_path: str) -> str:
        try:
            doc = DocxDocument(docx_path)
            markdown_text = ""
            
            for paragraph in doc.paragraphs:
                if paragraph.style.name.startswith('Heading'):
                    level = self._get_heading_level(paragraph.style.name)
                    markdown_text += f"{'#' * level} {paragraph.text}\n\n"
                else:
                    para_text = self._process_paragraph_runs(paragraph)
                    if para_text.strip():
                        markdown_text += para_text + "\n\n"
            
            for table in doc.tables:
                markdown_text += self._format_docx_table(table)
            
            return markdown_text.strip()
        
        except Exception as e:
            print(f"DOCX extraction error: {str(e)}")
            raise
    
    def _get_heading_level(self, style_name: str) -> int:
        level_match = re.search(r'Heading (\d+)', style_name)
        if level_match:
            return int(level_match.group(1))
        return 2
    
    def _process_paragraph_runs(self, paragraph) -> str:
        para_text = ""
        
        for run in paragraph.runs:
            text = run.text
            
            if run.bold and run.italic:
                text = f"***{text}***"
            elif run.bold:
                text = f"**{text}**"
            elif run.italic:
                text = f"*{text}*"
            elif run.underline:
                text = f"<u>{text}</u>"
            
            para_text += text
        
        return para_text
    
    def _format_docx_table(self, table) -> str:
        markdown = "\n"
        
        for i, row in enumerate(table.rows):
            cells = []
            
            for cell in row.cells:
                cell_text = cell.text.strip()
                
                if cell.paragraphs and cell.paragraphs[0].runs:
                    first_run = cell.paragraphs[0].runs[0]
                    if first_run.bold:
                        cell_text = f"**{cell_text}**"
                
                cells.append(cell_text)
            
            row_text = "| " + " | ".join(cells) + " |"
            markdown += row_text + "\n"
            
            if i == 0:
                separator = "| " + " | ".join(["---" for _ in cells]) + " |"
                markdown += separator + "\n"
        
        markdown += "\n"
        return markdown