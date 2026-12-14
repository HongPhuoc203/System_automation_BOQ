import subprocess

import ezdxf

from app.services.dwg_converter import DwgConversionError


CAD_INPUT_ERRORS = (ezdxf.DXFError, OSError, ValueError, DwgConversionError, subprocess.SubprocessError)
CAD_INPUT_ERROR_MESSAGE = "Không đọc được tệp CAD. Kiểm tra định dạng DWG/DXF hoặc xuất lại bản vẽ rồi thử lại."
