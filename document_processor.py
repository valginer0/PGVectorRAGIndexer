"""
Document processing module for loading, chunking, and preparing documents.

Supports multiple document formats with extensible loader architecture.
"""

import csv
import hashlib
import inspect
import io
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
import zipfile
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import islice
from pathlib import Path, PureWindowsPath
from typing import Any, Dict, List, Optional, Tuple, Union
import mimetypes
from xml.etree import ElementTree as ET

import numpy as np
import pandas as pd
from langchain_community.document_loaders import (
    PyPDFLoader,
    WebBaseLoader,
    UnstructuredFileLoader
)
from docx import Document as DocxDocument
from docx.opc.exceptions import PackageNotFoundError
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document

from config import get_config

try:
    from pptx import Presentation
except ImportError:
    Presentation = None

# OCR support (optional - graceful fallback if not installed)
try:
    import pytesseract
    from PIL import Image, ImageFilter, ImageOps, ImageSequence
    from pdf2image import convert_from_path
    OCR_AVAILABLE = True
except ImportError:
    OCR_AVAILABLE = False
    pytesseract = None
    Image = None
    ImageFilter = None
    ImageOps = None
    ImageSequence = None
    convert_from_path = None

try:
    from desktop_app.utils.hashing import calculate_file_hash
except ImportError:
    # Fallback if desktop_app not available (e.g. strict server environment)
    import xxhash
    def calculate_file_hash(path: Path) -> str:
        hasher = xxhash.xxh64()
        with open(path, 'rb') as f:
            while chunk := f.read(8192):
                hasher.update(chunk)
        return hasher.hexdigest()

logger = logging.getLogger(__name__)

# Indexing runs one document at a time, so a step that never returns would hold
# up every later upload.
WEB_LOAD_TIMEOUT_SECONDS = 30
DOC_CONVERSION_TIMEOUT_SECONDS = 180

# A page with less text than this and a large picture is taken for a scan that
# only has a typed stamp or page number on it, so the picture is read too.
SCANNED_PAGE_MAX_TEXT_CHARS = 200
# Pictures of a page have at least this many pixels (a Letter page at 72 dpi).
# Logos and signatures are smaller.
SCANNED_PAGE_MIN_PIXELS = 400_000

NO_TEXT_WARNING = (
    "No readable text was found in this file. It can be found by its name only."
)


class DocumentProcessingError(Exception):
    """Base exception for document processing errors."""
    pass


class UnsupportedFormatError(DocumentProcessingError):
    """Exception for unsupported document formats."""
    pass


class LoaderError(DocumentProcessingError):
    """Exception for document loading errors."""
    pass


class EncryptedPDFError(DocumentProcessingError):
    """Exception for password-protected PDF files that cannot be indexed."""
    pass


def _even_out(channel) -> "np.ndarray":
    """Divide by the brightness of the paper around each point, so shadows go."""
    small = channel.resize(
        (max(1, channel.width // 16), max(1, channel.height // 16)), Image.BILINEAR
    )
    paper = small.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(4))
    paper = np.maximum(
        np.asarray(paper.resize(channel.size, Image.BILINEAR), dtype="float32"), 1
    )
    even = np.asarray(channel, dtype="float32") / paper * 255
    return np.clip(even, 0, 255).astype("uint8")


def _read_with_score(
    image, config, layout: int, timeout: float
) -> Tuple[str, Tuple[int, int]]:
    """The text in a picture, and its score, to compare with other readings of it.

    The score is the number of letters and digits in words Tesseract is fairly sure
    of. Single Latin ones don't count: they are often specks. With as many, more
    text wins, so that an empty reading never beats one with text.
    """
    found = pytesseract.image_to_data(
        image,
        lang=config.ocr.language,
        config=f"--psm {layout}",
        timeout=timeout,
        output_type=pytesseract.Output.DICT,
    )
    text, characters, last = "", 0, None
    for i, word in enumerate(found["text"]):
        word = str(word).strip()
        if not word:
            continue
        line = (found["block_num"][i], found["par_num"][i], found["line_num"][i])
        if last is not None:
            text += " " if line == last else "\n" if line[:2] == last[:2] else "\n\n"
        text, last = text + word, line
        if float(found["conf"][i]) >= 60:
            length = sum(c.isalnum() for c in word)
            if length > 1 or not word.isascii():
                characters += length
    return text, (characters, len(text))


def ocr_image(image, config) -> str:
    """Read the text in a picture of a page.

    Reads it as it is, and with the shadows evened out: in a phone photo, text on
    the darker side of the paper is otherwise left out without any error. But that
    loses lines of some office scans and screenshots. The better reading is kept.
    Page segmentation mode 1 also detects pages that are sideways or upside down.
    It can be wrong about that, so the picture as it is is read without it (3).
    """
    image = image.convert("L" if image.mode == "L" else "RGB")  # Also drops its file format
    gray = image.convert("L")
    pixels = np.asarray(gray, dtype="int16")
    grain = np.median(np.abs(np.diff(pixels, axis=1))) if image.width > 1 else 0
    copies = [(image, 3)]

    # The evening takes the brightest spots for paper, so dark screenshots are inverted
    if np.median(pixels) < 128 and _light_on_dark(gray):
        image, gray = ImageOps.invert(image), ImageOps.invert(gray)
    even = _even_out(gray)
    copies.append((Image.fromarray(even), 1))

    # Pale blue or orange letters vanish in a grey copy, so each colour is evened
    # by itself and the darkest result kept. With grain, that only adds noise.
    if grain == 0 and image.mode != "L":
        darkest = np.minimum.reduce([_even_out(channel) for channel in image.split()])
        if (even.astype("int16") - darkest > 30).mean() > 0.001:
            copies.append((Image.fromarray(darkest), 1))

    results, problem = [], None
    end = time.monotonic() + config.ocr.timeout
    for left, (copy, layout) in zip(range(len(copies), 0, -1), copies):
        # All readings together take no longer than one is allowed to
        share = max(1, (end - time.monotonic()) / left)
        try:
            results.append(_read_with_score(copy, config, layout, share))
        except RuntimeError as e:  # Also how pytesseract reports a timeout
            logger.warning(f"One of {len(copies)} readings of a picture failed: {e}")
            problem = e
    if not results:
        raise problem
    return max(results, key=lambda r: r[1])[0]


def _light_on_dark(gray) -> bool:
    """True if most letters are brighter than what is around them."""
    gray = gray.resize((max(1, gray.width // 2), max(1, gray.height // 2)), Image.BOX)
    contrast = np.asarray(gray, dtype="int16") - np.asarray(
        gray.filter(ImageFilter.BoxBlur(10)), dtype="int16"
    )
    return bool((contrast > 40).sum() > 1.25 * (contrast < -40).sum())


def read_text_file(path: str) -> str:
    """Read a text file saved by any common Windows, Mac or Linux program."""
    data = Path(path).read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16", errors="replace")
    else:
        for encoding in ("utf-8-sig", "cp1252", "latin-1"):  # cp1252: Windows, curly quotes
            try:
                text = data.decode(encoding)
                break
            except UnicodeDecodeError:
                pass
    # Paragraphs are found by their empty lines, which Windows writes as \r\n\r\n
    return text.replace("\r\n", "\n").replace("\r", "\n")


class NoTextError(LoaderError):
    """The file could be opened but holds no text."""
    pass


@dataclass
class ProcessedDocument:
    """Container for processed document data."""
    
    document_id: str
    source_uri: str
    chunks: List[Document]
    metadata: Dict[str, Any]
    processed_at: datetime
    
    def __len__(self) -> int:
        """Return number of chunks."""
        return len(self.chunks)
    
    def get_chunk_texts(self) -> List[str]:
        """Get list of chunk texts."""
        return [chunk.page_content for chunk in self.chunks]


class DocumentLoader:
    """Base class for document loaders."""
    
    def can_load(self, source_uri: str) -> bool:
        """Check if this loader can handle the source."""
        raise NotImplementedError
    
    def load(self, source_uri: str) -> List[Document]:
        """Load document and return list of Document objects."""
        raise NotImplementedError
    
    def get_metadata(self, source_uri: str) -> Dict[str, Any]:
        """Extract metadata from source."""
        return {}


class TextDocumentLoader(DocumentLoader):
    """Loader for plain text files and Markdown."""
    
    def can_load(self, source_uri: str) -> bool:
        """Check if source is a text, Markdown, YAML, or allowed config file."""
        path = Path(source_uri)
        is_text_ext = path.suffix.lower() in ['.txt', '.md', '.markdown', '.yaml', '.yml']
        # We can't easily access config here without passing it down, 
        # but we can check common text filenames
        is_text_filename = path.name in ['LICENSE', 'Dockerfile', 'Makefile', 'Jenkinsfile']
        return is_text_ext or is_text_filename
    
    def load(self, source_uri: str) -> List[Document]:
        """Load text file with encoding detection."""
        try:
            text = read_text_file(source_uri)
        except OSError as e:
            logger.error(f"Failed to load text file {source_uri}: {e}")
            raise LoaderError(f"Text loading failed: {e}")
        return [Document(page_content=text, metadata={'source': source_uri})]
    
    def get_metadata(self, source_uri: str) -> Dict[str, Any]:
        """Get text file metadata."""
        path = Path(source_uri)
        return {
            'file_type': 'text',
            'file_size': path.stat().st_size if path.exists() else 0,
            'file_extension': path.suffix
        }


class PDFDocumentLoader(DocumentLoader):
    """Loader for PDF files with OCR fallback for scanned documents."""
    
    # Image extensions we support for OCR
    IMAGE_EXTENSIONS = ['.png', '.jpg', '.jpeg', '.tiff', '.tif', '.bmp']
    
    def can_load(self, source_uri: str) -> bool:
        """Check if source is a PDF file."""
        return source_uri.lower().endswith('.pdf')
    
    def load(self, source_uri: str, ocr_mode: str = 'auto') -> List[Document]:
        """
        Load PDF file with optional OCR fallback.
        
        Args:
            source_uri: Path to PDF file
            ocr_mode: 'skip' (no OCR), 'only' (OCR only), 'auto' (native first, OCR fallback)
            
        Raises:
            EncryptedPDFError: If PDF is password-protected
        """
        # Check for encryption first using pypdf directly
        try:
            from pypdf import PdfReader
            reader = PdfReader(source_uri)
            # Many bank statements and forms open without a password and only
            # restrict printing or editing. Those can be read.
            if reader.is_encrypted and not reader.decrypt(""):
                logger.warning(f"PDF is password-protected: {source_uri}")
                raise EncryptedPDFError(
                    f"PDF is password-protected and cannot be indexed: {source_uri}"
                )
        except EncryptedPDFError:
            raise  # Re-raise our custom exception
        except Exception as e:
            # If we can't even open the file, let the normal loader handle the error
            logger.debug(f"Could not pre-check PDF encryption: {e}")
        
        try:
            # Try native text extraction first (unless ocr_mode is 'only')
            if ocr_mode != 'only':
                loader = PyPDFLoader(source_uri)
                documents = loader.load()
                
                # Check if we got meaningful text
                total_text = ''.join(doc.page_content for doc in documents)
                if total_text.strip() and len(total_text.strip()) > 50:
                    logger.debug(f"PDF has native text ({len(total_text)} chars)")
                    if ocr_mode == 'auto':
                        self._add_scanned_pages(source_uri, documents)
                    return documents
                
                # If skip mode, return what we have (even if empty)
                if ocr_mode == 'skip':
                    logger.info(f"PDF has little/no text, OCR skipped (mode=skip)")
                    return documents
            
            # OCR fallback
            if not OCR_AVAILABLE:
                if ocr_mode == 'only':
                    raise LoaderError("OCR mode=only but pytesseract not installed")
                logger.warning(f"PDF appears scanned but OCR not available")
                return documents if ocr_mode != 'only' else []
            
            logger.info(f"Attempting OCR extraction for PDF: {source_uri}")
            return self._extract_with_ocr(source_uri)
            
        except Exception as e:
            logger.error(f"Failed to load PDF {source_uri}: {e}")
            raise LoaderError(f"PDF loading failed: {e}")
    
    @staticmethod
    def _ocr_page(source_uri: str, page_num: int) -> str:
        """Read one page with OCR.

        One page at a time keeps long scans out of memory. Without ``fmt='png'``:
        compressing a scanned page to PNG took far longer than reading it.
        """
        config = get_config()
        images = convert_from_path(
            source_uri, dpi=config.ocr.dpi, first_page=page_num, last_page=page_num
        )
        return "\n".join(ocr_image(image, config) for image in images)

    def _add_scanned_pages(self, source_uri: str, documents: List[Document]) -> None:
        """Read the scanned pages of a PDF whose other pages have typed text.

        Without this, a typed cover letter or a typed stamp on each page hides a
        scanned contract: the file counts as readable and the scan is left out.
        """
        from pypdf import PdfReader

        reader = PdfReader(source_uri)
        if reader.is_encrypted:
            reader.decrypt("")
        unread = []
        for index, document in enumerate(documents):
            if len(document.page_content.strip()) >= SCANNED_PAGE_MAX_TEXT_CHARS:
                continue
            page_index = document.metadata.get('page', index)
            try:
                if self._picture_pixels(reader.pages[page_index]) < SCANNED_PAGE_MIN_PIXELS:
                    continue
                if not OCR_AVAILABLE:
                    raise LoaderError("OCR not available")
                text = self._ocr_page(source_uri, page_index + 1).strip()
            except Exception as e:
                logger.warning(f"Could not read scanned page {page_index + 1} of {source_uri}: {e}")
                unread.append(str(page_index + 1))
                continue
            if text:
                document.page_content = f"{document.page_content.strip()}\n\n{text}".strip()
                document.metadata['extraction_method'] = 'ocr'
        if unread:
            documents[0].metadata['extraction_warning'] = (
                f"Scanned pages that could not be read: {', '.join(unread)}."
            )

    @classmethod
    def _picture_pixels(cls, container, depth: int = 0) -> int:
        """Pixels of all pictures on a PDF page, without decoding them."""
        resources = container.get("/Resources")
        resources = resources.get_object() if resources is not None else {}
        objects = resources.get("/XObject")
        total = 0
        for item in (objects.get_object() if objects is not None else {}).values():
            item = item.get_object()
            if item.get("/Subtype") == "/Image":
                total += int(item.get("/Width", 0)) * int(item.get("/Height", 0))
            elif item.get("/Subtype") == "/Form" and depth < 3:
                total += cls._picture_pixels(item, depth + 1)
        return total

    def _extract_with_ocr(self, source_uri: str) -> List[Document]:
        """Extract text from PDF using OCR."""
        from pypdf import PdfReader
        documents = []
        
        try:
            reader = PdfReader(source_uri)
            if reader.is_encrypted:
                reader.decrypt("")
            page_count = len(reader.pages)
            for page_num in range(1, page_count + 1):
                text = self._ocr_page(source_uri, page_num)
                if text.strip():
                    documents.append(Document(
                        page_content=text,
                        metadata={
                            'source': source_uri,
                            'page': page_num,
                            'extraction_method': 'ocr'
                        }
                    ))
            
            # Said only if other pages could be read; otherwise the whole file
            # is reported as having no text.
            missing = page_count - len(documents)
            if documents and missing:
                documents[0].metadata['extraction_warning'] = (
                    f"No readable text was found on {missing} of {page_count} pages."
                )
            
            logger.info(f"OCR extracted {len(documents)} pages from PDF")
            return documents
            
        except Exception as e:
            logger.error(f"OCR extraction failed: {e}")
            raise LoaderError(f"OCR extraction failed: {e}")
    
    def get_metadata(self, source_uri: str) -> Dict[str, Any]:
        """Get PDF metadata."""
        path = Path(source_uri)
        return {
            'file_type': 'pdf',
            'file_size': path.stat().st_size if path.exists() else 0,
            'file_extension': '.pdf'
        }


class ImageDocumentLoader(DocumentLoader):
    """Loader for image files using OCR."""
    
    SUPPORTED_EXTENSIONS = ['.png', '.jpg', '.jpeg', '.tiff', '.tif', '.bmp']
    
    def can_load(self, source_uri: str) -> bool:
        """Check if source is an image file."""
        return any(source_uri.lower().endswith(ext) for ext in self.SUPPORTED_EXTENSIONS)
    
    def load(self, source_uri: str, ocr_mode: str = 'auto') -> List[Document]:
        """
        Load image file using OCR.
        
        Args:
            source_uri: Path to image file
            ocr_mode: 'skip' returns empty, 'only'/'auto' runs OCR
        """
        if ocr_mode == 'skip':
            logger.info(f"Skipping image (OCR mode=skip): {source_uri}")
            return []
        
        if not OCR_AVAILABLE:
            raise LoaderError(
                f"Cannot process image {source_uri}: pytesseract not installed. "
                "Install OCR support: pip install pytesseract Pillow"
            )
        
        try:
            config = get_config()
            # Faxes and scanners save several pages in one TIFF file.
            documents = []
            with Image.open(source_uri) as source:
                page_count = getattr(source, "n_frames", 1)
                if source.format not in ("TIFF", "GIF"):
                    page_count = 1  # MPO photos hold a second, smaller copy
                for page_num, frame in enumerate(ImageSequence.Iterator(source), start=1):
                    if page_num > page_count:
                        break
                    image = self._normalize_image_for_ocr(frame)
                    text = ocr_image(image, config)
                    if not text.strip():
                        continue
                    metadata = {
                        'source': source_uri,
                        'extraction_method': 'ocr',
                        'image_format': image.format,
                        'image_size': f"{image.width}x{image.height}"
                    }
                    if page_count > 1:
                        metadata['page'] = page_num
                    documents.append(Document(page_content=text, metadata=metadata))
            
            if not documents:
                logger.warning(f"No text extracted from image: {source_uri}")
            elif len(documents) < page_count:
                documents[0].metadata['extraction_warning'] = (
                    f"No readable text was found on {page_count - len(documents)} "
                    f"of {page_count} pages."
                )
            return documents
            
        except Exception as e:
            logger.error(f"Failed to OCR image {source_uri}: {e}")
            raise LoaderError(f"Image OCR failed: {e}")

    def _normalize_image_for_ocr(self, image):
        """Normalize image data to a tesseract-safe in-memory PNG."""
        image = ImageOps.exif_transpose(image)

        if image.mode not in ("RGB", "L"):
            image = image.convert("RGB")

        # pytesseract rejects some Pillow formats (for example MPO) even when
        # the file extension is .jpg, so normalize the transient format.
        image.format = "PNG"
        return image
    
    def get_metadata(self, source_uri: str) -> Dict[str, Any]:
        """Get image metadata."""
        path = Path(source_uri)
        ext = path.suffix.lower()
        return {
            'file_type': 'image',
            'file_size': path.stat().st_size if path.exists() else 0,
            'file_extension': ext
        }


class WebDocumentLoader(DocumentLoader):
    """Loader for web URLs."""
    
    def can_load(self, source_uri: str) -> bool:
        """Check if source is a web URL."""
        return source_uri.startswith(('http://', 'https://'))
    
    def load(self, source_uri: str) -> List[Document]:
        """Load web page."""
        try:
            loader = WebBaseLoader(
                source_uri, requests_kwargs={"timeout": WEB_LOAD_TIMEOUT_SECONDS}
            )
            return loader.load()
        except Exception as e:
            logger.error(f"Failed to load web page {source_uri}: {e}")
            raise LoaderError(f"Web loading failed: {e}")
    
    def get_metadata(self, source_uri: str) -> Dict[str, Any]:
        """Get web page metadata."""
        return {
            'file_type': 'web',
            'url': source_uri
        }


class OfficeDocumentLoader(DocumentLoader):
    """Loader for Microsoft Office documents."""

    SUPPORTED_EXTENSIONS = ['.doc', '.docx', '.pptx', '.html']
    CONVERTER_CANDIDATES = ("soffice", "libreoffice")
    WINDOWS_DEFAULT_PATHS = (
        "C:\\Program Files\\LibreOffice\\program\\soffice.exe",
        "C:\\Program Files (x86)\\LibreOffice\\program\\soffice.exe",
    )

    def can_load(self, source_uri: str) -> bool:
        """Check if source is an Office document."""
        return any(source_uri.lower().endswith(ext) for ext in self.SUPPORTED_EXTENSIONS)
    
    def load(self, source_uri: str, ocr_mode: str = 'auto') -> List[Document]:
        """Load Office document based on extension."""
        lowered = source_uri.lower()
        if lowered.endswith('.docx'):
            return self._load_docx_with_pictures(source_uri, ocr_mode)
        if lowered.endswith('.doc'):
            return self._load_word_document(source_uri)
        if lowered.endswith('.html'):
            return self._load_html(source_uri)
        if lowered.endswith('.pptx'):
            return self._load_pptx_document(source_uri)
        raise UnsupportedFormatError(f"Unsupported office extension for loader: {source_uri}")

    def _load_docx_with_pictures(self, source_uri: str, ocr_mode: str) -> List[Document]:
        """Load a .docx file, and read scans pasted into one with little text."""
        try:
            documents = self._load_word_document(source_uri)
        except NoTextError:
            documents = []
        text_length = sum(len(doc.page_content) for doc in documents)
        if ocr_mode != 'skip' and OCR_AVAILABLE and text_length < SCANNED_PAGE_MAX_TEXT_CHARS:
            documents = documents + self._read_docx_pictures(source_uri)
        if not documents:
            raise NoTextError("No textual content could be extracted from the Word document.")
        return documents

    @staticmethod
    def _read_docx_pictures(source_uri: str) -> List[Document]:
        config = get_config()
        documents = []
        with zipfile.ZipFile(source_uri) as archive:
            for name in sorted(archive.namelist()):
                if not name.startswith("word/media/"):
                    continue
                try:
                    with Image.open(io.BytesIO(archive.read(name))) as image:
                        if image.width * image.height < SCANNED_PAGE_MIN_PIXELS:
                            continue
                        text = ocr_image(ImageOps.exif_transpose(image), config)
                except Exception as exc:  # for example a vector drawing
                    logger.warning(f"Could not read picture {name} in {source_uri}: {exc}")
                    continue
                if text.strip():
                    documents.append(Document(
                        page_content=text,
                        metadata={'source': source_uri, 'extraction_method': 'ocr'},
                    ))
        return documents

    @staticmethod
    def _load_html(source_uri: str) -> List[Document]:
        """Extract the text of a saved web page.

        Not with unstructured: it downloads a language model from GitHub when
        first used, so web pages could not be indexed without internet.
        """
        from bs4 import BeautifulSoup

        # As bytes, so that the encoding named in the page is used
        soup = BeautifulSoup(Path(source_uri).read_bytes(), "html.parser")
        for tag in soup(["script", "style", "noscript", "template"]):
            tag.decompose()
        for tag in soup(["td", "th"]):
            tag.append("\t")
        for tag in soup(["br", "hr"]):
            tag.replace_with("\n")
        for tag in soup([
            "title", "p", "div", "section", "article", "header", "footer", "li", "ul", "ol",
            "table", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "blockquote", "dt", "dd",
        ]):
            tag.insert(0, "\n")
            tag.append("\n")
        lines = (
            re.sub(r"[^\S\t]+", " ", line).strip() for line in soup.get_text().splitlines()
        )
        text = "\n".join(line for line in lines if line)
        if not text:
            raise NoTextError("No text was found in the web page.")
        return [Document(page_content=text, metadata={'source': source_uri})]

    def _load_pptx_document(self, source_uri: str) -> List[Document]:
        if Presentation is None:
            return self._load_pptx_with_zip(source_uri)

        try:
            return self._load_pptx_with_python_pptx(source_uri)
        except Exception as exc:
            logger.warning(
                "python-pptx load failed for %s; trying OpenXML fallback: %s",
                source_uri,
                exc,
            )
            try:
                return self._load_pptx_with_zip(source_uri)
            except LoaderError as fallback_exc:
                raise LoaderError(
                    f"PowerPoint document loading failed: {exc}; "
                    f"OpenXML fallback failed: {fallback_exc}"
                ) from fallback_exc

    def _load_pptx_with_python_pptx(self, source_uri: str) -> List[Document]:
        try:
            presentation = Presentation(source_uri)
        except Exception as exc:
            logger.error(f"Failed to load PowerPoint document {source_uri}: {exc}")
            raise LoaderError(f"PowerPoint document loading failed: {exc}")

        documents: List[Document] = []
        for slide_index, slide in enumerate(presentation.slides, start=1):
            segments = self._extract_pptx_shape_text(slide.shapes)

            try:
                notes_frame = slide.notes_slide.notes_text_frame
                if notes_frame and notes_frame.text.strip():
                    segments.append(f"Speaker notes: {notes_frame.text.strip()}")
            except Exception:
                pass

            slide_text = "\n".join(segment for segment in segments if segment.strip()).strip()
            if slide_text:
                documents.append(Document(
                    page_content=slide_text,
                    metadata={"source": source_uri, "slide": slide_index},
                ))

        if not documents:
            raise LoaderError("No textual content could be extracted from the PowerPoint document.")
        return documents

    def _load_pptx_with_zip(self, source_uri: str) -> List[Document]:
        """Extract PPTX text directly from OpenXML parts if python-pptx is unavailable."""
        documents: List[Document] = []
        try:
            with zipfile.ZipFile(source_uri) as archive:
                names = set(archive.namelist())
                slide_names = sorted(
                    (
                        name for name in names
                        if name.startswith("ppt/slides/slide") and name.endswith(".xml")
                    ),
                    key=self._pptx_part_sort_key,
                )

                for slide_index, slide_name in enumerate(slide_names, start=1):
                    slide_text = self._extract_pptx_xml_text(archive.read(slide_name))
                    notes_name = f"ppt/notesSlides/notesSlide{self._pptx_part_number(slide_name)}.xml"
                    if notes_name in names:
                        notes_text = self._extract_pptx_xml_text(archive.read(notes_name))
                        if notes_text:
                            slide_text = f"{slide_text}\nSpeaker notes: {notes_text}".strip()

                    if slide_text:
                        documents.append(Document(
                            page_content=slide_text,
                            metadata={"source": source_uri, "slide": slide_index},
                        ))
        except Exception as exc:
            logger.error(f"Failed to load PowerPoint document {source_uri}: {exc}")
            raise LoaderError(f"PowerPoint document loading failed: {exc}")

        if not documents:
            raise LoaderError("No textual content could be extracted from the PowerPoint document.")
        return documents

    def _extract_pptx_xml_text(self, xml_bytes: bytes) -> str:
        root = ET.fromstring(xml_bytes)
        segments = [
            elem.text.strip()
            for elem in root.iter()
            if elem.tag.endswith("}t") and elem.text and elem.text.strip()
        ]
        return "\n".join(segments).strip()

    def _pptx_part_sort_key(self, name: str) -> int:
        return self._pptx_part_number(name)

    def _pptx_part_number(self, name: str) -> int:
        match = re.search(r"(\d+)\.xml$", name)
        return int(match.group(1)) if match else 0

    def _extract_pptx_shape_text(self, shapes) -> List[str]:
        segments: List[str] = []
        for shape in shapes:
            if getattr(shape, "has_text_frame", False):
                text = shape.text.strip()
                if text:
                    segments.append(text)

            if getattr(shape, "has_table", False):
                for row in shape.table.rows:
                    cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                    if cells:
                        segments.append("\t".join(cells))

            nested_shapes = getattr(shape, "shapes", None)
            if nested_shapes:
                segments.extend(self._extract_pptx_shape_text(nested_shapes))
        return segments
    
    def _load_doc_with_unstructured(self, source_uri: str) -> List[Document]:
        try:
            loader = UnstructuredFileLoader(source_uri)
            documents = loader.load()
            if documents:
                return documents
            raise LoaderError(
                "Legacy .doc format is not supported. Please convert the document to .docx before uploading."
            )
        except Exception as exc:
            logger.error(f"Fallback unstructured load failed for {source_uri}: {exc}")
            raise LoaderError(
                "Legacy .doc format is not supported. Please convert the document to .docx before uploading."
            ) from exc

    def _find_converter_command(self) -> Optional[str]:
        override = os.getenv("LIBREOFFICE_PATH")
        if override:
            if Path(override).is_file() or shutil.which(override):
                return override
        for candidate in self.CONVERTER_CANDIDATES:
            located = shutil.which(candidate)
            if located:
                return located

        for win_path in self.WINDOWS_DEFAULT_PATHS:
            converted = convert_windows_path(win_path)
            if Path(converted).exists():
                return converted
        return None

    @staticmethod
    def _converter_paths(command: str, source_uri: str, output_dir: Path) -> Tuple[str, str, str]:
        """Input path, output folder and profile URL in the form the converter needs.

        From WSL the converter can be the Windows LibreOffice. It cannot open
        Linux paths, and with a Linux profile path it does not even start: it
        shows an error window that claims its bootstrap.ini is corrupt.
        """
        profile = output_dir / "profile"
        if (
            os.name == "nt"
            or not command.lower().endswith(".exe")
            or not shutil.which("wslpath")
        ):
            return source_uri, str(output_dir), profile.as_uri()

        def to_windows(path: str) -> str:
            return subprocess.check_output(
                ["wslpath", "-w", path], text=True, timeout=10
            ).strip()

        windows_dir = to_windows(str(output_dir))
        return (
            to_windows(str(Path(source_uri).absolute())),
            windows_dir,
            (PureWindowsPath(windows_dir) / "profile").as_uri(),
        )

    def _convert_doc_to_docx(self, source_uri: str) -> Optional[Path]:
        command = self._find_converter_command()
        if not command:
            logger.warning("No LibreOffice/soffice command found for automatic .doc conversion")
            return None

        with tempfile.TemporaryDirectory(prefix="doc_convert_") as tmpdir:
            output_dir = Path(tmpdir)
            try:
                source_arg, outdir_arg, profile_url = self._converter_paths(
                    command, source_uri, output_dir
                )
            except Exception as exc:
                logger.error(f"Could not prepare paths for {command}: {exc}")
                return None
            cmd = [
                command,
                # Own profile: one left locked by a killed run would block later ones.
                f"-env:UserInstallation={profile_url}",
                "--headless",
                "--convert-to",
                "docx",
                "--outdir",
                outdir_arg,
                source_arg
            ]
            try:
                subprocess.run(
                    cmd,
                    check=True,
                    # Not pipes: LibreOffice starts a child that could keep them
                    # open and block this call even after the timeout.
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=DOC_CONVERSION_TIMEOUT_SECONDS,
                )
            except Exception as exc:
                logger.error(f"Automatic .doc conversion via {command} failed for {source_uri}: {exc}")
                return None

            expected = output_dir / (Path(source_uri).stem + ".docx")
            if not expected.exists():
                logger.error(f"Conversion reported success but {expected} was not created")
                return None

            with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tmp_file:
                shutil.copyfile(expected, tmp_file.name)
                temp_path = tmp_file.name

        return Path(temp_path)

    @classmethod
    def _docx_segments(cls, root) -> List[str]:
        """Text of the paragraphs and table rows under a Word element, in order.

        python-docx's own lists leave out text boxes, form fields, accepted or
        pending insertions and tables within tables, and put tables after the text.
        """
        segments: List[str] = []

        def name(element) -> str:
            tag = element.tag
            return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""

        def paragraph(element) -> None:
            parts: List[str] = []
            boxes: List[Any] = []

            def collect(node) -> None:
                for child in node:
                    kind = name(child)
                    if kind == "t":
                        parts.append(child.text or "")
                    elif kind in ("tab", "ptab"):
                        parts.append("\t")
                    elif kind in ("br", "cr"):
                        parts.append("\n")
                    elif kind == "noBreakHyphen":
                        parts.append("-")
                    elif kind == "txbxContent":
                        boxes.append(child)
                    # Fallback repeats a text box for old versions of Word
                    elif kind not in ("pPr", "rPr", "del", "moveFrom", "Fallback"):
                        collect(child)

            collect(element)
            text = "".join(parts).strip()
            if text:
                segments.append(text)
            for box in boxes:
                walk(box)

        def walk(node) -> None:
            for child in node:
                kind = name(child)
                if kind == "p":
                    paragraph(child)
                elif kind == "tr":
                    cells = [" ".join(cls._docx_segments(cell)) for cell in cells_of(child)]
                    row = "\t".join(cell for cell in cells if cell)
                    if row:
                        segments.append(row)
                elif kind not in ("del", "moveFrom", "Fallback"):
                    walk(child)

        def cells_of(row):
            for child in row:
                if name(child) == "tc":
                    yield child
                else:  # a form field can hold a cell
                    yield from cells_of(child)

        walk(root)
        return segments

    def _extract_docx_documents(self, source_uri: str, *, original_source: Optional[str] = None) -> List[Document]:
        try:
            doc = DocxDocument(source_uri)
        except Exception as exc:
            logger.error(f"Failed to load Word document {source_uri}: {exc}")
            raise LoaderError(f"Word document loading failed: {exc}")

        headers: List[str] = []
        footers: List[str] = []
        for section in doc.sections:
            for part, found in (
                (section.header, headers), (section.first_page_header, headers),
                (section.footer, footers), (section.first_page_footer, footers),
            ):
                for segment in self._docx_segments(part._element):
                    # Not page numbers
                    if segment not in found and re.search(r"[^\W\d_]{2}", segment):
                        found.append(segment)

        text_segments = self._docx_segments(doc.element.body)
        for relation in doc.part.rels.values():
            if not relation.is_external and relation.reltype.endswith(("/footnotes", "/endnotes")):
                text_segments.extend(self._docx_segments(ET.fromstring(relation.target_part.blob)))

        # A letterhead alone doesn't make a file readable, but it is worth finding.
        full_text = "\n\n".join(headers + text_segments + footers).strip()
        if not full_text:
            raise NoTextError("No textual content could be extracted from the Word document.")

        metadata_source = original_source or source_uri
        return [Document(page_content=full_text, metadata={'source': metadata_source})]

    def _load_word_document(self, source_uri: str, *, original_source: Optional[str] = None) -> List[Document]:
        try:
            return self._extract_docx_documents(source_uri, original_source=original_source)
        except LoaderError as exc:
            # Re-raise immediately for non-legacy doc
            if not source_uri.lower().endswith('.doc'):
                raise exc

            logger.warning("python-docx cannot open legacy .doc; attempting automatic conversion")
            converted_path = self._convert_doc_to_docx(source_uri)
            if converted_path:
                try:
                    return self._extract_docx_documents(str(converted_path), original_source=original_source or source_uri)
                finally:
                    try:
                        os.remove(converted_path)
                    except OSError:
                        pass

            # Fall back to unstructured if conversion failed
            return self._load_doc_with_unstructured(source_uri)

        try:
            loader = UnstructuredFileLoader(source_uri)
            return loader.load()
        except Exception as e:
            logger.error(f"Failed to load Office document {source_uri}: {e}")
            raise LoaderError(f"Office document loading failed: {e}")
    
    def get_metadata(self, source_uri: str) -> Dict[str, Any]:
        """Get Office document metadata."""
        path = Path(source_uri)
        return {
            'file_type': 'office',
            'file_size': path.stat().st_size if path.exists() else 0,
            'file_extension': path.suffix
        }


class SpreadsheetLoader(DocumentLoader):
    """Loader for spreadsheet files (Excel, CSV)."""
    
    SUPPORTED_EXTENSIONS = ['.xlsx', '.xls', '.csv']
    
    def can_load(self, source_uri: str) -> bool:
        """Check if source is a spreadsheet."""
        return any(source_uri.lower().endswith(ext) for ext in self.SUPPORTED_EXTENSIONS)
    
    def load(self, source_uri: str) -> List[Document]:
        """Load spreadsheet and convert to documents."""
        try:
            if source_uri.lower().endswith('.csv'):
                sheets = {"": self._read_csv_rows(source_uri)}
            else:
                # Every sheet, and as text: numbers would lose the leading zeros
                # of ZIP codes, part numbers and account numbers.
                frames = pd.read_excel(source_uri, sheet_name=None, header=None, dtype=str)
                sheets = {
                    str(name): frame.fillna("").values.tolist() for name, frame in frames.items()
                }
            
            filled = {
                name: rows for name, rows in sheets.items()
                if any(str(cell).strip() for row in rows for cell in row)
            }
            documents = []
            for name, rows in filled.items():
                label = f"Sheet {name}, " if len(filled) > 1 else ""
                documents.extend(self._rows_to_documents(rows, label, source_uri))
            
            return documents
        except Exception as e:
            logger.error(f"Failed to load spreadsheet {source_uri}: {e}")
            raise LoaderError(f"Spreadsheet loading failed: {e}")

    @staticmethod
    def _read_csv_rows(source_uri: str) -> List[List[str]]:
        """Read a CSV file with any common separator and uneven rows."""
        text = read_text_file(source_uri)
        csv.field_size_limit(2**31 - 1)
        scores, ends = {}, {}
        for separator in ",;\t|":
            # The most rows with the same number of columns among the first 50 that it splits
            widths = Counter()
            reader = csv.reader(io.StringIO(text, newline=""), delimiter=separator)
            for row in islice((row for row in reader if len(row) > 1), 50):
                widths[len(row)] += 1
            scores[separator] = max(((count, width) for width, count in widths.items()), default=(0, 0))
            ends[separator] = reader.line_num

        def reading(separator: str, lines: List[str]) -> Tuple[Dict[int, int], set, Dict[int, str]]:
            """The lines that it splits with their number of columns, those that it leaves
            whole, and the quoted values in the former."""
            s = re.escape(separator)
            field = re.compile(
                rf'(?:{s}|^)(?:"([^"]*(?:""[^"]*)*)"(?=[ \t]*(?:{s}|[\r\n]|$)))?[^{s}\r\n]*'
            )
            split, whole, quoted, start = {}, set(), {}, 0
            reader = csv.reader(lines, delimiter=separator)
            for row in reader:
                record = "".join(lines[start:reader.line_num])
                numbers = range(start, reader.line_num)
                start = reader.line_num
                if len(row) == 1:
                    whole.update(numbers)
                else:
                    split.update(dict.fromkeys(numbers, len(row)))
                    if '"' in record:
                        quoted.update(dict.fromkeys(numbers, "".join(field.findall(record))))
            return split, whole, quoted

        best = max(scores, key=scores.get)
        # A list or decimal commas in every row look like columns too. But a semicolon doesn't
        # split the column names "name,notes", and a comma keeps the value "red;green" together.
        # Many more columns are rather a real table below a title with the other separator.
        compared = set()
        for other in 2 * sorted(scores, key=scores.get, reverse=True):
            if scores[other][0] == scores[best][0] == 50 and other != best and (best, other) not in compared:
                compared.add((best, other))
                lines = list(islice(io.StringIO(text, newline=""), max(ends[other], ends[best])))
                split, whole, quoted = reading(best, lines)
                other_split, other_whole, other_quoted = reading(other, lines)
                few_more = scores[best][1] <= scores[other][1] + 1
                usual = [line for line, width in split.items() if width == scores[best][1]]
                # Values that had to be quoted show that the chosen separator is right
                needed = re.search(rf'[{re.escape(best + other)}"\r\n]', "".join(quoted.values()))
                if (
                    (few_more and whole & other_split.keys()
                     or all(best in other_quoted.get(line, "") for line in usual))
                    and not (needed or split.keys() & other_whole)
                ):
                    best = other
        return list(csv.reader(io.StringIO(text, newline=""), delimiter=best))

    @staticmethod
    def _rows_to_documents(rows: List[List[Any]], label: str, source_uri: str) -> List[Document]:
        """One document per row, each value with its column name."""
        rows = [[str(cell).strip() for cell in row] for row in rows]
        filled = [[i for i, cell in enumerate(row) if cell] for row in rows]

        def first_names(columns: int) -> int:
            # The column names come first, except for a title or notes above the table.
            # In a table of two columns, the corner above the row names is often empty.
            enough = columns // 2 + 1
            return next(
                i for i, cells in enumerate(filled)
                if len(cells) >= enough or (cells and enough == 2 and not rows[i][0])
            )

        columns = max(map(len, filled))
        header_index = first_names(columns)
        # If the table has already begun above that one, it is only a row with a remark
        # far to the right. Fewer than five rows above it can also be titles, and so
        # can more, if the wide rows aren't the exception.
        alike = Counter(tuple(cells) for cells in filled if len(cells) > 2).most_common(1)
        wide = sum(len(cells) > columns // 2 for cells in filled)
        if (alike and alike[0][1] > 2 * wide
                and filled[:header_index].count(list(alike[0][0])) >= 5):
            header_index = first_names(len(alike[0][0]))
        header = rows[header_index]

        def document(text: str, row_index: int) -> Document:
            return Document(
                page_content=text, metadata={'row_index': row_index, 'source': source_uri}
            )

        documents = [
            document(label + ", ".join(cell for cell in row if cell), 0)
            for row in rows[:header_index] if any(row)
        ]
        data = rows[header_index + 1:]
        if not any(any(row) for row in data):
            documents.append(document(label + ", ".join(cell for cell in header if cell), 0))
        for index, row in enumerate(data):
            values = [
                f"{header[i] if i < len(header) and header[i] else f'Column {i + 1}'}: {value}"
                for i, value in enumerate(row) if value
            ]
            if values:
                documents.append(document(f"{label}Row {index + 1}: " + ", ".join(values), index))
        return documents
    
    def get_metadata(self, source_uri: str) -> Dict[str, Any]:
        """Get spreadsheet metadata."""
        path = Path(source_uri)
        return {
            'file_type': 'spreadsheet',
            'file_size': path.stat().st_size if path.exists() else 0,
            'file_extension': path.suffix
        }


class DocumentProcessor:
    """
    Main document processor for loading, chunking, and preparing documents.
    
    Orchestrates document loading, text splitting, and metadata extraction.
    """
    
    def __init__(self):
        """Initialize document processor."""
        self.config = get_config()
        self.loaders: List[DocumentLoader] = [
            TextDocumentLoader(),
            PDFDocumentLoader(),
            ImageDocumentLoader(),  # OCR for images
            WebDocumentLoader(),
            OfficeDocumentLoader(),
            SpreadsheetLoader()
        ]
        
        # Initialize text splitter
        self.text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=self.config.chunking.size,
            chunk_overlap=self.config.chunking.overlap,
            separators=self.config.chunking.separators,
            length_function=len
        )
    
    def _get_loader(self, source_uri: str) -> Optional[DocumentLoader]:
        """Get appropriate loader for source."""
        for loader in self.loaders:
            if loader.can_load(source_uri):
                return loader
        return None
    
    def _generate_document_id(self, source_uri: str) -> str:
        """Generate unique document ID from source URI."""
        # Use SHA256 hash of source URI for consistent IDs
        return hashlib.sha256(source_uri.encode()).hexdigest()[:16]

    def _display_source_uri(
        self,
        source_uri: str,
        custom_metadata: Optional[Dict[str, Any]]
    ) -> str:
        """Return the user-facing source path/name for metadata fallback text."""
        metadata = custom_metadata or {}
        for key in ("custom_source_uri", "display_name", "original_filename"):
            value = metadata.get(key)
            if value:
                return str(value)
        return source_uri

    def _display_filename(self, display_source: str) -> str:
        """Extract a filename from either POSIX or Windows-style paths."""
        parts = re.split(r"[\\/]+", display_source.strip())
        return parts[-1] if parts and parts[-1] else display_source

    def _metadata_fallback_document(
        self,
        source_uri: str,
        custom_metadata: Optional[Dict[str, Any]]
    ) -> Optional[Document]:
        """Create a searchable metadata-only document for textless media files."""
        display_source = self._display_source_uri(source_uri, custom_metadata)
        ext = Path(display_source).suffix.lower() or Path(source_uri).suffix.lower()
        if ext not in (self.IMAGE_EXTENSIONS | {'.pdf'}):
            return None

        filename = self._display_filename(display_source)
        file_type = "image" if ext in self.IMAGE_EXTENSIONS else "pdf"
        content = "\n".join([
            f"File name: {filename}",
            f"File path: {display_source}",
            f"File type: {file_type} ({ext})",
            "Text extraction: no readable text was found by native extraction or OCR.",
        ])
        return Document(
            page_content=content,
            metadata={
                'source': display_source,
                'file_type': file_type,
                'file_extension': ext,
                'extraction_method': 'metadata_fallback',
                'content_warning': 'no_text_extracted',
            }
        )

    def _has_loaded_content(self, documents: List[Document]) -> bool:
        return any((doc.page_content or '').strip() for doc in documents)
    
    def _validate_source(self, source_uri: str) -> None:
        """Validate source URI."""
        # Check if it's a web URL
        if source_uri.startswith(('http://', 'https://')):
            return
        
        # Check if it's a local file
        path = Path(source_uri)
        if not os.path.exists(source_uri):
            raise FileNotFoundError(f"Source file not found: {source_uri}")
        
        # Check file size
        if path.is_file():
            max_size = self.config.max_file_size_mb
            max_size_bytes = max_size * 1024 * 1024
            if max_size > 0 and path.stat().st_size > max_size_bytes:
                raise DocumentProcessingError(
                    f"File too large: {path.stat().st_size} bytes "
                    f"(max: {max_size_bytes} bytes)"
                )
        
        # Check extension or filename
        is_supported_extension = path.suffix.lower() in self.config.supported_extensions
        is_supported_filename = path.name in self.config.supported_filenames
        
        if not (is_supported_extension or is_supported_filename):
            raise UnsupportedFormatError(
                f"Unsupported file: {path.name} (extension: {path.suffix})"
            )
    
    @staticmethod
    def _unreadable_file_problem(source_uri: str) -> Optional[str]:
        """Say in plain words why a file can't be read, if its first bytes show it."""
        if source_uri.startswith(('http://', 'https://')) or not os.path.isfile(source_uri):
            return None
        with open(source_uri, 'rb') as f:
            start = f.read(8)
        if not start:
            return "The file is empty (0 bytes)."
        if Path(source_uri).suffix.lower() in ('.docx', '.xlsx', '.pptx'):
            if start == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
                return (
                    "The file is password-protected, or an old Office file with a new "
                    "extension. Save it without a password in the current format and "
                    "add it again."
                )
            if not zipfile.is_zipfile(source_uri):
                return "The file is damaged or is not a real Office file."
        return None
    
    # File extensions that are purely image-based (always need OCR)
    IMAGE_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.gif', '.tiff', '.tif', '.bmp', '.webp'}
    
    # File extensions that always have native text (never need OCR)
    NATIVE_TEXT_EXTENSIONS = {'.txt', '.md', '.doc', '.docx', '.pptx', '.html'}
    
    def _is_ocr_only_file(self, source_uri: str) -> bool:
        """
        Check if file requires OCR (image) vs has native text.
        
        Returns True for files that REQUIRE OCR:
        - Image files (.png, .jpg, .tiff, etc.)
        - Scanned PDFs (detected by trying native extraction first)
        
        Returns False for files that have NATIVE TEXT:
        - .txt, .md, .doc, .docx, .pptx, .html
        - PDFs with extractable native text
        """
        ext = Path(source_uri).suffix.lower()
        
        # Images always require OCR
        if ext in self.IMAGE_EXTENSIONS:
            return True
        
        # Native text files never require OCR
        if ext in self.NATIVE_TEXT_EXTENSIONS:
            return False
        
        # PDFs need checking - try native extraction first
        if ext == '.pdf':
            try:
                from pypdf import PdfReader
                reader = PdfReader(source_uri)
                
                # Locked with a password: will fail with EncryptedPDFError later
                if reader.is_encrypted and not reader.decrypt(""):
                    return False
                
                # Try to extract text from first few pages
                text_found = False
                for i, page in enumerate(reader.pages[:3]):  # Check first 3 pages
                    text = page.extract_text() or ''
                    if text.strip():
                        text_found = True
                        break
                
                # If no native text found, it's likely scanned
                return not text_found
                
            except Exception:
                # If we can't read it, let it proceed normally
                return False
        
        # Unknown - let it process normally
        return False
    
    def process(
        self,
        source_uri: str,
        custom_metadata: Optional[Dict[str, Any]] = None,
        ocr_mode: Optional[str] = None
    ) -> ProcessedDocument:
        """
        Process document from source URI.
        
        Args:
            source_uri: Path or URL to document
            custom_metadata: Optional custom metadata to add
            ocr_mode: OCR processing mode ('skip', 'only', 'auto', or None for config default)
            
        Returns:
            ProcessedDocument with chunks and metadata
            
        Raises:
            DocumentProcessingError: If processing fails
            UnsupportedFormatError: If format is not supported
        """
        logger.info(f"Processing document: {source_uri}")
        
        # Use config default if not specified
        if ocr_mode is None:
            ocr_mode = self.config.ocr.mode
        
        # OCR mode "only" - skip files that don't require OCR
        if ocr_mode == 'only':
            if not source_uri.startswith(('http://', 'https://')):
                if not self._is_ocr_only_file(source_uri):
                    logger.info(f"Skipping non-OCR file (ocr_mode=only): {source_uri}")
                    raise DocumentProcessingError(
                        f"Skipped: file has native text (ocr_mode=only): {source_uri}"
                    )
        
        # Validate source
        self._validate_source(source_uri)
        
        problem = self._unreadable_file_problem(source_uri)
        if problem:
            raise LoaderError(problem)
        
        # Calculate file hash if it's a local file. Upload endpoints may pass a
        # precomputed hash so large files are not read twice before parsing.
        metadata_overrides = custom_metadata or {}
        file_hash = metadata_overrides.get('file_hash')
        if file_hash is None and not source_uri.startswith(('http://', 'https://')):
            file_hash = calculate_file_hash(Path(source_uri))
        
        # Get appropriate loader
        loader = self._get_loader(source_uri)
        if not loader:
            raise UnsupportedFormatError(
                f"No loader available for: {source_uri}"
            )
        
        # Load document (pass ocr_mode if loader supports it)
        try:
            # Check if loader accepts ocr_mode parameter
            sig = inspect.signature(loader.load)
            if 'ocr_mode' in sig.parameters:
                documents = loader.load(source_uri, ocr_mode=ocr_mode)
            else:
                documents = loader.load(source_uri)
            
            # Sanitize content (remove null bytes which Postgres rejects)
            for doc in documents:
                if doc.page_content:
                    doc.page_content = doc.page_content.replace('\x00', '')

            if not self._has_loaded_content(documents):
                fallback_doc = self._metadata_fallback_document(source_uri, custom_metadata)
                if fallback_doc:
                    logger.warning(
                        "No text extracted from %s; indexing metadata fallback",
                        source_uri,
                    )
                    documents = [fallback_doc]
                else:
                    raise LoaderError("No content loaded from document")
        except DocumentProcessingError:
            raise
        except LoaderError as e:
            # Preserve loader-specific message (e.g., legacy .doc conversion hint)
            raise e
        except Exception as e:
            logger.error(f"Failed to load document: {e}")
            cause = getattr(e, "__cause__", None) or getattr(e, "__context__", None)
            if isinstance(cause, LoaderError):
                raise cause
            raise DocumentProcessingError(f"Document loading failed: {e}") from e
        
        # Kept with the document, so that the app can tell the user.
        warnings = [
            doc.metadata.pop('extraction_warning') for doc in documents
            if 'extraction_warning' in doc.metadata
        ]
        if any(doc.metadata.get('content_warning') == 'no_text_extracted' for doc in documents):
            warnings.append(NO_TEXT_WARNING)
        
        # Split into chunks
        try:
            chunks = self.text_splitter.split_documents(documents)
            logger.info(f"Split document into {len(chunks)} chunks")
        except Exception as e:
            logger.error(f"Failed to split document: {e}")
            raise DocumentProcessingError(f"Chunking failed: {e}")
        
        # Generate document ID
        document_id = self._generate_document_id(source_uri)
        
        # Collect metadata
        metadata = loader.get_metadata(source_uri)
        metadata.update({
            'document_id': document_id,
            'source_uri': source_uri,
            'chunk_count': len(chunks),
            'chunking_config': {
                'chunk_size': self.config.chunking.size,
                'chunk_overlap': self.config.chunking.overlap
            },
            'file_hash': file_hash,
            'processed_at': datetime.now(timezone.utc).isoformat()
        })
        
        if warnings:
            metadata['extraction_warning'] = " ".join(warnings)
        
        # Add custom metadata
        if custom_metadata:
            metadata.update(custom_metadata)
        
        return ProcessedDocument(
            document_id=document_id,
            source_uri=source_uri,
            chunks=chunks,
            metadata=metadata,
            processed_at=datetime.now(timezone.utc)
        )
    
    def process_batch(
        self,
        source_uris: List[str],
        custom_metadata: Optional[Dict[str, Any]] = None
    ) -> List[ProcessedDocument]:
        """
        Process multiple documents.
        
        Args:
            source_uris: List of paths or URLs
            custom_metadata: Optional custom metadata for all documents
            
        Returns:
            List of ProcessedDocument objects
        """
        processed_docs = []
        
        for source_uri in source_uris:
            try:
                doc = self.process(source_uri, custom_metadata)
                processed_docs.append(doc)
            except Exception as e:
                logger.error(f"Failed to process {source_uri}: {e}")
                # Continue with other documents
        
        return processed_docs


def convert_windows_path(path: str) -> str:
    """
    Convert Windows path to WSL path if needed.
    
    Args:
        path: Windows or WSL path
        
    Returns:
        WSL-compatible path
    """
    # Handle UNC paths pointing to WSL
    if path.startswith("\\\\wsl.localhost\\"):
        no_prefix = path.replace("\\wsl.localhost\\", "", 1)
        unix_path = no_prefix.replace('\\', '/')
        logger.info(f"Converted WSL UNC path: {path} -> /{unix_path.lstrip('/')}")
        return "/" + unix_path.lstrip('/')

    # Check if it's a Windows path (e.g., C:\...)
    if len(path) > 1 and path[1] == ':' and path[0].isalpha():
        drive_letter = path[0].lower()
        # Convert C:\Users\... to /mnt/c/Users/...
        wsl_path = f"/mnt/{drive_letter}/{path[3:].replace(chr(92), '/')}"
        logger.info(f"Converted Windows path: {path} -> {wsl_path}")
        return wsl_path

    return path
