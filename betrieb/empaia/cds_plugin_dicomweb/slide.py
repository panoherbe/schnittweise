"""Slide-Instanz für Verweisdateien `*.dcmweb`: DICOM WSI aus dem Archiv über DICOMweb, ohne Kopie."""

import json
import os
from urllib.parse import urlsplit

from cds_plugin_utils import slide_utils
from cds_plugin_utils.icc_profile import ICCProfile
from cds_plugin_utils.log_utils import LogIssuer, tprint
from cds_plugin_wsidicom.slide import WsiDicomSlideInstance
from wsidicom import WsiDicom, WsiDicomWebClient  # pylint: disable=import-error

ENDUNG = ".dcmweb"


def _erlaubt() -> set[str]:
    return {b.strip().rstrip("/") for b in os.getenv("PLUGIN_DICOMWEB_ARCHIVE", "").split(",") if b.strip()}


def _klient(basis: str) -> WsiDicomWebClient:
    teile = urlsplit(basis.rstrip("/"))
    praefix = teile.path.strip("/") or None
    return WsiDicomWebClient.create_client(f"{teile.scheme}://{teile.netloc}", qido_prefix=praefix, wado_prefix=praefix)


class DicomWebSlideInstance(WsiDicomSlideInstance):  # pylint: disable=super-init-not-called
    supported_vendor_formats = {"DICOMweb (Verweisdatei)": [ENDUNG]}

    def __init__(self, filepath: str, padding_color: tuple[int, int] = (255, 255, 255)):
        data_dir = os.getenv("PLUGIN_DICOMWEB_DATA_DIR") or "/data"
        self.slide = None
        self.slide_info = None
        self._icc = ICCProfile()
        self._profile_data = False
        self.padding_color = padding_color
        self.abs_filepath = f"{data_dir.rstrip('/')}/{filepath.lstrip('/')}"
        if not (self.abs_filepath.endswith(ENDUNG) and os.path.isfile(self.abs_filepath)):
            self.result = slide_utils.get_success_response(
                content={"is_supported": False, "format": None, "plugin": "dicomweb", "storage_addresses": []}
            )
            return
        try:
            with open(self.abs_filepath, encoding="utf-8") as f:
                verweis = json.load(f)
            basis = str(verweis["basis"]).rstrip("/")
            if basis not in _erlaubt():
                raise PermissionError(f"Archiv nicht freigegeben: {basis}")
            self.slide = WsiDicom.open_web(_klient(basis), verweis["studie"], verweis["serie"])
            self.slide_info = self._WsiDicomSlideInstance__get_slide_info_dicom()
            if self.slide_info["rep"] == "error":
                self.result = self.slide_info
            else:
                self.result = slide_utils.get_success_response(
                    content={
                        "is_supported": True,
                        "format": "dicom",
                        "plugin": "dicomweb",
                        "storage_addresses": [{"main_address": True, "address": filepath}],
                    }
                )
        except Exception as e:  # pylint: disable=broad-except
            tprint(issuer=LogIssuer.WORKER, msg=f"DICOMweb: {filepath}: {type(e).__name__}: {e}", verbose_logging=True)
            self.slide = None
            self.slide_info = None
            self.result = slide_utils.get_error_response(status_code=500, detail="Slide could not be opened")
