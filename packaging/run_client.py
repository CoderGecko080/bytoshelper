"""PyInstaller entry for the Bytos Helper window.

Imports below are intentional. They give the freezer a static view of the
libraries the window loads later, while a task is running.
"""

import cryptography  # noqa: F401
import httpx  # noqa: F401
import openpyxl  # noqa: F401
import pandas  # noqa: F401
import pdfplumber  # noqa: F401
import pypdf  # noqa: F401
from docx import Document  # noqa: F401
from PIL import Image  # noqa: F401
from PySide6.QtWidgets import QApplication  # noqa: F401

from bytoshelper.client.__main__ import main

if __name__ == "__main__":
    main()
