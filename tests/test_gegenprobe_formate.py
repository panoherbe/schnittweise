"""Gegenprobe 1 kennt auch Ventana BIF (XMP) und Philips TIFF (XML der Bildbeschreibung). Testkennung T-WSI."""

from __future__ import annotations

import numpy as np
import tifffile

from schnittweise import gegenprobe


def test_ventana_xmp_und_philips_xml_werden_gefunden(tmp_path):
    xmp = (b'<x:xmpmeta><iScan BuildDate="03/14/2026 10:15:00" UnitNumber="BI10N0123" UserName="mmuster" '
           b"Barcode1D='E26004711A1' JP2FileName=\"E26-004711.jp2\"/></x:xmpmeta>")
    bif = tmp_path / "v.bif"
    tifffile.imwrite(bif, np.zeros((64, 64, 3), np.uint8), description="level=0 mag=40", extratags=[(700, 1, len(xmp), xmp, False)])
    assert {"03/14/2026 10:15:00", "BI10N0123", "mmuster", "E26004711A1", "E26-004711.jp2"} <= gegenprobe.spuren_tiff(bif)

    xml = ('<?xml version="1.0"?><DataObject ObjectType="DPUfsImport">'
           '<Attribute Name="PIM_DP_UFS_BARCODE" Group="0x301D" Element="0x1002" PMSVR="IString">RTI2MDA0NzExQTE=</Attribute>'
           '<Attribute Name="DICOM_DEVICE_SERIAL_NUMBER" Group="0x0018" Element="0x1000" PMSVR="IString">FMT0042</Attribute>'
           '<Attribute Name="DICOM_ACQUISITION_DATETIME" Group="0x0008" Element="0x002A" PMSVR="IString">20260314101500.000000</Attribute>'
           "</DataObject>")
    philips = tmp_path / "p.tiff"
    tifffile.imwrite(philips, np.zeros((64, 64, 3), np.uint8), description=xml)
    assert {"RTI2MDA0NzExQTE=", "FMT0042", "20260314101500.000000"} <= gegenprobe.spuren_tiff(philips)


def test_philips_label_im_xml_ist_ein_befund(tmp_path):
    from schnittweise.plan import Plan

    xml = ('<DataObject><Attribute Name="PIM_DP_IMAGE_TYPE" PMSVR="IString">LABELIMAGE</Attribute>'
           '<Attribute Name="PIM_DP_IMAGE_DATA" PMSVR="IString">' + "/9j/4AAQSkZJRgABAQ" * 10 + "</Attribute></DataObject>")
    pfad = tmp_path / "p.tiff"
    tifffile.imwrite(pfad, np.zeros((64, 64, 3), np.uint8), description=xml)
    plan = Plan(datei="p.tiff", groesse_quelle=pfad.stat().st_size, ersetzungen=(), fingerabdruck="")
    erg = gegenprobe.vorab_tiff(pfad, plan, set())
    assert not erg["bestanden"] and any("Philips-LABELIMAGE" in b for b in erg["befunde"])
