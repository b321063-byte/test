# import os
# from typing import Dict, Any, Optional
# from azure.ai.documentintelligence import DocumentIntelligenceClient
# from azure.ai.documentintelligence.models import AnalyzeDocumentRequest, DocumentAnalysisFeature
# from azure.core.credentials import AzureKeyCredential
# import re


# class AzureDocumentIntelligenceExtractor:
#     """
#     Extract text from PDF and DOCX files using Azure Document Intelligence (Form Recognizer).
#     Optimized for preserving document structure and formatting for legal templates.
#     """
    
#     def __init__(
#         self,
#         endpoint: Optional[str] = None,
#         api_key: Optional[str] = None,
#         api_version: str = "2024-11-30"
#     ):
#         """
#         Initialize the Azure Document Intelligence client.
        
#         Args:
#             endpoint: Azure Document Intelligence endpoint URL
#             api_key: Azure Document Intelligence API key
#             api_version: API version to use (default: "2024-11-30")
#         """
#         self.endpoint = endpoint or os.getenv("AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT")
#         self.api_key = api_key or os.getenv("AZURE_DOCUMENT_INTELLIGENCE_KEY")
        
#         if not self.endpoint or not self.api_key:
#             raise ValueError(
#                 "Azure Document Intelligence credentials not provided. "
#                 "Set AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT and AZURE_DOCUMENT_INTELLIGENCE_KEY "
#                 "environment variables or pass them to the constructor."
#             )
        
#         self.client = DocumentIntelligenceClient(
#             endpoint=self.endpoint,
#             credential=AzureKeyCredential(self.api_key),
#             api_version=api_version
#         )
    
#     def extract(self, file_path: str) -> str:
#         """
#         Extract text from a document using Azure Document Intelligence.
        
#         Args:
#             file_path: Path to the document file (PDF or DOCX)
            
#         Returns:
#             Enhanced markdown with preserved formatting
#         """
#         print(f"📄 Extracting with Azure Document Intelligence: {file_path}")
        
#         # Read file content
#         with open(file_path, "rb") as f:
#             file_content = f.read()
        
#         # Analyze document with prebuilt-layout model (best for structure preservation)
#         poller = self.client.begin_analyze_document(
#             "prebuilt-layout",
#             AnalyzeDocumentRequest(bytes_source=file_content),
#             features=[DocumentAnalysisFeature.KEY_VALUE_PAIRS]
#         )
        
#         result = poller.result()
        
#         print(f"✅ Azure Document Intelligence analysis complete")
#         print(f"   Pages analyzed: {len(result.pages)}")
#         print(f"   Paragraphs found: {len(result.paragraphs) if result.paragraphs else 0}")
#         print(f"   Tables found: {len(result.tables) if result.tables else 0}")
        
#         # Convert result to enhanced markdown
#         markdown = self._convert_to_markdown(result)
        
#         print(f"✨ Generated {len(markdown)} characters of markdown")
        
#         return markdown
    
#     def _convert_to_markdown(self, result) -> str:
#         """
#         Convert Azure Document Intelligence result to enhanced markdown.
        
#         This preserves:
#         - Document structure (paragraphs, headings)
#         - Tables
#         - Text formatting (bold, italic)
#         - Layout (alignment, positioning)
#         """
#         markdown_parts = []
        
#         # Process each page
#         for page_num, page in enumerate(result.pages, 1):
#             if page_num > 1:
#                 markdown_parts.append(f"\n---\n**Page {page_num}**\n\n")
            
#             # Get all content for this page, organized by position
#             page_content = self._extract_page_content(result, page_num)
            
#             if page_content:
#                 markdown_parts.append(page_content)
        
#         return ''.join(markdown_parts)
    
#     def _extract_page_content(self, result, page_num: int) -> str:
#         """
#         Extract and organize content from a specific page.
        
#         Priority order:
#         1. Tables (preserve structure)
#         2. Paragraphs (with formatting)
#         3. Lines (fallback)
#         """
#         content_parts = []
#         processed_regions = set()
        
#         # 1. Extract tables first (they have specific regions)
#         if result.tables:
#             for table in result.tables:
#                 # Check if table is on this page
#                 if self._is_on_page(table, page_num):
#                     table_md = self._format_table(table)
#                     content_parts.append(table_md)
                    
#                     # Mark table region as processed
#                     if table.bounding_regions:
#                         for region in table.bounding_regions:
#                             processed_regions.add(self._region_key(region))
        
#         # 2. Extract paragraphs with formatting
#         if result.paragraphs:
#             for para in result.paragraphs:
#                 # Check if paragraph is on this page and not in a table
#                 if self._is_on_page(para, page_num):
#                     if para.bounding_regions:
#                         region_key = self._region_key(para.bounding_regions[0])
#                         if region_key not in processed_regions:
#                             para_md = self._format_paragraph(para)
#                             content_parts.append(para_md)
        
#         return '\n\n'.join(content_parts)
    
#     def _format_paragraph(self, paragraph) -> str:
#         """
#         Format a paragraph with appropriate markdown styling.
        
#         Detects:
#         - Headings (based on role or formatting)
#         - Alignment (center, right)
#         - Bold/italic text
#         """
#         content = paragraph.content.strip()
        
#         if not content:
#             return ""
        
#         # Check paragraph role
#         role = getattr(paragraph, 'role', None)
        
#         # Handle different roles
#         if role == 'title':
#             return f"# {content}"
#         elif role == 'sectionHeading':
#             return f"## {content}"
#         elif role == 'pageHeader':
#             return f"<div align='center'>**{content}**</div>"
#         elif role == 'pageFooter':
#             return f"<div align='center'><small>{content}</small></div>"
        
#         # Detect alignment based on content patterns
#         alignment = self._detect_alignment(content, paragraph)
        
#         # Apply alignment
#         if alignment == 'center':
#             # Check if it looks like a heading
#             if self._is_likely_header(content):
#                 return f"<div align='center'>**{content}**</div>"
#             else:
#                 return f"<div align='center'>{content}</div>"
#         elif alignment == 'right':
#             return f"<div align='right'>{content}</div>"
        
#         # Check if it's a heading based on content
#         if self._is_likely_header(content):
#             return f"## {content}"
        
#         # Regular paragraph
#         return content
    
#     def _format_table(self, table) -> str:
#         """
#         Format table as markdown.
        
#         Args:
#             table: Azure DI table object
            
#         Returns:
#             Markdown-formatted table
#         """
#         # Determine table dimensions
#         max_row = max([cell.row_index for cell in table.cells]) + 1
#         max_col = max([cell.column_index for cell in table.cells]) + 1
        
#         # Create empty table grid
#         grid = [['' for _ in range(max_col)] for _ in range(max_row)]
        
#         # Fill grid with cell content
#         for cell in table.cells:
#             content = cell.content.strip()
            
#             # Check if cell is a header
#             if cell.kind == 'columnHeader' or cell.kind == 'rowHeader':
#                 content = f"**{content}**"
            
#             grid[cell.row_index][cell.column_index] = content
        
#         # Convert grid to markdown
#         markdown_lines = ["\n"]
        
#         for row_idx, row in enumerate(grid):
#             # Create row
#             row_text = "| " + " | ".join(row) + " |"
#             markdown_lines.append(row_text)
            
#             # Add separator after first row (header)
#             if row_idx == 0:
#                 separator = "| " + " | ".join(["---" for _ in row]) + " |"
#                 markdown_lines.append(separator)
        
#         markdown_lines.append("\n")
#         return '\n'.join(markdown_lines)
    
#     def _detect_alignment(self, content: str, paragraph) -> Optional[str]:
#         """
#         Detect text alignment based on content and bounding box.
        
#         Returns: 'left', 'center', 'right', or None
#         """
#         # Pattern-based detection for center alignment
#         center_patterns = [
#             r'^IN THE .+ COURT',
#             r'^ORIGINAL JURISDICTION',
#             r'^CIVIL .+ PETITION',
#             r'^WRIT PETITION',
#             r'^VERSUS$',
#             r'^vs\.?$',
#             r'^V/S$',
#         ]
        
#         for pattern in center_patterns:
#             if re.match(pattern, content, re.IGNORECASE):
#                 return 'center'
        
#         # Pattern-based detection for right alignment
#         right_patterns = [
#             r'^Filed on:',
#             r'^Date:',
#             r'^Dated:',
#             r'^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$',
#             r'^Signature',
#             r'^Place:',
#             r'^FILED BY:',
#             r'^FILED ON:',
#         ]
        
#         for pattern in right_patterns:
#             if re.match(pattern, content, re.IGNORECASE):
#                 return 'right'
        
#         # Heuristic: All caps, short lines (likely centered)
#         if content.isupper() and 5 < len(content) < 60:
#             if not re.match(r'^\d+\.', content):  # Not a numbered list
#                 return 'center'
        
#         # Use bounding box if available
#         if paragraph.bounding_regions:
#             region = paragraph.bounding_regions[0]
#             if hasattr(region, 'polygon'):
#                 # Calculate horizontal position
#                 x_coords = [point.x for point in region.polygon[::2]]  # Get x coordinates
#                 avg_x = sum(x_coords) / len(x_coords)
                
#                 # Rough page width (assuming standard page)
#                 # If text is roughly centered on page
#                 if 0.3 < avg_x < 0.7:
#                     if len(content) < 60:  # Short text in center
#                         return 'center'
        
#         return None  # Default left alignment
    
#     def _is_likely_header(self, text: str) -> bool:
#         """
#         Detect if text is likely a header/heading.
        
#         Indicators:
#         - All caps
#         - Reasonable length
#         - Not a numbered list
#         - Ends with colon
#         """
#         # All caps, not too long
#         if text.isupper() and 5 < len(text) < 80:
#             if not re.match(r'^\d+\.', text):
#                 return True
        
#         # Ends with colon (section header)
#         if text.endswith(':') and len(text) < 100:
#             return True
        
#         # Single letter section (A, B, C)
#         if re.match(r'^[A-Z]\s+[A-Z\s]+$', text) and len(text) < 50:
#             return True
        
#         # Numbered section header
#         if re.match(r'^\d+\.\s+[A-Z]', text) and len(text) < 100:
#             return True
        
#         return False
    
#     def _is_on_page(self, element, page_num: int) -> bool:
#         """Check if an element is on a specific page"""
#         if hasattr(element, 'bounding_regions') and element.bounding_regions:
#             for region in element.bounding_regions:
#                 if region.page_number == page_num:
#                     return True
#         return False
    
#     def _region_key(self, region) -> str:
#         """Create a unique key for a bounding region"""
#         if hasattr(region, 'polygon'):
#             # Use first point as key
#             return f"{region.page_number}_{region.polygon[0].x}_{region.polygon[0].y}"
#         return f"{region.page_number}_unknown"


# # Example usage and testing
# if __name__ == "__main__":
#     import sys
    
#     if len(sys.argv) > 1:
#         file_path = sys.argv[1]
        
#         try:
#             extractor = AzureDocumentIntelligenceExtractor()
#             result = extractor.extract(file_path)
            
#             print("\n" + "="*80)
#             print("EXTRACTION RESULT:")
#             print("="*80)
#             print(result)
#             print("="*80)
#             print(f"\nTotal characters: {len(result)}")
#             print(f"Total lines: {len(result.splitlines())}")
            
#         except Exception as e:
#             print(f"❌ Error: {str(e)}")
#             import traceback
#             traceback.print_exc()
#     else:
#         print("Usage: python azure_di_extractor.py <file_path>")


import os
from typing import Dict, Optional, List, Tuple
from azure.ai.documentintelligence import DocumentIntelligenceClient
from azure.ai.documentintelligence.models import AnalyzeDocumentRequest
from azure.core.credentials import AzureKeyCredential
import statistics


class AzureDocumentIntelligenceExtractor:
    def __init__(
        self,
        endpoint: Optional[str] = None,
        api_key: Optional[str] = None,
        api_version: str = "2024-11-30"
    ):
        self.endpoint = endpoint or os.getenv("AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT")
        self.api_key = api_key or os.getenv("AZURE_DOCUMENT_INTELLIGENCE_KEY")

        if not self.endpoint or not self.api_key:
            raise ValueError("Azure Document Intelligence credentials missing")

        self.client = DocumentIntelligenceClient(
            endpoint=self.endpoint,
            credential=AzureKeyCredential(self.api_key),
            api_version=api_version
        )

    def extract(self, file_path: str) -> str:
        print(f"Extracting: {file_path}")

        with open(file_path, "rb") as f:
            file_bytes = f.read()

        poller = self.client.begin_analyze_document(
            model_id="prebuilt-layout",
            body=AnalyzeDocumentRequest(bytes_source=file_bytes),
            output_content_format="markdown"
        )

        result = poller.result()
        print("Result received", result)
        
        if hasattr(result, "content") and result.content:
           return result.content.strip()

        return ""
        

    def _extract_with_geometry_analysis(self, result) -> str:
        if not hasattr(result, 'pages'):
            return ""
        
        all_lines = []
        for page in result.pages:
            if not hasattr(page, 'lines'):
                continue
                
            for line in page.lines:
                content = line.content.strip()
                if not content:
                    continue
                
                geo_info = self._analyze_line_geometry(line, page.width)
                if geo_info:
                    all_lines.append({
                        "text": content,
                        "page": page.page_number,
                        "geometry": geo_info,
                        "original_line": line
                    })
        
        font_sizes = [line["geometry"]["font_size"] for line in all_lines if line["geometry"]["font_size"] > 0]
        median_font_size = statistics.median(font_sizes) if font_sizes else 0
        
        pages_content = []
        current_page = 1
        page_lines = []
        
        for line in all_lines:
            if line["page"] != current_page and page_lines:
                page_md = self._process_page_lines(page_lines, median_font_size)
                if page_md:
                    pages_content.append(page_md)
                page_lines = []
                current_page = line["page"]
            page_lines.append(line)
        
        if page_lines:
            page_md = self._process_page_lines(page_lines, median_font_size)
            if page_md:
                pages_content.append(page_md)
        
        return "\n\n---\n\n".join(pages_content)

    def _analyze_line_geometry(self, line, page_width: float) -> Optional[Dict]:
        if not hasattr(line, 'polygon') or not line.polygon or len(line.polygon) < 8:
            return None
        
        xs = line.polygon[0::2]
        ys = line.polygon[1::2]
        
        left = min(xs)
        right = max(xs)
        top = min(ys)
        bottom = max(ys)
        center_x = (left + right) / 2
        center_y = (top + bottom) / 2
        width = right - left
        height = bottom - top
        
        alignment = "left"
        if page_width > 0:
            if center_x < page_width * 0.35:
                alignment = "left"
            elif center_x > page_width * 0.65:
                alignment = "right"
            else:
                alignment = "center"
        
        font_size = height * 72
        
        return {
            "left": left,
            "right": right,
            "top": top,
            "bottom": bottom,
            "center_x": center_x,
            "center_y": center_y,
            "width": width,
            "height": height,
            "alignment": alignment,
            "font_size": font_size
        }

    def _process_page_lines(self, lines: List[Dict], median_font_size: float) -> str:
        if not lines:
            return ""
        
        lines.sort(key=lambda l: l["geometry"]["top"])
        
        paragraphs = []
        current_para = []
        prev_bottom = None
        
        for line in lines:
            if prev_bottom is None:
                current_para.append(line)
            else:
                vertical_gap = line["geometry"]["top"] - prev_bottom
                
                if (vertical_gap > median_font_size * 1.5 or
                    (current_para and self._is_different_block(current_para[-1], line))):
                    
                    if current_para:
                        paragraphs.append(current_para)
                        current_para = []
                
                current_para.append(line)
            
            prev_bottom = line["geometry"]["bottom"]
        
        if current_para:
            paragraphs.append(current_para)
        
        markdown_parts = []
        
        for para in paragraphs:
            if not para:
                continue
            
            para_text = " ".join(l["text"] for l in para).strip()
            if not para_text:
                continue
            
            is_heading = self._is_heading(para, median_font_size)
            
            is_list_item = self._is_list_item(para_text)
            
            avg_alignment = self._get_paragraph_alignment(para)
            
            if is_heading:
                heading_level = self._get_heading_level(para, median_font_size)
                markdown_parts.append(f"{'#' * heading_level} {para_text}")
            elif is_list_item:
                markdown_parts.append(f"* {para_text}")
            elif avg_alignment == "center":
                markdown_parts.append(f"**{para_text}**")
            elif avg_alignment == "right":
                markdown_parts.append(f"> {para_text}")
            else:
                markdown_parts.append(para_text)
        
        return "\n\n".join(markdown_parts)

    def _is_different_block(self, prev_line: Dict, current_line: Dict) -> bool:
        geo1 = prev_line["geometry"]
        geo2 = current_line["geometry"]
        
        if abs(geo1["font_size"] - geo2["font_size"]) > geo1["font_size"] * 0.2:
            return True
        
        if geo1["alignment"] != geo2["alignment"]:
            return True
        
        if abs(geo1["center_x"] - geo2["center_x"]) > geo1["width"]:
            return True
        
        return False

    def _is_heading(self, paragraph_lines: List[Dict], median_font_size: float) -> bool:
        if not paragraph_lines:
            return False
        
        avg_font_size = sum(l["geometry"]["font_size"] for l in paragraph_lines) / len(paragraph_lines)
        if avg_font_size < median_font_size * 1.2:
            return False
        
        para_text = " ".join(l["text"] for l in paragraph_lines)
        if len(para_text) > 0:
            uppercase_ratio = sum(1 for c in para_text if c.isupper()) / len(para_text)
            if uppercase_ratio > 0.8:
                return True
        
        alignment = self._get_paragraph_alignment(paragraph_lines)
        if alignment == "center" and len(paragraph_lines) <= 3:
            return True
        
        if len(paragraph_lines) <= 2 and len(para_text.split()) <= 10:
            if para_text.endswith(':'):
                return True
        
        return False

    def _get_heading_level(self, paragraph_lines: List[Dict], median_font_size: float) -> int:
        if not paragraph_lines:
            return 2
        
        avg_font_size = sum(l["geometry"]["font_size"] for l in paragraph_lines) / len(paragraph_lines)
        
        size_ratio = avg_font_size / median_font_size if median_font_size > 0 else 1
        
        if size_ratio > 2.0:
            return 1
        elif size_ratio > 1.5:
            return 2
        else:
            return 3

    def _get_paragraph_alignment(self, paragraph_lines: List[Dict]) -> str:
        if not paragraph_lines:
            return "left"
        
        alignments = [l["geometry"]["alignment"] for l in paragraph_lines]
        
        left_count = alignments.count("left")
        center_count = alignments.count("center")
        right_count = alignments.count("right")
        
        if center_count > left_count and center_count > right_count:
            return "center"
        elif right_count > left_count and right_count > center_count:
            return "right"
        else:
            return "left"

    def _is_list_item(self, text: str) -> bool:
        text = text.strip()
        
        if len(text) > 2 and text[0].isdigit() and text[1] == '.':
            return True
        
        if len(text) > 3 and text[0] == '(' and text[-1] == ')':
            inner = text[1:-1].strip()
            if inner in ['i', 'ii', 'iii', 'iv', 'v', 'vi', 'vii', 'viii', 'ix', 'x']:
                return True
            if inner.isdigit() or (len(inner) == 1 and inner.isalpha()):
                return True
        
        bullet_chars = ['•', '◦', '▪', '▫', '○', '●', '□', '■', '◇', '◆', '->', '➔', '➤', '-', '—']
        if text and text[0] in bullet_chars:
            return True
        
        return False

    def _extract_tables_as_markdown(self, result) -> str:
        if not hasattr(result, 'tables') or not result.tables:
            return ""
        
        table_markdowns = []
        
        for table in result.tables:
            table_matrix = [['' for _ in range(table.column_count)] for _ in range(table.row_count)]
            
            for cell in table.cells:
                if (cell.row_index < table.row_count and 
                    cell.column_index < table.column_count):
                    table_matrix[cell.row_index][cell.column_index] = cell.content.strip()
            
            if table_matrix:
                md_lines = []
                
                for i, row in enumerate(table_matrix):
                    escaped_row = [cell.replace('|', '\\|') for cell in row]
                    md_lines.append('| ' + ' | '.join(escaped_row) + ' |')
                    
                    if i == 0:
                        separator = '| ' + ' | '.join(['---' for _ in row]) + ' |'
                        md_lines.append(separator)
                
                table_markdowns.append('\n'.join(md_lines))
        
        return '\n\n'.join(table_markdowns)

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python azure_di_extractor_md.py <file_path>")
        sys.exit(1)

    file_path = sys.argv[1]

    extractor = AzureDocumentIntelligenceExtractor()
    
    try:
        markdown = extractor.extract(file_path)
        
        print("\n" + "=" * 80)
        print("EXTRACTION RESULT (MARKDOWN)")
        print("=" * 80)
        print(markdown)
        print("=" * 80)

        out_path = file_path.rsplit(".", 1)[0] + "_extracted.md"
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(markdown)

        print(f"\nSaved to: {out_path}")
        
    except Exception as e:
        print(f"Error: {str(e)}")
        import traceback
        traceback.print_exc()