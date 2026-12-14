from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
from pathlib import Path

from app.core.config import settings

logger = logging.getLogger(__name__)


class DwgConversionError(RuntimeError):
    """Raised when DWG -> DXF conversion via ODA File Converter fails."""


def convert_dwg_to_dxf(dwg_path: str | Path, output_dir: str | Path) -> Path:
    """
    Convert a .dwg file to .dxf.
    Primary: ODA File Converter CLI (supports R12 through ACAD2018+ / AC1032).
    Fallback: LibreDWG `dwg2dxf` CLI (open-source, works well for AC1018/AC1021).
    """
    src = Path(dwg_path)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    oda_bin = settings.ODA_CONVERTER_PATH
    has_oda = Path(oda_bin).exists() or shutil.which(oda_bin) is not None
    dwg2dxf_bin = shutil.which("dwg2dxf")

    if not has_oda and not dwg2dxf_bin:
        raise DwgConversionError(
            f"Neither ODAFileConverter ('{oda_bin}') nor LibreDWG 'dwg2dxf' was found. "
            "Install ODA File Converter (.deb in backend/installers/) or libredwg-tools, or upload .dxf directly."
        )

    if has_oda:
        with tempfile.TemporaryDirectory(prefix="oda_in_") as tmp_in:
            tmp_in_path = Path(tmp_in)
            copied_dwg = tmp_in_path / src.name
            shutil.copy2(src, copied_dwg)

            cmd = [
                oda_bin,
                str(tmp_in_path),
                str(out_dir),
                "ACAD2018",
                "DXF",
                "0",
                "1",
            ]
            # Run under xvfb-run if available on headless Linux containers
            if shutil.which("xvfb-run"):
                cmd = ["xvfb-run", "-a", *cmd]

            logger.info("Running ODA converter: %s", " ".join(cmd))
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            if proc.returncode != 0:
                raise DwgConversionError(
                    f"ODAFileConverter exited with code {proc.returncode}: {proc.stderr or proc.stdout}"
                )

        expected_dxf = out_dir / f"{src.stem}.dxf"
        if not expected_dxf.exists():
            dxf_files = list(out_dir.glob("*.dxf"))
            if not dxf_files:
                raise DwgConversionError("ODAFileConverter completed but no .dxf file was produced.")
            return dxf_files[0]

        return expected_dxf

    # Fallback: LibreDWG dwg2dxf
    assert dwg2dxf_bin is not None
    expected_dxf = out_dir / f"{src.stem}.dxf"
    cmd = [dwg2dxf_bin, "-y", "-o", str(expected_dxf), str(src)]
    logger.info("ODAFileConverter not installed; falling back to LibreDWG: %s", " ".join(cmd))
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if not expected_dxf.exists() or expected_dxf.stat().st_size == 0:
        raise DwgConversionError(
            f"LibreDWG dwg2dxf failed (exit {proc.returncode}): {(proc.stderr or proc.stdout)[:400]}"
        )
    return expected_dxf
