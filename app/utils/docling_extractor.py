from docling.document_converter import DocumentConverter
import re
from typing import List, Dict, Optional


class DoclingExtractor:
    def __init__(self):
        self.converter = DocumentConverter()
    
    def extract(self, pdf_path: str) -> str:
        print(f"Extracting with Docling: {pdf_path}")
        
        conversion_result = self.converter.convert(pdf_path)
        doc = conversion_result.document
        
        markdown = doc.export_to_markdown()
        
        print(f"Docling extracted {len(markdown)} characters")
        
        enhanced_markdown = self._enhance_markdown(markdown)
        
        print(f"Enhanced to {len(enhanced_markdown)} characters")
        
        return enhanced_markdown
    
    def _enhance_markdown(self, markdown: str) -> str:
        enhanced = markdown
        
        enhanced = self._detect_center_alignment(enhanced)
        enhanced = self._detect_right_alignment(enhanced)
        enhanced = self._enhance_bold_formatting(enhanced)
        enhanced = self._fix_headings(enhanced)
        enhanced = self._preserve_spacing(enhanced)
        enhanced = self._cleanup_formatting(enhanced)
        
        return enhanced
    
    def _detect_center_alignment(self, markdown: str) -> str:
        lines = markdown.split('\n')
        enhanced_lines = []
        
        center_patterns = [
            r'^IN THE .+ COURT',
            r'^ORIGINAL JURISDICTION',
            r'^CIVIL .+ PETITION',
            r'^CRIMINAL .+ PETITION',
            r'^WRIT PETITION',
            r'^\*{3,}',
            r'^_{3,}',
            r'^={3,}',
            r'^FORMAT OF',
            r'^VERSUS$',
            r'^vs\.?$',
            r'^V/S$',
        ]
        
        for line in lines:
            stripped = line.strip()
            
            if not stripped:
                enhanced_lines.append(line)
                continue
            
            is_center = False
            
            for pattern in center_patterns:
                if re.match(pattern, stripped, re.IGNORECASE):
                    is_center = True
                    break
            
            if not is_center:
                if (stripped.isupper() and 
                    5 < len(stripped) < 60 and 
                    not re.match(r'^\d+\.', stripped)):
                    is_center = True
                
                line_idx = lines.index(line)
                if 0 < line_idx < len(lines) - 1:
                    prev_empty = not lines[line_idx - 1].strip()
                    next_empty = not lines[line_idx + 1].strip()
                    if prev_empty and next_empty and len(stripped) < 60:
                        is_center = True
            
            if is_center:
                clean_text = stripped.replace('#', '').replace('*', '').strip()
                enhanced_lines.append(f"<div align='center'>**{clean_text}**</div>")
            else:
                enhanced_lines.append(line)
        
        return '\n'.join(enhanced_lines)
    
    def _detect_right_alignment(self, markdown: str) -> str:
        lines = markdown.split('\n')
        enhanced_lines = []
        
        right_patterns = [
            r'^Filed on:',
            r'^Date:',
            r'^Dated:',
            r'^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$',
            r'^Signature',
            r'^Place:',
            r'^Drawn:',
            r'^FILED BY:',
            r'^FILED ON:',
        ]
        
        for line in lines:
            stripped = line.strip()
            
            if not stripped:
                enhanced_lines.append(line)
                continue
            
            is_right = False
            for pattern in right_patterns:
                if re.match(pattern, stripped, re.IGNORECASE):
                    is_right = True
                    break
            
            if is_right:
                clean_text = stripped.replace('*', '').strip()
                enhanced_lines.append(f"<div align='right'>{clean_text}</div>")
            else:
                enhanced_lines.append(line)
        
        return '\n'.join(enhanced_lines)
    
    def _enhance_bold_formatting(self, markdown: str) -> str:
        lines = markdown.split('\n')
        enhanced_lines = []
        
        bold_patterns = [
            (r'^([A-Z][A-Z\s]{3,}:)', r'**\1**'),
            (r'^([A-Z]\.?\s+[A-Z\s]+)$', r'**\1**'),
            (r'\b(MOST RESPECTFULLY SHEWETH|PRAYER|PETITION|AFFIDAVIT)\b', r'**\1**'),
            (r'^(\d+\.\s+[A-Z][^.]+)$', r'**\1**'),
        ]
        
        for line in lines:
            if '<div align=' in line:
                enhanced_lines.append(line)
                continue
            
            enhanced_line = line
            stripped = line.strip()
            
            for pattern, replacement in bold_patterns:
                if re.match(pattern, stripped):
                    if not stripped.startswith('**'):
                        enhanced_line = re.sub(
                            pattern, 
                            replacement, 
                            line, 
                            flags=re.MULTILINE
                        )
                    break
            
            enhanced_lines.append(enhanced_line)
        
        return '\n'.join(enhanced_lines)
    
    def _fix_headings(self, markdown: str) -> str:
        lines = markdown.split('\n')
        enhanced_lines = []
        
        for line in lines:
            stripped = line.strip()
            
            if not stripped or stripped.startswith('#') or '<div align=' in line:
                enhanced_lines.append(line)
                continue
            
            if re.match(r'^[A-Z]\s+[A-Z\s]+$', stripped) and len(stripped) < 50:
                enhanced_lines.append(f"## {stripped}")
                continue
            
            if re.match(r'^\d+\.\s+[A-Z]', stripped):
                enhanced_lines.append(f"### {stripped}")
                continue
            
            enhanced_lines.append(line)
        
        return '\n'.join(enhanced_lines)
    
    def _preserve_spacing(self, markdown: str) -> str:
        lines = markdown.split('\n')
        enhanced_lines = []
        
        for line in lines:
            if line.startswith('    ') or line.startswith('\t'):
                spaces = len(line) - len(line.lstrip())
                content = line.lstrip()
                enhanced_lines.append('&nbsp;' * spaces + content)
            else:
                enhanced_lines.append(line)
        
        return '\n'.join(enhanced_lines)
    
    def _cleanup_formatting(self, markdown: str) -> str:
        markdown = re.sub(r'\n{4,}', '\n\n\n', markdown)
        
        markdown = re.sub(r'\*{3,}', '**', markdown)
        
        markdown = re.sub(r'\*\*\s*\*\*', '', markdown)
        
        markdown = re.sub(r'(<div align=\'[^\']+\'>)\s+', r'\1', markdown)
        markdown = re.sub(r'\s+(</div>)', r'\1', markdown)
        
        markdown = re.sub(r'(#{1,6}\s+[^\n]+)\n([^\n#])', r'\1\n\n\2', markdown)
        
        return markdown


if __name__ == "__main__":
    import sys
    
    if len(sys.argv) > 1:
        pdf_path = sys.argv[1]
        extractor = DoclingExtractor()
        result = extractor.extract(pdf_path)
        
        print("\n" + "="*80)
        print("EXTRACTION RESULT:")
        print("="*80)
        print(result)
        print("="*80)
        print(f"\nTotal characters: {len(result)}")
        print(f"Total lines: {len(result.splitlines())}")
    else:
        print("Usage: python docling_extractor.py <pdf_file>")