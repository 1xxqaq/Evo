/* 空壳 OBS 插件（tools/obs_lite.py 编成 DLL，顶替内置 OBS 里录像用不到的核心插件：浏览器、采集卡、摄像头……）。

   OBS 33 的 obs.dll 里写死了一份"核心插件"名单（core\<名字>\<名字>.dll），名单上的插件文件少一个，
   OBS 就一个插件都不加载（2026-11-30 实测：日志 "Failed to load core module aja"，后面 Loaded Modules 是空的，
   还弹"缺少编码器"）。原版里 AJA 每次都"初始化失败"、OBS 跳过它接着往下走，这个空壳照做：找得到、打得开，
   初始化时直接返回 false。只导出 OBS 认插件要的几个函数，不引用 OBS 的任何文件。

   编法（obs_lite.py 自动做）：gcc -shared -O2 -s -static -o obs_stub.dll obs_stub.c（MSYS2 的 ucrt64） */
#include <stdbool.h>
#include <stdint.h>

static void *module;

__declspec(dllexport) void obs_module_set_pointer(void *m) { module = m; }
__declspec(dllexport) void *obs_current_module(void) { return module; }
__declspec(dllexport) uint32_t obs_module_ver(void) { return 33u << 24; }
__declspec(dllexport) bool obs_module_load(void) { return false; }
__declspec(dllexport) void obs_module_unload(void) {}
__declspec(dllexport) void obs_module_set_locale(const char *locale) { (void)locale; }
__declspec(dllexport) void obs_module_free_locale(void) {}
__declspec(dllexport) const char *obs_module_name(void) { return "Evo stub"; }
__declspec(dllexport) const char *obs_module_description(void) { return "Not used for recording (Evo)"; }
