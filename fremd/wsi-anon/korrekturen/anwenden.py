"""Wendet die dokumentierten Korrekturen an WSI-Anon auf eine Kopie der Quellen an (exakte Ersetzungen).

    python3 anwenden.py <ordner mit den kopierten Quellen>

Jede Korrektur muss genau einmal greifen, sonst bricht der Bau ab. Die gleichen Änderungen liegen als Patch-Dateien
neben diesem Skript (zum Einreichen bei EMPAIA).
"""

import sys
from pathlib import Path

KORREKTUREN = [
    (
        "0001",
        "ini-parser.c",
        "    struct ini_group *groups = (struct ini_group *)malloc(count_groups * sizeof(struct ini_group));\n",
        "    // one extra element for the end marker groups[count_groups] (written below, read as groups[i + 1])\n"
        "    struct ini_group *groups = (struct ini_group *)malloc((count_groups + 1) * sizeof(struct ini_group));\n",
    ),
    (
        "0002",
        "tiff-based-io.c",
        "    struct tiff_directory successor = file->directories[current_dir + 1];\n",
        "    // the last directory has no successor; do not read past the used entries\n"
        "    struct tiff_directory successor = {0};\n"
        "    if ((uint32_t)(current_dir + 1) < file->used) {\n"
        "        successor = file->directories[current_dir + 1];\n"
        "    }\n",
    ),
    (
        "0003",
        "tiff-based-io.c",
        "        // current directory is the last in file\n"
        "        // search to out pointer of current dir\n"
        "        if (file_seek(fp, dir.out_pointer_offset, SEEK_SET)) {\n"
        "            fprintf(stderr, \"Error: Failed to seek to offset.\\n\");\n"
        "            return -1;\n"
        "        }\n"
        "        // overwrite out pointer with 0 to end file\n"
        "        uint64_t new_pointer_address[1];\n"
        "        new_pointer_address[0] = 0x0;\n",
        "        // current directory is the last in file: set the pointer of its predecessor to 0.\n"
        "        // in_pointer_offset marks the 8-byte block that holds this pointer (classic TIFF: upper 4 bytes,\n"
        "        // BigTIFF: all 8 bytes); the width comes from the file header (42 classic TIFF, 43 BigTIFF).\n"
        "        unsigned char header[4];\n"
        "        if (file_seek(fp, 0, SEEK_SET) || file_read(header, 1, 4, fp) != 4) {\n"
        "            fprintf(stderr, \"Error: Failed to read file header.\\n\");\n"
        "            return -1;\n"
        "        }\n"
        "        bool wide_pointer = (header[0] == 'I') ? (header[2] == 43) : (header[3] == 43);\n"
        "        unsigned char block[8];\n"
        "        if (file_seek(fp, dir.in_pointer_offset, SEEK_SET) || file_read(block, 1, 8, fp) != 8) {\n"
        "            fprintf(stderr, \"Error: Failed to read pointer.\\n\");\n"
        "            return -1;\n"
        "        }\n"
        "        memset(wide_pointer ? block : block + 4, 0, wide_pointer ? 8 : 4);\n"
        "        if (file_seek(fp, dir.in_pointer_offset, SEEK_SET)) {\n"
        "            fprintf(stderr, \"Error: Failed to seek to offset.\\n\");\n"
        "            return -1;\n"
        "        }\n"
        "        uint64_t new_pointer_address[1];\n"
        "        memcpy(new_pointer_address, block, sizeof(block));\n",
    ),
    (
        "0004",
        "aperio-flavor-io.c",
        "                static char *METADATA_ATTRIBUTES[] = {APERIO_FILENAME_TAG, APERIO_USER_TAG, APERIO_BARCODE_TAG,\n"
        "                                                      APERIO_SCANSCOPEID_TAG, APERIO_RACK_TAG};\n",
        "                static char *METADATA_ATTRIBUTES[] = {APERIO_FILENAME_TAG, APERIO_USER_TAG, APERIO_BARCODE_TAG,\n"
        "                                                      APERIO_SCANSCOPEID_TAG, APERIO_RACK_TAG, \"ImageID = \",\n"
        "                                                      \"Title = \", \"DSR ID = \"};\n",
    ),
    (
        "0005",
        "aperio-flavor-io.c",
        "        unlink_directory(fp, file, label_dir, false);\n"
        "        unlink_directory(fp, file, macro_dir, false);\n",
        "        // unlink the later directory first: each step must see the current chain (in_pointer_offset is\n"
        "        // taken when the file is read; after unlinking the label, the macro has a new predecessor)\n"
        "        unlink_directory(fp, file, label_dir > macro_dir ? label_dir : macro_dir, false);\n"
        "        unlink_directory(fp, file, label_dir > macro_dir ? macro_dir : label_dir, false);\n",
    ),
]

if __name__ == "__main__":
    ordner = Path(sys.argv[1])
    for nr, datei, alt, neu in KORREKTUREN:
        p = ordner / datei
        text = p.read_text(encoding="utf-8")
        if text.count(alt) != 1:
            sys.exit(f"Korrektur {nr} greift nicht in {datei}")
        p.write_text(text.replace(alt, neu), encoding="utf-8")
        print(f"Korrektur {nr} angewandt ({datei})")
