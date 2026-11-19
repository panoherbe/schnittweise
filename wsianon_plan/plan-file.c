/*
 * plan-file.c: Dateischicht für WSI-Anon, die nicht schreibt, sondern jede Änderung aufzeichnet (Änderungsplan).
 *
 * Ersetzt native-file.c beim Bau von libwsianon-plan.so; der übrige Code von WSI-Anon bleibt unverändert. Wie
 * js-file.c im WebAssembly-Build sehen Lesezugriffe die eigenen früheren Änderungen, das Original wird nie
 * geschrieben. Anders als dort hält diese Schicht auch fest, wenn eine Datei mit "w" neu geschrieben wird und danach
 * kürzer oder länger ist (bei MIRAX: Slidedat.ini).
 *
 * Nach dem Lauf liest der Aufrufer über plan_*() je Datei die Änderungen in Aufzeichnungsreihenfolge aus.
 * SPDX-License-Identifier: MIT
 */

#include "file-api.h"

#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>

typedef struct {
    uint64_t start;
    uint64_t length;
    unsigned char *data;
} change_t;

typedef struct {
    char *name;
    uint64_t original_size; /* Größe des Originals auf der Platte (0, wenn es keins gibt) */
    int truncated;          /* mit "w" geöffnet: Inhalt des Originals verworfen */
    uint64_t size;          /* logische Größe nach allen Änderungen */
    uint64_t bytes_read;    /* aus dem Original gelesene Bytes (Beleg: nur Kopf- und Verzeichnisdaten) */
    change_t *changes;
    size_t count;
    size_t capacity;
} planned_file;

struct file_s {
    planned_file *pf;
    FILE *original; /* nur lesend; NULL, wenn die Datei neu ist */
    uint64_t pos;
};

static planned_file *files = NULL;
static size_t file_count = 0;
static size_t file_capacity = 0;

static planned_file *find_or_add(const char *name) {
    for (size_t i = 0; i < file_count; i++) {
        if (strcmp(files[i].name, name) == 0) {
            return &files[i];
        }
    }
    if (file_count == file_capacity) {
        file_capacity = file_capacity ? 2 * file_capacity : 8;
        files = realloc(files, file_capacity * sizeof(planned_file));
    }
    planned_file *pf = &files[file_count++];
    memset(pf, 0, sizeof(planned_file));
    pf->name = strdup(name);
    struct stat st;
    if (stat(name, &st) == 0) {
        pf->original_size = (uint64_t)st.st_size;
        pf->size = pf->original_size;
    }
    return pf;
}

static void record(planned_file *pf, uint64_t start, const void *data, uint64_t length) {
    if (length == 0) {
        return;
    }
    if (pf->count == pf->capacity) {
        pf->capacity = pf->capacity ? 2 * pf->capacity : 16;
        pf->changes = realloc(pf->changes, pf->capacity * sizeof(change_t));
    }
    change_t *c = &pf->changes[pf->count++];
    c->start = start;
    c->length = length;
    c->data = malloc(length);
    memcpy(c->data, data, length);
    if (start + length > pf->size) {
        pf->size = start + length;
    }
}

file_handle *file_open(const char *filename, const char *mode) {
    FILE *original = fopen(filename, "rb");
    if (original == NULL && mode[0] == 'r') {
        return NULL;
    }
    planned_file *pf = find_or_add(filename);
    if (mode[0] == 'w') {
        for (size_t i = 0; i < pf->count; i++) {
            free(pf->changes[i].data);
        }
        pf->count = 0;
        pf->truncated = 1;
        pf->size = 0;
    }
    file_handle *stream = malloc(sizeof(file_handle));
    stream->pf = pf;
    stream->original = original;
    stream->pos = (mode[0] == 'a') ? pf->size : 0;
    return stream;
}

size_t file_read(void *buffer, size_t element_size, size_t element_count, file_handle *stream) {
    planned_file *pf = stream->pf;
    uint64_t wanted = (uint64_t)element_size * element_count;
    if (wanted == 0 || stream->pos >= pf->size) {
        return 0;
    }
    uint64_t n = pf->size - stream->pos < wanted ? pf->size - stream->pos : wanted;
    unsigned char *out = buffer;
    memset(out, 0, n);
    if (!pf->truncated && stream->original != NULL && stream->pos < pf->original_size) {
        uint64_t from_original = pf->original_size - stream->pos < n ? pf->original_size - stream->pos : n;
        fseeko(stream->original, (off_t)stream->pos, SEEK_SET);
        size_t got = fread(out, 1, from_original, stream->original);
        pf->bytes_read += got;
    }
    /* frühere Änderungen in Aufzeichnungsreihenfolge darüberlegen (spätere gewinnen) */
    for (size_t i = 0; i < pf->count; i++) {
        change_t *c = &pf->changes[i];
        uint64_t a = c->start > stream->pos ? c->start : stream->pos;
        uint64_t b = c->start + c->length < stream->pos + n ? c->start + c->length : stream->pos + n;
        if (a < b) {
            memcpy(out + (a - stream->pos), c->data + (a - c->start), b - a);
        }
    }
    stream->pos += n;
    return element_size ? (size_t)(n / element_size) : 0;
}

char *file_gets(char *buffer, int32_t max_count, file_handle *stream) {
    int32_t i = 0;
    while (i < max_count - 1) {
        unsigned char ch;
        if (file_read(&ch, 1, 1, stream) != 1) {
            break;
        }
        buffer[i++] = (char)ch;
        if (ch == '\n') {
            break;
        }
    }
    if (i == 0) {
        return NULL;
    }
    buffer[i] = '\0';
    return buffer;
}

int32_t file_getc(file_handle *stream) {
    unsigned char ch;
    return file_read(&ch, 1, 1, stream) == 1 ? (int32_t)ch : EOF;
}

int64_t file_seek(file_handle *stream, int64_t offset, int32_t origin) {
    int64_t base = origin == SEEK_SET ? 0 : origin == SEEK_CUR ? (int64_t)stream->pos : (int64_t)stream->pf->size;
    if (base + offset < 0) {
        return -1;
    }
    stream->pos = (uint64_t)(base + offset);
    return 0;
}

size_t file_write(const void *buffer, size_t size, size_t count, file_handle *stream) {
    uint64_t n = (uint64_t)size * count;
    record(stream->pf, stream->pos, buffer, n);
    stream->pos += n;
    return count;
}

int32_t file_putc(int32_t character, file_handle *stream) {
    unsigned char ch = (unsigned char)character;
    file_write(&ch, 1, 1, stream);
    return character;
}

int32_t file_printf(file_handle *stream, const char *format, const char *value) {
    int32_t n = snprintf(NULL, 0, format, value);
    if (n < 0) {
        return n;
    }
    char *text = malloc((size_t)n + 1);
    snprintf(text, (size_t)n + 1, format, value);
    file_write(text, 1, (size_t)n, stream);
    free(text);
    return n;
}

uint64_t file_tell(file_handle *stream) { return stream->pos; }

int32_t file_close(file_handle *stream) {
    if (stream->original != NULL) {
        fclose(stream->original);
    }
    free(stream);
    return 0;
}

/* --- Auslesen des Plans ------------------------------------------------------------------------------------- */

void plan_reset(void) {
    for (size_t i = 0; i < file_count; i++) {
        for (size_t j = 0; j < files[i].count; j++) {
            free(files[i].changes[j].data);
        }
        free(files[i].changes);
        free(files[i].name);
    }
    free(files);
    files = NULL;
    file_count = file_capacity = 0;
}

size_t plan_file_count(void) { return file_count; }
const char *plan_file_name(size_t i) { return files[i].name; }
uint64_t plan_file_original_size(size_t i) { return files[i].original_size; }
uint64_t plan_file_size(size_t i) { return files[i].size; }
int32_t plan_file_truncated(size_t i) { return files[i].truncated; }
uint64_t plan_file_bytes_read(size_t i) { return files[i].bytes_read; }
size_t plan_change_count(size_t i) { return files[i].count; }
uint64_t plan_change_start(size_t i, size_t j) { return files[i].changes[j].start; }
uint64_t plan_change_length(size_t i, size_t j) { return files[i].changes[j].length; }
const unsigned char *plan_change_data(size_t i, size_t j) { return files[i].changes[j].data; }
