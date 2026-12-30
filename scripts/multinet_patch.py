import re, pathlib
import sys
base = pathlib.Path(sys.argv[1]) if len(sys.argv)>1 else pathlib.Path("wakeword/multinet/xiaozhi/src/wake")
p = base/"main/wake_module.c"
s = p.read_text()

def rep(old, new, cnt=1):
    global s
    assert old in s, old[:80]
    s = s.replace(old, new, cnt)

rep('#include "esp_wn_iface.h"\n#include "esp_wn_models.h"',
    '#include "esp_wn_iface.h"\n#include "esp_wn_models.h"\n#include "esp_mn_iface.h"\n#include "esp_mn_models.h"\n#include "esp_mn_speech_commands.h"')
rep('#define WAKE_VERSION "0.4.0"', '#define WAKE_VERSION "0.5.4-multinet-threshold"')
rep('#define WAKE_CAPTURE_DEFAULT_STACK 8192u',
    '/* MultiNet7 detect() is much deeper than WakeNet9s; the official Lua\n'
    ' * passes task_stack=8192, so raise the floor inside the module for the\n'
    ' * debug build. The stack is allocated in PSRAM by capture_start. */\n'
    '#define WAKE_CAPTURE_DEFAULT_STACK 32768u')
rep('    int32_t word_count;\n    int32_t model_count;',
    '    int32_t word_count;\n    int32_t model_count;\n'
    '    uint8_t commands_ready;\n'
    '    uint8_t detect_logged;')
rep('#define WAKE_ENGINE "WakeNet9s"', '#define WAKE_ENGINE "MultiNet7"')
rep('static char selected_model[32] = "wn9s_nihaoxiaozhi";\nstatic const char *selected_word = "你好小智";',
    'static char selected_model[32] = "mn7_cn";\nstatic const char *selected_word = "Hey \\xe9\\x98\\xbf\\xe6\\x96\\xaf\\xe6\\x8b\\x89";\n'
    '/* Asurada custom wake phrase (pinyin, no tones: MultiNet7 cn format). */\n'
    '#ifndef WAKE_PHRASE\n#define WAKE_PHRASE "hei a si la"\n#endif\n'
    '#ifndef WAKE_DET_THRESHOLD_PCT\n#define WAKE_DET_THRESHOLD_PCT 20\n#endif\n'
    '#ifndef WAKE_MN_DURATION_MS\n#define WAKE_MN_DURATION_MS 6000\n#endif\n'
    'static char selected_phrase[64] = WAKE_PHRASE;\n'
    'static int selected_threshold_pct = WAKE_DET_THRESHOLD_PCT;')
rep('static char selected_index[192] = WAKE_STRINGIFY(WAKE_MODEL_PATH) "/wn9s_nihaoxiaozhi/wn9_index";\nstatic char selected_data[192] = WAKE_STRINGIFY(WAKE_MODEL_PATH) "/wn9s_nihaoxiaozhi/wn9_data";',
    'static char selected_index[192] = WAKE_STRINGIFY(WAKE_MODEL_PATH) "/mn7_cn/mn7_index";\nstatic char selected_data[192] = WAKE_STRINGIFY(WAKE_MODEL_PATH) "/mn7_cn/mn7_data";\nstatic char selected_vocab[192] = WAKE_STRINGIFY(WAKE_MODEL_PATH) "/mn7_cn/vocab";\nstatic char selected_info[192] = WAKE_STRINGIFY(WAKE_MODEL_PATH) "/mn7_cn/_MODEL_INFO_";\n'
    '/* MultiNet7 create() builds its initial FST from <root>/fst/commands_cn.txt\n'
    ' * (esp-sr model layout: multinet_model/{mn7_cn,fst/commands_cn.txt}) and\n'
    ' * crashes inside create() when the file is missing (device log 2026-12-30:\n'
    ' * fopen FAILED .../wake/fst/commands_cn.txt -> cannot build fst ->\n'
    ' * esp_mn_commands_clear not initialized -> reboot). The deploy package\n'
    ' * ships wake/fst/commands_cn.txt with the single Asurada phrase, and\n'
    ' * init preflights it so a missing file fails cleanly instead. */\n'
    'static char selected_commands[192] = WAKE_STRINGIFY(WAKE_MODEL_PATH) "/fst/commands_cn.txt";')
rep('    const esp_wn_iface_t *iface;', '    const esp_mn_iface_t *iface;')
rep('"WakeNet9s nihaoxiaozhi dynamic module"', '"MultiNet7 Hey Asurada dynamic module"')

# extra libc shims needed by libmultinet/libfst
rep('static const module_manifest_t s_manifest = {',
    'int atoi(const char *str)\n{\n    int sign = 1;\n    long value = 0;\n    if (!str) return 0;\n    while (wake_is_space_char(*str)) ++str;\n    if (*str == \'-\' || *str == \'+\') { sign = (*str == \'-\') ? -1 : 1; ++str; }\n    while (wake_is_digit_char(*str)) { value = value * 10 + (*str - \'0\'); ++str; }\n    return (int)(sign * value);\n}\n\n'
    'char *strncat(char *dst, const char *src, size_t n)\n{\n    char *out = dst;\n    if (!dst || !src) return dst;\n    dst += strlen(dst);\n    while (n-- && *src) *dst++ = *src++;\n    *dst = \'\\0\';\n    return out;\n}\n\n'
    'int putchar(int c)\n{\n    char buf[2] = {(char)c, \'\\0\'};\n    wake_write_text(buf);\n    return c;\n}\n\n'
    'static const module_manifest_t s_manifest = {')
# wake_write_text is defined before manifest? check order: wake_write_text defined earlier yes.

# --- 0.5.1 debug/safety fixes (2026-12-30 reboot investigation) ---
# 1) fread(): the host file.read() API returns out_read and may legally
#    return a short read. The official shim issued exactly one host read,
#    which is fine for WakeNet (largest model item ~12.8 KB) but MultiNet7
#    asks fread() for items up to ~156 KB and then keeps parsing the data
#    file sequentially; a short read silently misaligns every following
#    item. Loop until the request is satisfied or EOF/error.
rep('FILE *fopen(const char *path, const char *mode)',
    'static void wake_write_text(const char *text);\n\n'
    'FILE *fopen(const char *path, const char *mode)')
rep(r'''    file->magic = WAKE_FILE_MAGIC;
    file->handle = handle;
    return (FILE *)file;''',
    r'''    file->magic = WAKE_FILE_MAGIC;
    file->handle = handle;
    wake_write_text("[wake.so][mn-debug] fopen ok: ");
    wake_write_text(path ? path : "(null)");
    wake_write_text("\n");
    return (FILE *)file;''')
rep(r'''    if (wake_file_open_path(path, wake_file_mode_from_stdio(mode), &handle) != 0) {
        return NULL;
    }''',
    r'''    if (wake_file_open_path(path, wake_file_mode_from_stdio(mode), &handle) != 0) {
        wake_write_text("[wake.so][mn-debug] fopen FAILED: ");
        wake_write_text(path ? path : "(null)");
        wake_write_text("\n");
        return NULL;
    }''')
rep(r'''    bytes = size * nmemb;
    if (!s_host || !s_host->file.read ||
        s_host->file.read(file->handle, ptr, bytes, &out_read) != MODULE_OK) {
        return 0;
    }
    return out_read / size;''',
    r'''    bytes = size * nmemb;
    if (!s_host || !s_host->file.read) {
        return 0;
    }
    while (out_read < bytes) {
        size_t got = 0;
        if (s_host->file.read(file->handle, (uint8_t *)ptr + out_read,
                              bytes - out_read, &got) != MODULE_OK || got == 0) {
            break;
        }
        if (got > bytes - out_read) {
            got = bytes - out_read;
        }
        out_read += got;
    }
    if (out_read < bytes) {
        wake_write_text("[wake.so][mn-debug] fread short read\n");
    }
    return out_read / size;''')


# 0.5.2: mirror every debug line to /sd/apps/xiaozhi/mn-debug.log
# (append + write + flush + close per line) so the crash point survives
# reboot and is readable via DevTools without serial log access.
rep(r'''FILE *fopen(const char *path, const char *mode)''',
    r'''static int s_mn_log_busy = 0;

static void wake_sd_log(const char *text)
{
    void *handle = NULL;
    size_t written = 0;
    size_t len = 0;
    if (!text || s_mn_log_busy || !s_host || !s_host->sd.open ||
        !s_host->file.write || !s_host->file.close) {
        return;
    }
    s_mn_log_busy = 1;
    if (wake_file_open_path("/sd/apps/xiaozhi/mn-debug.log",
                            MODULE_FILE_WRITE | MODULE_FILE_APPEND |
                                MODULE_FILE_CREATE,
                            &handle) == 0) {
        len = strlen(text);
        if (len) {
            s_host->file.write(handle, text, len, &written);
        }
        if (s_host->file.flush) {
            s_host->file.flush(handle);
        }
        s_host->file.close(handle);
    }
    s_mn_log_busy = 0;
}

FILE *fopen(const char *path, const char *mode)''')
rep(r'''static void wake_write_text(const char *text)
{
    if (s_host && s_host->serial.print && text) {
        s_host->serial.print(text);
    }
}''',
    r'''static void wake_write_text(const char *text)
{
    if (s_host && s_host->serial.print && text) {
        s_host->serial.print(text);
    }
    wake_sd_log(text);
}''')

# 2) wake_vformat(): consume %f/%e/%g (double), %lld/%zu length modifiers
#    and *-width/precision correctly. The official formatter printed "%f"
#    without consuming the double, desynchronising later varargs.
rep('static int wake_vformat(char *dst, size_t size, const char *fmt, va_list ap)',
    r'''static void wake_append_double(char *dst, size_t size, size_t *pos,
                               double value, int precision)
{
    uint64_t scale = 1;
    uint64_t whole = 0;
    uint64_t frac = 0;
    if (precision < 0) precision = 6;
    if (precision > 9) precision = 9;
    if (value != value) {
        wake_append_text(dst, size, pos, "nan");
        return;
    }
    if (value < 0) {
        wake_append_char(dst, size, pos, '-');
        value = -value;
    }
    if (value > 1.0e18) {
        wake_append_text(dst, size, pos, "inf");
        return;
    }
    for (int i = 0; i < precision; ++i) scale *= 10u;
    whole = (uint64_t)value;
    frac = (uint64_t)((value - (double)whole) * (double)scale + 0.5);
    if (frac >= scale) {
        whole += 1;
        frac -= scale;
    }
    wake_append_uint(dst, size, pos, whole, 10, 0);
    if (precision > 0) {
        char buf[16];
        wake_append_char(dst, size, pos, '.');
        for (int i = precision - 1; i >= 0; --i) {
            buf[i] = (char)('0' + (frac % 10u));
            frac /= 10u;
        }
        for (int i = 0; i < precision; ++i) {
            wake_append_char(dst, size, pos, buf[i]);
        }
    }
}

static int wake_vformat(char *dst, size_t size, const char *fmt, va_list ap)''')
rep(r'''        ++fmt;
        while (*fmt == '0' || (*fmt >= '1' && *fmt <= '9') || *fmt == '.' || *fmt == '-') {
            ++fmt;
        }
        if (*fmt == 'l') {
            ++fmt;
            if (*fmt == 'l') {
                ++fmt;
            }
        } else if (*fmt == 'z') {
            ++fmt;
        }''',
    r'''        ++fmt;
        int precision = -1;
        int length = 0; /* 1=l, 2=ll, 3=z/t/j */
        while (*fmt == '0' || *fmt == '-' || *fmt == '+' || *fmt == ' ' ||
               *fmt == '#' || *fmt == '\'') {
            ++fmt;
        }
        if (*fmt == '*') {
            (void)va_arg(ap, int);
            ++fmt;
        } else {
            while (*fmt >= '0' && *fmt <= '9') ++fmt;
        }
        if (*fmt == '.') {
            ++fmt;
            precision = 0;
            if (*fmt == '*') {
                precision = va_arg(ap, int);
                ++fmt;
            } else {
                while (*fmt >= '0' && *fmt <= '9') {
                    precision = precision * 10 + (*fmt - '0');
                    ++fmt;
                }
            }
        }
        if (*fmt == 'l') {
            length = 1;
            ++fmt;
            if (*fmt == 'l') {
                length = 2;
                ++fmt;
            }
        } else if (*fmt == 'z' || *fmt == 't' || *fmt == 'j') {
            length = 3;
            ++fmt;
        } else if (*fmt == 'h') {
            ++fmt;
            if (*fmt == 'h') ++fmt;
        }''')
rep(r'''        case 'd':
        case 'i': {
            int value = va_arg(ap, int);''',
    r'''        case 'd':
        case 'i': {
            int64_t value = (length == 2) ? va_arg(ap, long long)
                          : (length == 1) ? va_arg(ap, long)
                          : (length == 3) ? (int64_t)va_arg(ap, ptrdiff_t)
                                          : va_arg(ap, int);''')
rep(r'''            if (value < 0) {
                wake_append_char(dst, size, &pos, '-');
                wake_append_uint(dst, size, &pos, (uint64_t)(-(int64_t)value), 10, 0);
            } else {''',
    r'''            if (value < 0) {
                wake_append_char(dst, size, &pos, '-');
                wake_append_uint(dst, size, &pos,
                                 (uint64_t)(-(value + 1)) + 1u, 10, 0);
            } else {''')
rep(r'''        case 'u':
            wake_append_uint(dst, size, &pos, (uint64_t)va_arg(ap, unsigned int), 10, 0);
            break;
        case 'x':
            wake_append_uint(dst, size, &pos, (uint64_t)va_arg(ap, unsigned int), 16, 0);
            break;
        case 'X':
            wake_append_uint(dst, size, &pos, (uint64_t)va_arg(ap, unsigned int), 16, 1);
            break;''',
    r'''        case 'u':
        case 'x':
        case 'X': {
            uint64_t value = (length == 2) ? va_arg(ap, unsigned long long)
                           : (length == 1) ? va_arg(ap, unsigned long)
                           : (length == 3) ? (uint64_t)va_arg(ap, size_t)
                                           : va_arg(ap, unsigned int);
            wake_append_uint(dst, size, &pos, value,
                             *fmt == 'u' ? 10u : 16u, *fmt == 'X');
            break;
        }
        case 'f':
        case 'F':
        case 'e':
        case 'E':
        case 'g':
        case 'G':
        case 'a':
        case 'A':
            wake_append_double(dst, size, &pos, va_arg(ap, double), precision);
            break;''')
rep(r'''    if (s_host && s_host->serial.println) {
        s_host->serial.println(s ? s : "");
    }
    return (int)strlen(s);''',
    r'''    if (s_host && s_host->serial.println) {
        s_host->serial.println(s ? s : "");
    }
    return s ? (int)strlen(s) : 0;''')

# 3) assert / ESP_ERROR_CHECK: log the actual site before parking, so a
#    watchdog reboot still leaves the reason in the device log.
rep(r'''    (void)rc;
    (void)file;
    (void)line;
    (void)function;
    (void)expression;
    if (s_host && s_host->serial.println) {
        s_host->serial.println("[wake.so] ESP_ERROR_CHECK failed");
    }''',
    r'''    if (s_host && s_host->serial.println) {
        char buf[256];
        snprintf(buf, sizeof(buf),
                 "[wake.so][mn-debug] ESP_ERROR_CHECK failed rc=%d %s:%d %s: %s",
                 rc, file ? file : "?", line,
                 function ? function : "?", expression ? expression : "?");
        s_host->serial.println(buf);
    }''')
rep(r'''    (void)file;
    (void)line;
    (void)function;
    (void)expression;
    if (s_host && s_host->serial.println) {
        s_host->serial.println("[wake.so] assert failed");
    }''',
    r'''    if (s_host && s_host->serial.println) {
        char buf[256];
        snprintf(buf, sizeof(buf),
                 "[wake.so][mn-debug] assert failed %s:%d %s: %s",
                 file ? file : "?", line,
                 function ? function : "?", expression ? expression : "?");
        s_host->serial.println(buf);
    }''')

# 4) Step logging helpers: heap snapshots + model file sizes. MultiNet7
#    loads ~2.66 MB of weights into PSRAM and its create() dereferences
#    cJSON items without NULL checks, so OOM/truncation crashes instead of
#    returning an error; log (and preflight) before entering it.
rep(r'''static void wake_trace(wake_instance_t *inst, const char *msg)
{
    const module_host_api_v2 *host = inst ? inst->host : s_host;
    if (host && host->serial.println && msg) {
        host->serial.println(msg);
    }
}''',
    r'''static void wake_trace(wake_instance_t *inst, const char *msg)
{
    const module_host_api_v2 *host = inst ? inst->host : s_host;
    if (host && host->serial.println && msg) {
        host->serial.println(msg);
    }
    if (msg) {
        wake_sd_log(msg);
        wake_sd_log("\\n");
    }
}

static size_t wake_heap_free(wake_instance_t *inst, uint32_t caps)
{
    const module_host_api_v2 *host = inst ? inst->host : s_host;
    if (!host || host->heap.size <
                     offsetof(module_heap_api_t, free_size) +
                         sizeof(host->heap.free_size) ||
        !host->heap.free_size) {
        return 0;
    }
    return host->heap.free_size(caps);
}

static size_t wake_heap_largest(wake_instance_t *inst, uint32_t caps)
{
    const module_host_api_v2 *host = inst ? inst->host : s_host;
    if (!host || host->heap.size <
                     offsetof(module_heap_api_t, largest_free_block) +
                         sizeof(host->heap.largest_free_block) ||
        !host->heap.largest_free_block) {
        return 0;
    }
    return host->heap.largest_free_block(caps);
}

static void wake_trace_heap(wake_instance_t *inst, const char *stage)
{
    char buf[224];
    snprintf(buf, sizeof(buf),
             "[wake.so][mn-debug] %s heap psram_free=%lu psram_largest=%lu "
             "internal_free=%lu default_free=%lu",
             stage ? stage : "?",
             (unsigned long)wake_heap_free(
                 inst, MODULE_HEAP_PSRAM | MODULE_HEAP_8BIT),
             (unsigned long)wake_heap_largest(
                 inst, MODULE_HEAP_PSRAM | MODULE_HEAP_8BIT),
             (unsigned long)wake_heap_free(
                 inst, MODULE_HEAP_INTERNAL | MODULE_HEAP_8BIT),
             (unsigned long)wake_heap_free(inst, MODULE_HEAP_DEFAULT));
    wake_trace(inst, buf);
}

static long wake_sd_file_size(const char *path)
{
    FILE *fp = fopen(path, "rb");
    long size = -1;
    if (!fp) {
        return -1;
    }
    if (fseek(fp, 0, SEEK_END) == 0) {
        size = ftell(fp);
    }
    fclose(fp);
    return size;
}''')

# model list info
rep('models->model_info[0] = wake_strdup_model(strcmp(WAKE_MODEL, "wn9s_hiesp") == 0 ? "WakeNet9s_hiesp" : "WakeNet9s_nihaoxiaozhi");',
    'models->model_info[0] = wake_strdup_model("MN7_v1_chinese_8_0.9_0.90");')

# required files: add vocab check
rep('''    if (!wake_sd_file_exists(inst, WAKE_MODEL_DATA_FILE)) {
        if (out_missing) {
            *out_missing = WAKE_MODEL_DATA_FILE;
        }
        return 0;
    }
    return 1;''',
    '''    if (!wake_sd_file_exists(inst, WAKE_MODEL_DATA_FILE)) {
        if (out_missing) {
            *out_missing = WAKE_MODEL_DATA_FILE;
        }
        return 0;
    }
    if (!wake_sd_file_exists(inst, selected_vocab)) {
        if (out_missing) {
            *out_missing = selected_vocab;
        }
        return 0;
    }
    if (!wake_sd_file_exists(inst, selected_info)) {
        if (out_missing) {
            *out_missing = selected_info;
        }
        return 0;
    }
    if (!wake_sd_file_exists(inst, selected_commands)) {
        if (out_missing) {
            *out_missing = selected_commands;
        }
        return 0;
    }
    return 1;''')

# deinit: free commands only if alloc succeeded (esp_mn_commands_free on a
# never-allocated / already-freed list is a double-free risk), with logs.
rep('''    if (inst->iface && inst->model_data) {
        inst->iface->destroy(inst->model_data);
    }''',
    '''    if (inst->commands_ready) {
        wake_trace(inst, "[wake.so][mn-debug] deinit: esp_mn_commands_free");
        esp_mn_commands_free();
        inst->commands_ready = 0;
    }
    if (inst->iface && inst->model_data) {
        wake_trace(inst, "[wake.so][mn-debug] deinit: iface destroy");
        inst->iface->destroy(inst->model_data);
        wake_trace_heap(inst, "deinit done");
    }
    inst->detect_logged = 0;''')

# init backend replace handle/create/geometry
rep('''    inst->iface = esp_wn_handle_from_name(WAKE_MODEL);
    if (!inst->iface) {
        wake_set_error(inst, "wake: esp_wn_handle_from_name failed");
        wake_deinit_backend(inst);
        return MODULE_ERR_UNSUPPORTED;
    }

    inst->model_data = inst->iface->create(WAKE_MODEL, DET_MODE_90);
    if (!inst->model_data) {
        wake_set_error(inst, "wake: WakeNet create failed");
        wake_deinit_backend(inst);
        return MODULE_ERR_NO_MEMORY;
    }

    inst->sample_rate = inst->iface->get_samp_rate(inst->model_data);
    inst->chunk_samples = inst->iface->get_samp_chunksize(inst->model_data);
    inst->channel_count = inst->iface->get_channel_num(inst->model_data);
    inst->word_count = inst->iface->get_word_num(inst->model_data);''',
    '''    {
        char buf[512];
        long index_size = wake_sd_file_size(selected_index);
        long data_size = wake_sd_file_size(selected_data);
        long vocab_size = wake_sd_file_size(selected_vocab);
        long info_size = wake_sd_file_size(selected_info);
        long commands_size = wake_sd_file_size(selected_commands);
        size_t psram_free = wake_heap_free(
            inst, MODULE_HEAP_PSRAM | MODULE_HEAP_8BIT);
        snprintf(buf, sizeof(buf),
                 "[wake.so][mn-debug] init begin model=%s root=%s phrase=%s "
                 "threshold=%d index=%ld data=%ld vocab=%ld info=%ld "
                 "commands=%ld",
                 WAKE_MODEL, selected_root, selected_phrase,
                 selected_threshold_pct, index_size, data_size, vocab_size,
                 info_size, commands_size);
        wake_trace(inst, buf);
        wake_trace_heap(inst, "init begin");
        /* commands_cn.txt is required by create() itself (initial FST);
         * entering create() without it crashes the device (2026-12-30
         * device log), so refuse here with a clean error instead. */
        if (commands_size < 8) {
            wake_set_error(inst, "wake: missing fst/commands_cn.txt");
            wake_trace(inst, "[wake.so][mn-debug] init ABORT missing "
                             "fst/commands_cn.txt (deploy wake/fst/)");
            wake_deinit_backend(inst);
            return MODULE_ERR_NOT_FOUND;
        }
        /* esp-sr index entries are 24 bytes; a truncated/corrupt copy on
         * SD must fail here, not inside the unchecked parsing in create. */
        if (index_size < 24 || (index_size % 24) != 0 ||
            data_size < 1024 * 1024 || vocab_size < 1024 || info_size < 8) {
            wake_set_error(inst, "wake: MultiNet model files truncated");
            wake_trace(inst, "[wake.so][mn-debug] init ABORT model size check");
            wake_deinit_backend(inst);
            return MODULE_ERR_NOT_FOUND;
        }
        /* Weights alone are ~2.66 MB in PSRAM; create does not survive
         * OOM (unchecked cJSON dereferences), so refuse cleanly instead. */
        if (psram_free > 0 && psram_free < 3600000u) {
            wake_set_error(inst, "wake: not enough PSRAM for MultiNet7");
            wake_trace(inst, "[wake.so][mn-debug] init ABORT low PSRAM");
            wake_deinit_backend(inst);
            return MODULE_ERR_NO_MEMORY;
        }
    }

    wake_trace(inst, "[wake.so][mn-debug] esp_mn_handle_from_name");
    inst->iface = esp_mn_handle_from_name(WAKE_MODEL);
    if (!inst->iface || !inst->iface->create || !inst->iface->detect ||
        !inst->iface->destroy || !inst->iface->get_samp_rate ||
        !inst->iface->get_samp_chunksize || !inst->iface->set_det_threshold ||
        !inst->iface->clean) {
        wake_set_error(inst, "wake: esp_mn_handle_from_name failed");
        wake_trace(inst, "[wake.so][mn-debug] handle FAILED");
        wake_deinit_backend(inst);
        return MODULE_ERR_UNSUPPORTED;
    }

    wake_trace(inst, "[wake.so][mn-debug] iface create begin (loads model)");
    inst->model_data = inst->iface->create(WAKE_MODEL, WAKE_MN_DURATION_MS);
    if (!inst->model_data) {
        wake_set_error(inst, "wake: MultiNet create failed");
        wake_trace(inst, "[wake.so][mn-debug] iface create FAILED");
        wake_deinit_backend(inst);
        return MODULE_ERR_NO_MEMORY;
    }
    wake_trace_heap(inst, "iface create done");

    inst->sample_rate = inst->iface->get_samp_rate(inst->model_data);
    inst->chunk_samples = inst->iface->get_samp_chunksize(inst->model_data);
    inst->channel_count = 1;
    inst->word_count = 1;
    {
        char buf[256];
        snprintf(buf, sizeof(buf),
                 "[wake.so][mn-debug] geometry rate=%d chunk_samples=%d",
                 (int)inst->sample_rate, (int)inst->chunk_samples);
        wake_trace(inst, buf);
    }
    if (inst->sample_rate != 16000 || inst->chunk_samples < 128 ||
        inst->chunk_samples > 4096) {
        wake_set_error(inst, "wake: invalid MultiNet audio geometry");
        wake_deinit_backend(inst);
        return MODULE_ERR_BAD_STATE;
    }

    wake_trace(inst, "[wake.so][mn-debug] esp_mn_commands_alloc");
    if (esp_mn_commands_alloc(inst->iface, inst->model_data) != 0) {
        wake_set_error(inst, "wake: esp_mn_commands_alloc failed");
        wake_trace(inst, "[wake.so][mn-debug] commands_alloc FAILED");
        wake_deinit_backend(inst);
        return MODULE_ERR_NO_MEMORY;
    }
    inst->commands_ready = 1;
    /* esp_mn_commands_alloc() already freed any previous command list
     * (including the one create() built from fst/commands_cn.txt), so
     * clear() here is only belt-and-braces on a fresh empty list. Its
     * failure (list not initialized) is logged, not fatal:
     * esp_mn_commands_add() below fails cleanly if truly uninitialized. */
    if (esp_mn_commands_clear() != 0) {
        wake_trace(inst, "[wake.so][mn-debug] commands_clear non-fatal "
                         "(continuing to add)");
    }
    wake_trace(inst, "[wake.so][mn-debug] esp_mn_commands_add");
    if (esp_mn_commands_add(1, selected_phrase) != 0) {
        wake_set_error(inst, "wake: esp_mn_commands_add phrase failed");
        wake_trace(inst, "[wake.so][mn-debug] commands_add FAILED");
        wake_deinit_backend(inst);
        return MODULE_ERR_INVALID_ARG;
    }
    wake_trace(inst, "[wake.so][mn-debug] esp_mn_commands_update");
    {
        esp_mn_error_t *err_phrases = esp_mn_commands_update();
        if (err_phrases && err_phrases->num > 0) {
            wake_set_error(inst, "wake: phrase not parseable by MultiNet");
            wake_trace(inst, "[wake.so][mn-debug] commands_update bad phrase");
            wake_deinit_backend(inst);
            return MODULE_ERR_INVALID_ARG;
        }
    }
    wake_trace_heap(inst, "commands update done");
    if (selected_threshold_pct < 1) selected_threshold_pct = 1;
    if (selected_threshold_pct > 99) selected_threshold_pct = 99;
    {
        /* MN7 set_det_threshold returns (int)logf(threshold), NOT an
         * esp_err_t: threshold 0.20 returns -1 (verified by disassembling
         * libmultinet.a model_set_det_threshold, 2026-12-30). Treating
         * nonzero as failure deinit'ed a healthy model and Lua showed
         * "audio: wake:set_det_thr...". Log the value, never fail on it. */
        int thr_ret = inst->iface->set_det_threshold(
            inst->model_data,
            (float)selected_threshold_pct / 100.0f);
        char buf[128];
        snprintf(buf, sizeof(buf),
                 "[wake.so][mn-debug] set_det_threshold ret=%d (ignored)",
                 thr_ret);
        wake_trace(inst, buf);
    }
    wake_trace(inst, "[wake.so][mn-debug] MultiNet phrase ready");
    wake_trace(inst, "[wake.so] MultiNet phrase ready");''')

# detect state handling: replace WAKENET constants and detection condition
s = s.replace('WAKENET_NO_DETECT', 'ESP_MN_STATE_DETECTING')
s = s.replace('state == WAKENET_DETECTED || state > 0', 'state == ESP_MN_STATE_DETECTED')
# timeout: clean and continue (in feed loops, after detect) - handled by clean in detect wrapper below

# l_start: accept official model names, map to mn7_cn; optional phrase/threshold
rep('''        const char *model = wake_read_string_field(L, host, 1, "model", "wn9s_nihaoxiaozhi");
        const char *root = wake_read_string_field(L, host, 1, "model_root", WAKE_MODEL_PATH_STRING);
        if (strcmp(model, "wn9s_hiesp") && strcmp(model, "wn9s_nihaoxiaozhi"))
            return push_error(L, host, "unsupported wake model");''',
    '''        const char *model = wake_read_string_field(L, host, 1, "model", "mn7_cn");
        const char *root = wake_read_string_field(L, host, 1, "model_root", WAKE_MODEL_PATH_STRING);
        const char *phrase = wake_read_string_field(L, host, 1, "phrase", selected_phrase);
        int threshold = wake_read_int_field(L, host, 1, "threshold", selected_threshold_pct);
        /* Official Lua passes wn9s_* names; this module always runs
         * MultiNet7 with the Asurada phrase regardless of that setting. */
        if (strcmp(model, "wn9s_hiesp") && strcmp(model, "wn9s_nihaoxiaozhi") &&
            strcmp(model, "mn7_cn"))
            return push_error(L, host, "unsupported wake model");
        model = "mn7_cn";
        if (strlen(phrase) >= sizeof(selected_phrase))
            return push_error(L, host, "wake phrase too long");''')
rep('''        snprintf(selected_model, sizeof(selected_model), "%s", model);
        if (root != selected_root) snprintf(selected_root, sizeof(selected_root), "%s", root);
        selected_word = strcmp(model, "wn9s_hiesp") == 0 ? "Hi ESP" : "你好小智";
        snprintf(selected_index, sizeof(selected_index), "%s/%s/wn9_index", selected_root, selected_model);
        snprintf(selected_data, sizeof(selected_data), "%s/%s/wn9_data", selected_root, selected_model);''',
    '''        snprintf(selected_model, sizeof(selected_model), "%s", model);
        if (root != selected_root) snprintf(selected_root, sizeof(selected_root), "%s", root);
        if (phrase != selected_phrase) snprintf(selected_phrase, sizeof(selected_phrase), "%s", phrase);
        selected_threshold_pct = threshold;
        selected_word = "Hey \\xe9\\x98\\xbf\\xe6\\x96\\xaf\\xe6\\x8b\\x89";
        snprintf(selected_index, sizeof(selected_index), "%s/%s/mn7_index", selected_root, selected_model);
        snprintf(selected_data, sizeof(selected_data), "%s/%s/mn7_data", selected_root, selected_model);
        snprintf(selected_vocab, sizeof(selected_vocab), "%s/%s/vocab", selected_root, selected_model);
        snprintf(selected_info, sizeof(selected_info), "%s/%s/_MODEL_INFO_", selected_root, selected_model);
        snprintf(selected_commands, sizeof(selected_commands), "%s/fst/commands_cn.txt", selected_root);''')

s = s.replace('"synthetic PCM was fed to real WakeNet; it should normally not wake"',
              '"synthetic PCM was fed to real MultiNet; it should normally not wake"')
s = s.replace('"wake: synthetic fallback, not real WakeNet"', '"wake: synthetic fallback, not real MultiNet"')
s = s.replace('[wake.so] create WakeNet9s wn9s_nihaoxiaozhi sdcard',
              '[wake.so] create MultiNet7 mn7_cn Hey Asurada sdcard')
# l_start / l_capture_start entry+return logs (Lua contract tracing)
rep('''    err = wake_init_backend(inst);
    if (err != MODULE_OK) {
        return push_error(L, host, inst->last_error);
    }
    host->lua.pushboolean(L, 1);
    return 1;
}

/**
 * @brief Lua: wake.stop() -> true.''',
    '''    wake_trace(inst, "[wake.so][mn-debug] l_start init begin");
    err = wake_init_backend(inst);
    {
        char buf[256];
        snprintf(buf, sizeof(buf),
                 "[wake.so][mn-debug] l_start init ret=%d err=%s",
                 err, err == MODULE_OK ? "" : inst->last_error);
        wake_trace(inst, buf);
    }
    if (err != MODULE_OK) {
        return push_error(L, host, inst->last_error);
    }
    wake_trace(inst, "[wake.so][mn-debug] l_start return true");
    host->lua.pushboolean(L, 1);
    return 1;
}

/**
 * @brief Lua: wake.stop() -> true.''')
rep('''    if (inst->capture_running) {
        host->lua.pushboolean(L, 1);
        return 1;
    }
    err = wake_init_backend(inst);''',
    '''    wake_trace(inst, "[wake.so][mn-debug] l_capture_start entry");
    if (inst->capture_running) {
        wake_trace(inst, "[wake.so][mn-debug] l_capture_start already running");
        host->lua.pushboolean(L, 1);
        return 1;
    }
    err = wake_init_backend(inst);''')

# status fields: add phrase/threshold after word field in push_status_table
rep('    set_string_field(L, host, "word", WAKE_WORD);\n    set_string_field(L, host, "model_path", WAKE_MODEL_PATH_STRING);',
    '    set_string_field(L, host, "word", WAKE_WORD);\n    set_string_field(L, host, "phrase", selected_phrase);\n    set_integer_field(L, host, "threshold", selected_threshold_pct);\n    set_string_field(L, host, "model_path", WAKE_MODEL_PATH_STRING);')


# capture/first-detect logging; effective stack is raised to the 32 KB
# floor above regardless of the official Lua task_stack=8192.
rep('    if (stack_bytes < (int)WAKE_CAPTURE_DEFAULT_STACK) stack_bytes = (int)WAKE_CAPTURE_DEFAULT_STACK;',
    '''    {
        char buf[192];
        snprintf(buf, sizeof(buf),
                 "[wake.so][mn-debug] capture_start requested_stack=%d "
                 "chunk_samples=%d channels=%d",
                 stack_bytes, (int)inst->chunk_samples, (int)inst->channel_count);
        wake_trace(inst, buf);
    }
    if (stack_bytes < (int)WAKE_CAPTURE_DEFAULT_STACK) stack_bytes = (int)WAKE_CAPTURE_DEFAULT_STACK;
    {
        char buf[128];
        snprintf(buf, sizeof(buf),
                 "[wake.so][mn-debug] capture_start effective_stack=%d",
                 stack_bytes);
        wake_trace(inst, buf);
        wake_trace_heap(inst, "capture_start");
    }''')
rep('        host->serial.println("[wake.so] capture task start");',
    '        host->serial.println("[wake.so][mn-debug] capture task start");')
s = s.replace('[wake.so] create MultiNet7 mn7_cn Hey Asurada sdcard',
              '[wake.so][mn-debug] module create MultiNet7 mn7_cn Hey Asurada sdcard version=' + '0.5.4-multinet-threshold')

# timeout clean + extra shims
s = s.replace("state = inst->iface->detect(inst->model_data, inst->chunk_scratch);",
"""if (!inst->detect_logged) wake_trace(inst, "[wake.so][mn-debug] first detect begin");
        state = inst->iface->detect(inst->model_data, inst->chunk_scratch);
        if (!inst->detect_logged) {
            char buf[128];
            snprintf(buf, sizeof(buf),
                     "[wake.so][mn-debug] first detect done state=%d", (int)state);
            wake_trace(inst, buf);
            wake_trace_heap(inst, "first detect done");
            inst->detect_logged = 1;
        }
        if (state == ESP_MN_STATE_TIMEOUT && inst->iface->clean) inst->iface->clean(inst->model_data);""")
s = s.replace("state = inst->iface->detect(inst->model_data, scratch);",
"state = inst->iface->detect(inst->model_data, scratch);\n        if (state == ESP_MN_STATE_TIMEOUT && inst->iface->clean) inst->iface->clean(inst->model_data);")
s = s.replace("int atoi(const char *str)",
"""char *strdup(const char *str)
{
    size_t len;
    if (!str) return NULL;
    len = strlen(str) + 1u;
    char *out = (char *)malloc(len);
    if (out) memcpy(out, str, len);
    return out;
}

void esp_log_write(int level, const char *tag, const char *format, ...)
{
    char buf[192];
    va_list ap;
    (void)level;
    if (!format) format = "";
    if (tag) { wake_write_text(tag); wake_write_text(": "); }
    va_start(ap, format);
    wake_vformat(buf, sizeof(buf), format, ap);
    va_end(ap);
    wake_write_text(buf);
}

double atof(const char *str) { return str ? strtod(str, NULL) : 0.0; }

int atoi(const char *str)""", 1)

p.write_text(s)
print("wake_module.c transformed", len(s))

# sdkconfig.defaults
cfg = base/"sdkconfig.defaults"
cfg.write_text("CONFIG_MODEL_IN_SDCARD=y\n# CONFIG_MODEL_IN_FLASH is not set\n"
               "CONFIG_SR_MN_CN_MULTINET7_QUANT=y\n"
               "CONFIG_ELF_LOADER=y\nCONFIG_ELF_DYNAMIC_LOAD_SHARED_OBJECT=y\n")
print("sdkconfig.defaults written")

# CMakeLists: add multinet + fst libs, picfix sections generic
cm = base/"CMakeLists.txt"
c = cm.read_text()
c = c.replace('set(wake_copied_hufzip_lib "${wake_patched_lib_dir}/libhufzip.a")',
 'set(wake_copied_hufzip_lib "${wake_patched_lib_dir}/libhufzip.a")\n'
 'set(wake_copied_multinet_lib "${wake_patched_lib_dir}/libmultinet.a")\n'
 'set(wake_copied_fst_lib "${wake_patched_lib_dir}/libfst.a")')
c = c.replace('''add_custom_target(wake_picfix_libs
    DEPENDS
        "${wake_patched_wakenet_lib}"
        "${wake_patched_speech_lib}"
        "${wake_copied_dl_lib}"
        "${wake_copied_hufzip_lib}"
)''',
'''foreach(_mn_lib multinet fst)
    add_custom_command(
        OUTPUT "${wake_patched_lib_dir}/lib${_mn_lib}.a"
        COMMAND ${CMAKE_COMMAND} -E make_directory "${wake_patched_lib_dir}"
        COMMAND ${CMAKE_COMMAND} -E copy_if_different
                "${wake_esp_sr_lib_dir}/lib${_mn_lib}.a"
                "${wake_patched_lib_dir}/lib${_mn_lib}.a"
        COMMAND "${wake_objcopy}"
                --rename-section .rodata.esp_sr_multinet7_quantized=.data.esp_sr_multinet7_quantized,alloc,load,contents,data
                --rename-section .rodata.esp_sr_multinet6_quantized=.data.esp_sr_multinet6_quantized,alloc,load,contents,data
                "patched_libs/lib${_mn_lib}.a"
        DEPENDS "${wake_esp_sr_lib_dir}/lib${_mn_lib}.a"
        VERBATIM
    )
endforeach()

add_custom_target(wake_picfix_libs
    DEPENDS
        "${wake_patched_wakenet_lib}"
        "${wake_patched_speech_lib}"
        "${wake_copied_dl_lib}"
        "${wake_copied_hufzip_lib}"
        "${wake_copied_multinet_lib}"
        "${wake_copied_fst_lib}"
)''')
c = c.replace('''    "${wake_copied_dl_lib}"
    "${wake_copied_hufzip_lib}"''',
'''    "${wake_copied_dl_lib}"
    "${wake_copied_hufzip_lib}"
    "${wake_copied_multinet_lib}"
    "${wake_copied_fst_lib}"
    "${wake_build_dir}/esp-idf/espressif__esp-sr/libespressif__esp-sr.a"''')
cm.write_text(c)
print("CMakeLists transformed")

# extra picfix sections + ELF_LIBS reorder (static link order matters;
# elf_loader drops --start-group flags)
c = cm.read_text()
for sec in ["esp_sr_multinet5_quantized8", "element_a", "element_b", "build_fsts", "model_create"]:
    if sec not in c:
        c = c.replace("--rename-section .rodata.esp_sr_multinet6_quantized=",
            f"--rename-section .rodata.{sec}=.data.{sec},alloc,load,contents,data\n                --rename-section .rodata.esp_sr_multinet6_quantized=", 1)
start = c.index("set(ELF_LIBS"); end = c.index(")\n", start) + 2
new = """set(ELF_LIBS
    "${wake_esp_sr_dir}/src/esp_sr_debug.c"
    "${wake_copied_multinet_lib}"
    "${wake_copied_fst_lib}"
    "${wake_build_dir}/esp-idf/espressif__esp-sr/libespressif__esp-sr.a"
    "${wake_patched_speech_lib}"
    "${wake_copied_dl_lib}"
    "${wake_copied_hufzip_lib}"
    "${wake_patched_wakenet_lib}"
    "${wake_build_dir}/esp-idf/espressif__cjson/libespressif__cjson.a"
    "${wake_build_dir}/esp-idf/espressif__dl_fft/libespressif__dl_fft.a"
    "${wake_build_dir}/esp-idf/espressif__esp-dsp/libespressif__esp-dsp.a"
    "${wake_copied_multinet_lib}"
    "${wake_copied_fst_lib}"
    "${wake_patched_speech_lib}"
    "${wake_copied_dl_lib}"
    "${WAKE_LIBM}"
    "${WAKE_LIBGCC}"
)
"""
cm.write_text(c[:start] + new + c[end:])
print("multinet patch complete")
