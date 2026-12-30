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
rep('#define WAKE_VERSION "0.4.0"', '#define WAKE_VERSION "0.5.0-multinet"')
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
    'static char selected_index[192] = WAKE_STRINGIFY(WAKE_MODEL_PATH) "/mn7_cn/mn7_index";\nstatic char selected_data[192] = WAKE_STRINGIFY(WAKE_MODEL_PATH) "/mn7_cn/mn7_data";\nstatic char selected_vocab[192] = WAKE_STRINGIFY(WAKE_MODEL_PATH) "/mn7_cn/vocab";')
rep('    const esp_wn_iface_t *iface;', '    const esp_mn_iface_t *iface;')
rep('"WakeNet9s nihaoxiaozhi dynamic module"', '"MultiNet7 Hey Asurada dynamic module"')

# extra libc shims needed by libmultinet/libfst
rep('static const module_manifest_t s_manifest = {',
    'int atoi(const char *str)\n{\n    int sign = 1;\n    long value = 0;\n    if (!str) return 0;\n    while (wake_is_space_char(*str)) ++str;\n    if (*str == \'-\' || *str == \'+\') { sign = (*str == \'-\') ? -1 : 1; ++str; }\n    while (wake_is_digit_char(*str)) { value = value * 10 + (*str - \'0\'); ++str; }\n    return (int)(sign * value);\n}\n\n'
    'char *strncat(char *dst, const char *src, size_t n)\n{\n    char *out = dst;\n    dst += strlen(dst);\n    while (n-- && *src) *dst++ = *src++;\n    *dst = \'\\0\';\n    return out;\n}\n\n'
    'int putchar(int c)\n{\n    char buf[2] = {(char)c, \'\\0\'};\n    wake_write_text(buf);\n    return c;\n}\n\n'
    'static const module_manifest_t s_manifest = {')
# wake_write_text is defined before manifest? check order: wake_write_text defined earlier yes.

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
    return 1;''')

# deinit: free commands
rep('''    if (inst->iface && inst->model_data) {
        inst->iface->destroy(inst->model_data);
    }''',
    '''    if (inst->iface && inst->model_data) {
        esp_mn_commands_free();
        inst->iface->destroy(inst->model_data);
    }''')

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
    '''    inst->iface = esp_mn_handle_from_name(WAKE_MODEL);
    if (!inst->iface) {
        wake_set_error(inst, "wake: esp_mn_handle_from_name failed");
        wake_deinit_backend(inst);
        return MODULE_ERR_UNSUPPORTED;
    }

    inst->model_data = inst->iface->create(WAKE_MODEL, WAKE_MN_DURATION_MS);
    if (!inst->model_data) {
        wake_set_error(inst, "wake: MultiNet create failed");
        wake_deinit_backend(inst);
        return MODULE_ERR_NO_MEMORY;
    }

    if (esp_mn_commands_alloc(inst->iface, inst->model_data) != 0) {
        wake_set_error(inst, "wake: esp_mn_commands_alloc failed");
        wake_deinit_backend(inst);
        return MODULE_ERR_NO_MEMORY;
    }
    esp_mn_commands_clear();
    if (esp_mn_commands_add(1, selected_phrase) != 0) {
        wake_set_error(inst, "wake: esp_mn_commands_add phrase failed");
        wake_deinit_backend(inst);
        return MODULE_ERR_INVALID_ARG;
    }
    {
        esp_mn_error_t *err_phrases = esp_mn_commands_update();
        if (err_phrases && err_phrases->num > 0) {
            wake_set_error(inst, "wake: phrase not parseable by MultiNet");
            wake_deinit_backend(inst);
            return MODULE_ERR_INVALID_ARG;
        }
    }
    if (selected_threshold_pct < 1) selected_threshold_pct = 1;
    if (selected_threshold_pct > 99) selected_threshold_pct = 99;
    inst->iface->set_det_threshold(inst->model_data,
                                   (float)selected_threshold_pct / 100.0f);
    wake_trace(inst, "[wake.so] MultiNet phrase ready");

    inst->sample_rate = inst->iface->get_samp_rate(inst->model_data);
    inst->chunk_samples = inst->iface->get_samp_chunksize(inst->model_data);
    inst->channel_count = 1;
    inst->word_count = 1;''')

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
        snprintf(selected_vocab, sizeof(selected_vocab), "%s/%s/vocab", selected_root, selected_model);''')

s = s.replace('"synthetic PCM was fed to real WakeNet; it should normally not wake"',
              '"synthetic PCM was fed to real MultiNet; it should normally not wake"')
s = s.replace('"wake: synthetic fallback, not real WakeNet"', '"wake: synthetic fallback, not real MultiNet"')
s = s.replace('[wake.so] create WakeNet9s wn9s_nihaoxiaozhi sdcard',
              '[wake.so] create MultiNet7 mn7_cn Hey Asurada sdcard')
# status fields: add phrase/threshold after word field in push_status_table
rep('    set_string_field(L, host, "word", WAKE_WORD);\n    set_string_field(L, host, "model_path", WAKE_MODEL_PATH_STRING);',
    '    set_string_field(L, host, "word", WAKE_WORD);\n    set_string_field(L, host, "phrase", selected_phrase);\n    set_integer_field(L, host, "threshold", selected_threshold_pct);\n    set_string_field(L, host, "model_path", WAKE_MODEL_PATH_STRING);')


# timeout clean + extra shims
s = s.replace("state = inst->iface->detect(inst->model_data, inst->chunk_scratch);",
"state = inst->iface->detect(inst->model_data, inst->chunk_scratch);\n        if (state == ESP_MN_STATE_TIMEOUT && inst->iface->clean) inst->iface->clean(inst->model_data);")
s = s.replace("state = inst->iface->detect(inst->model_data, scratch);",
"state = inst->iface->detect(inst->model_data, scratch);\n        if (state == ESP_MN_STATE_TIMEOUT && inst->iface->clean) inst->iface->clean(inst->model_data);")
s = s.replace("int atoi(const char *str)",
"""char *strdup(const char *str)
{
    size_t len = strlen(str) + 1u;
    char *out = (char *)malloc(len);
    if (out) memcpy(out, str, len);
    return out;
}

void esp_log_write(int level, const char *tag, const char *format, ...)
{
    char buf[192];
    va_list ap;
    (void)level;
    if (tag) { wake_write_text(tag); wake_write_text(": "); }
    va_start(ap, format);
    wake_vformat(buf, sizeof(buf), format, ap);
    va_end(ap);
    wake_write_text(buf);
}

double atof(const char *str) { return strtod(str, NULL); }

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
