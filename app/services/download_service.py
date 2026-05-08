# import logging
# import tempfile
# import uuid
# from enum import Enum
# from pathlib import Path

# logger = logging.getLogger(__name__)


# #Formats 

# class DownloadFormat(str, Enum):
#     PDF  = "pdf"
#     DOCX = "docx"
#     ODT  = "odt"
#     TXT  = "txt"
#     HTML = "html"


# _FORMAT_META: dict[DownloadFormat, tuple[str, str, str]] = {
#     DownloadFormat.PDF:  ("pdf",  "pdf",  "application/pdf"),
#     DownloadFormat.DOCX: ("docx", "docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
#     DownloadFormat.ODT:  ("odt",  "odt",  "application/vnd.oasis.opendocument.text"),
#     DownloadFormat.TXT:  ("plain","txt",  "text/plain"),
#     DownloadFormat.HTML: ("html", "html", "text/html"),
# }


# #  HTML wrapper

# _HTML_TEMPLATE = """\
# <!DOCTYPE html>
# <html>
# <head>
#   <meta charset="utf-8">
#   <style>
#     body {{
#       font-family: {font_family};
#       font-size: 12pt;
#       line-height: 1.6;
#       color: #000;
#       margin: 2.54cm;
#     }}
#     h1,h2,h3,h4,h5,h6 {{ margin-top:1em; margin-bottom:0.4em; font-weight:bold; }}
#     p  {{ margin: 0 0 0.6em 0; }}
#     table {{ border-collapse:collapse; width:100%; margin:1em 0; }}
#     th,td {{ border:1px solid #000; padding:6px 10px; text-align:left; vertical-align:top; }}
#     th    {{ background-color:#f0f0f0; font-weight:bold; }}
#     img   {{ max-width:100%; height:auto; }}
#     ul,ol {{ margin:0.5em 0 0.5em 2em; }}
#     blockquote {{ margin:1em 2em; padding-left:1em; border-left:3px solid #ccc; }}
#     .field-marker {{
#       background-color: transparent !important;
#       border: none !important;
#       padding: 0 !important;
#       color: inherit !important;
#     }}
#     /* Strip track-change styling for export */
#     ins[data-type="added"] {{
#       background: none !important;
#       color: inherit !important;
#       text-decoration: none !important;
#       border: none !important;
#       padding: 0 !important;
#     }}
#     del[data-type="deleted"] {{
#       display: none !important;
#     }}
#   </style>
# </head>
# <body>
# {body}
# </body>
# </html>
# """



# def _ensure_pandoc() -> None:
    
#     import pypandoc

#     try:
#         pypandoc.get_pandoc_version()          
#     except OSError:
#         logger.warning("Pandoc not found — downloading automatically via pypandoc...")
#         pypandoc.download_pandoc(delete_installer=True)
#         logger.info("Pandoc downloaded successfully.")



# async def convert_html_to_format(
#     html_content: str,
#     fmt: DownloadFormat,
#     filename: str = "document",
#     font_family: str = "Times New Roman, Times, serif",
# ) -> tuple[bytes, str, str]:
#     pandoc_fmt, ext, mime = _FORMAT_META[fmt]
#     safe_name = _safe_filename(filename)
#     wrapped   = _HTML_TEMPLATE.format(font_family=font_family, body=html_content)
#     if fmt == DownloadFormat.HTML:
#         return wrapped.encode("utf-8"), f"{safe_name}.html", mime

#     _ensure_pandoc()

#     file_bytes = _convert_with_pandoc(wrapped, pandoc_fmt, ext, fmt)
#     return file_bytes, f"{safe_name}.{ext}", mime


# # Pandoc conversion 

# def _convert_with_pandoc(
#     html: str,
#     pandoc_fmt: str,
#     ext: str,
#     fmt: DownloadFormat,
# ) -> bytes:
#     import pypandoc

#     rid = uuid.uuid4().hex
#     tmp_dir = Path(tempfile.mkdtemp(prefix=f"pandoc_{rid}_"))

#     try:
#         input_file  = tmp_dir / "input.html"
#         output_file = tmp_dir / f"output.{ext}"

#         input_file.write_text(html, encoding="utf-8")

#         extra_args = _build_extra_args(fmt)

#         pypandoc.convert_file(
#             str(input_file),
#             pandoc_fmt,
#             outputfile=str(output_file),
#             extra_args=extra_args,
#         )

#         if not output_file.exists():
#             raise RuntimeError(
#                 f"Pandoc produced no output for format '{fmt.value}'."
#             )

#         data = output_file.read_bytes()
#         logger.info("Pandoc converted to %s (%d bytes)", fmt.value, len(data))
#         return data

#     except RuntimeError:
#         raise
#     except Exception as exc:
#         logger.error("Pandoc conversion error: %s", exc)
#         raise RuntimeError(f"Pandoc conversion failed: {exc}") from exc
#     finally:
#         import shutil
#         shutil.rmtree(tmp_dir, ignore_errors=True)


# def _build_extra_args(fmt: DownloadFormat) -> list[str]:
#     """Extra pandoc CLI args per format."""
#     args = [
#         "--standalone",
#         "--wrap=none",
#     ]
   
#     return args



# def _safe_filename(name: str) -> str:
#     keep = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_. ")
#     return ("".join(c if c in keep else "_" for c in name).strip()) or "document"









import logging
import tempfile
import uuid
from enum import Enum
from pathlib import Path
import re

logger = logging.getLogger(__name__)


class DownloadFormat(str, Enum):
    PDF  = "pdf"
    DOCX = "docx"
    ODT  = "odt"
    TXT  = "txt"
    HTML = "html"


_FORMAT_META: dict[DownloadFormat, tuple[str, str, str]] = {
    DownloadFormat.PDF:  ("pdf",  "pdf",  "application/pdf"),
    DownloadFormat.DOCX: ("docx", "docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    DownloadFormat.ODT:  ("odt",  "odt",  "application/vnd.oasis.opendocument.text"),
    DownloadFormat.TXT:  ("plain","txt",  "text/plain"),
    DownloadFormat.HTML: ("html", "html", "text/html"),
}

# CSS font-family → clean font name Pandoc/Word understands
_FONT_MAP = {
    "times new roman": "Times New Roman",
    "times":           "Times New Roman",
    "arial":           "Arial",
    "helvetica":       "Arial",          # Word doesn't have Helvetica; Arial is the fallback
    "georgia":         "Georgia",
    "garamond":        "Garamond",
    "palatino":        "Palatino Linotype",
    "palatino linotype": "Palatino Linotype",
    "book antiqua":    "Book Antiqua",
    "calibri":         "Calibri",
    "verdana":         "Verdana",
    "trebuchet ms":    "Trebuchet MS",
    "courier new":     "Courier New",
    "courier":         "Courier New",
}


def _resolve_font(css_font_family: str) -> str:
    """
    Extract the first usable font name from a CSS font-family string.
    e.g. 'Palatino, serif' → 'Palatino Linotype'
         'Calibri, sans-serif' → 'Calibri'
    """
    # Split on commas, strip quotes and whitespace
    candidates = [
        f.strip().strip('"').strip("'").lower()
        for f in css_font_family.split(",")
    ]
    for c in candidates:
        if c in _FONT_MAP:
            return _FONT_MAP[c]
        # Try partial match for fonts not in map
        if c not in ("serif", "sans-serif", "monospace", "cursive", "fantasy"):
            # Return it title-cased as a best effort
            return c.title()
    return "Times New Roman"  # safe fallback


_HTML_TEMPLATE = """\
<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <style>
    body {{
      font-family: "{font_name}", serif;
      font-size: 12pt;
      line-height: 1.6;
      color: #000;
      margin: 2.54cm;
    }}
    h1 {{ font-size: 18pt; font-weight: bold; margin-top: 12pt; margin-bottom: 6pt; }}
    h2 {{ font-size: 16pt; font-weight: bold; margin-top: 12pt; margin-bottom: 6pt; }}
    h3 {{ font-size: 14pt; font-weight: bold; margin-top: 12pt; margin-bottom: 6pt; }}
    h4, h5, h6 {{ font-size: 12pt; font-weight: bold; margin-top: 10pt; margin-bottom: 4pt; }}
    p  {{ margin: 0 0 8pt 0; }}
    /* ── Tables ── */
    table {{
      border-collapse: collapse;
      width: 100%;
      margin: 12pt 0;
      font-family: "{font_name}", serif;
    }}
    th, td {{
      border: 1px solid #000000;
      padding: 6pt 8pt;
      text-align: left;
      vertical-align: top;
    }}
    th {{
      background-color: #f0f0f0;
      font-weight: bold;
    }}
    /* ── Lists ── */
    ul, ol {{ margin: 6pt 0 6pt 24pt; padding: 0; }}
    li {{ margin-bottom: 3pt; }}
    /* ── Inline ── */
    strong, b {{ font-weight: bold; }}
    em, i {{ font-style: italic; }}
    u {{ text-decoration: underline; }}
    s, strike {{ text-decoration: line-through; }}
    blockquote {{ margin: 8pt 24pt; padding-left: 8pt; border-left: 3px solid #ccc; }}
    img {{ max-width: 100%; height: auto; }}
    /* ── Field markers — render as plain text in export ── */
    .field-marker {{
      background-color: transparent !important;
      border: none !important;
      padding: 0 !important;
      color: inherit !important;
      font-style: inherit !important;
    }}
    /* ── Strip track-change styling ── */
    ins[data-type="added"] {{
      background: none !important;
      color: inherit !important;
      text-decoration: none !important;
      border: none !important;
      padding: 0 !important;
    }}
    del[data-type="deleted"] {{
      display: none !important;
    }}
  </style>
</head>
<body>
{body}
</body>
</html>
"""


def _clean_html_for_export(html: str) -> str:
    """
    Strip or normalise browser-only artifacts before handing to Pandoc.
    """
    # 1. Remove data-paragraph-id and other editor-only attributes
    html = re.sub(r'\s*data-paragraph-id="[^"]*"', '', html)
    html = re.sub(r'\s*data-change-id="[^"]*"', '', html)

    # 2. Unwrap field markers — keep inner text, drop the span wrapper
    #    <span class="field-marker" ...>VALUE</span>  →  VALUE
    html = re.sub(
        r'<span[^>]*class="[^"]*field-marker[^"]*"[^>]*>(.*?)</span>',
        r'\1',
        html,
        flags=re.DOTALL,
    )

    # 3. Remove deleted track-change segments entirely
    html = re.sub(
        r'<del[^>]*data-type="deleted"[^>]*>.*?</del>',
        '',
        html,
        flags=re.DOTALL,
    )

    # 4. Unwrap added track-change marks (keep the text)
    html = re.sub(
        r'<ins[^>]*data-type="added"[^>]*>(.*?)</ins>',
        r'\1',
        html,
        flags=re.DOTALL,
    )

    # 5. Ensure table borders are inline so Pandoc picks them up
    #    (Pandoc ignores stylesheet rules for DOCX table borders)
    html = re.sub(
        r'<table(?![^>]*style=)[^>]*>',
        '<table style="border-collapse:collapse;width:100%;">',
        html,
    )
    html = re.sub(
        r'<th(?![^>]*style=)([^>]*)>',
        r'<th style="border:1px solid #000;padding:6pt 8pt;background:#f0f0f0;font-weight:bold;"\1>',
        html,
    )
    html = re.sub(
        r'<td(?![^>]*style=)([^>]*)>',
        r'<td style="border:1px solid #000;padding:6pt 8pt;"\1>',
        html,
    )

    return html


def _ensure_pandoc() -> None:
    import pypandoc
    try:
        pypandoc.get_pandoc_version()
    except OSError:
        logger.warning("Pandoc not found — downloading automatically via pypandoc...")
        pypandoc.download_pandoc(delete_installer=True)
        logger.info("Pandoc downloaded successfully.")


async def convert_html_to_format(
    html_content: str,
    fmt: DownloadFormat,
    filename: str = "document",
    font_family: str = "Times New Roman, Times, serif",
) -> tuple[bytes, str, str]:
    pandoc_fmt, ext, mime = _FORMAT_META[fmt]
    safe_name = _safe_filename(filename)

    # Resolve to a clean font name Word understands
    font_name = _resolve_font(font_family)

    # Clean editor artifacts from the HTML
    cleaned_body = _clean_html_for_export(html_content)

    wrapped = _HTML_TEMPLATE.format(font_name=font_name, body=cleaned_body)

    if fmt == DownloadFormat.HTML:
        return wrapped.encode("utf-8"), f"{safe_name}.html", mime

    _ensure_pandoc()
    file_bytes = _convert_with_pandoc(wrapped, pandoc_fmt, ext, fmt, font_name)
    return file_bytes, f"{safe_name}.{ext}", mime


def _convert_with_pandoc(
    html: str,
    pandoc_fmt: str,
    ext: str,
    fmt: DownloadFormat,
    font_name: str = "Times New Roman",
) -> bytes:
    import pypandoc

    rid = uuid.uuid4().hex
    tmp_dir = Path(tempfile.mkdtemp(prefix=f"pandoc_{rid}_"))

    try:
        input_file  = tmp_dir / "input.html"
        output_file = tmp_dir / f"output.{ext}"

        input_file.write_text(html, encoding="utf-8")

        extra_args = _build_extra_args(fmt, font_name)

        pypandoc.convert_file(
            str(input_file),
            pandoc_fmt,
            outputfile=str(output_file),
            extra_args=extra_args,
        )

        if not output_file.exists():
            raise RuntimeError(f"Pandoc produced no output for format '{fmt.value}'.")

        data = output_file.read_bytes()
        logger.info("Pandoc converted to %s (%d bytes)", fmt.value, len(data))
        return data

    except RuntimeError:
        raise
    except Exception as exc:
        logger.error("Pandoc conversion error: %s", exc)
        raise RuntimeError(f"Pandoc conversion failed: {exc}") from exc
    finally:
        import shutil
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _build_extra_args(fmt: DownloadFormat, font_name: str = "Times New Roman") -> list[str]:
    args = ["--standalone", "--wrap=none"]

    if fmt == DownloadFormat.DOCX:
        # Tell Pandoc which font to use for the DOCX body text
        args += [
            f"--variable=mainfont:{font_name}",
            "--variable=fontsize:12pt",
        ]

    return args


def _safe_filename(name: str) -> str:
    keep = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_. ")
    return ("".join(c if c in keep else "_" for c in name).strip()) or "document"