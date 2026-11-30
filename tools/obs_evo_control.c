/* Evo 控制内置 OBS 用的小插件（tools/obs_lite.py 编成 DLL，放在内置 OBS 的 core\obs-websocket\obs-websocket.dll，
   顶替 OBS 自带的控制接口 obs-websocket；2026-11-30）。

   为什么不用 obs-websocket：它写死了监听所有网卡（0.0.0.0），没有"只在本机"的选项，Windows 看到新程序监听网络就弹
   防火墙窗口问"是否允许公共网络和专用网络访问"（2026-11-30 实测），玩家第一次录像时会弹在游戏上面；局域网里也多一个能连的端口。
   不用它也不能靠"关窗口"让 OBS 停：正在录时 OBS 会把主窗口亮出来问"确定退出吗"（同一天实测）。

   这个插件只开一条 Windows 命名管道（本机两个程序之间的通道，不走网络）：名字由 Evo 启动 OBS 时放在环境变量 EVO_OBS_PIPE 里
   （每次随机），没有这个变量就什么都不做。每次连接收一行命令、回一行 JSON，然后断开：
     status            → {"ready":OBS 加载完了没有,"active":在不在录,"started_at":开始录的时刻,"stopped_at":停下的时刻,"path":录好的文件}
                          （时刻是 Unix 时间的秒数，和 Python 的 time.time() 同一个钟）
     start / stop      → 让 OBS 开始 / 停止录（和 obs-websocket 的 StartRecord、StopRecord 调的是同一个函数）
     size <源的名字>    → {"width":…,"height":…}：窗口采集抓到画面了没有（抓不到时宽度是 0）
     swap <场景> <藏起来的源> <亮出来的源> → 把场景里一个源藏起来、另一个亮出来（窗口采集抓不到时换成显示器采集）
     level <源的名字>   → {"peak":…}：这个源现在的音量峰值（0–1，第一次问时给它装上 OBS 的音量表；设置页"测试麦克风"用）
   只调 OBS 给插件用的函数（obs.dll、obs-frontend-api.dll 导出的，运行时用 GetProcAddress 找），不改 OBS 本身。

   编法（obs_lite.py 自动做）：gcc -shared -O2 -s -static -o obs_evo_control.dll obs_evo_control.c（MSYS2 的 ucrt64） */
#include <windows.h>
#include <stdbool.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define LOG_INFO 300
#define EVENT_RECORDING_STARTED 5   /* obs-frontend-api.h 的 enum obs_frontend_event */
#define EVENT_RECORDING_STOPPED 7
#define EVENT_FINISHED_LOADING 26

typedef void (*event_cb_t)(int event, void *data);
static void (*f_recording_start)(void);
static void (*f_recording_stop)(void);
static bool (*f_recording_active)(void);
static char *(*f_get_last_recording)(void);
static void (*f_add_event_callback)(event_cb_t cb, void *data);
static void (*f_remove_event_callback)(event_cb_t cb, void *data);
static void (*f_bfree)(void *ptr);
static void (*f_blog)(int level, const char *format, ...);
static void *(*f_get_source_by_name)(const char *name);
static uint32_t (*f_source_get_width)(void *source);
static uint32_t (*f_source_get_height)(void *source);
static void (*f_source_release)(void *source);
static void *(*f_scene_from_source)(void *source);
static void *(*f_scene_find_source)(void *scene, const char *name);
static void (*f_sceneitem_set_visible)(void *item, bool visible);
/* 音量表（obs-audio-controls.h）：回调给每个声道的峰值（分贝），没用到的声道是负无穷 */
#define MAX_AUDIO_CHANNELS 8
typedef void (*volmeter_cb_t)(void *param, const float magnitude[MAX_AUDIO_CHANNELS], const float peak[MAX_AUDIO_CHANNELS],
			      const float input_peak[MAX_AUDIO_CHANNELS]);
static void *(*f_volmeter_create)(int fader_type);
static bool (*f_volmeter_attach_source)(void *volmeter, void *source);
static void (*f_volmeter_add_callback)(void *volmeter, volmeter_cb_t cb, void *param);
static void (*f_volmeter_remove_callback)(void *volmeter, volmeter_cb_t cb, void *param);
static void (*f_volmeter_destroy)(void *volmeter);
static void *meter;
static char meter_source[256];
static volatile float meter_db = -1000.0f;

static void *module;
static wchar_t pipe_name[256];
static HANDLE server_thread;
static volatile LONG stopping;
static volatile LONG ready;
static volatile double started_at, stopped_at;  /* Unix 时间的秒数，0 = 还没有 */

static double now_unix(void)
{
	FILETIME ft;
	GetSystemTimePreciseAsFileTime(&ft);
	uint64_t t = ((uint64_t)ft.dwHighDateTime << 32) | ft.dwLowDateTime;
	return (double)(t - 116444736000000000ULL) / 1e7;
}

static void on_event(int event, void *data)
{
	(void)data;
	if (event == EVENT_RECORDING_STARTED) {
		started_at = now_unix();
		stopped_at = 0;
	} else if (event == EVENT_RECORDING_STOPPED) {
		stopped_at = now_unix();
	} else if (event == EVENT_FINISHED_LOADING) {
		InterlockedExchange(&ready, 1);
	}
}

static void on_level(void *param, const float magnitude[MAX_AUDIO_CHANNELS], const float peak[MAX_AUDIO_CHANNELS],
		     const float input_peak[MAX_AUDIO_CHANNELS])
{
	(void)param;
	(void)magnitude;
	(void)input_peak;
	float best = -1000.0f;
	for (int i = 0; i < MAX_AUDIO_CHANNELS; i++)
		if (peak[i] > best)
			best = peak[i];
	meter_db = best;
}

/* 给名字是 name 的源装上音量表（换了源就换一个），装好了返回 true */
static bool watch_level(const char *name)
{
	if (meter && strcmp(meter_source, name) == 0)
		return true;
	if (meter) {
		f_volmeter_remove_callback(meter, on_level, NULL);
		f_volmeter_destroy(meter);
		meter = NULL;
	}
	void *source = f_get_source_by_name(name);
	if (!source)
		return false;
	meter = f_volmeter_create(0);  /* OBS_FADER_CUBIC：只用来读峰值，类型无所谓 */
	bool ok = meter && f_volmeter_attach_source(meter, source);
	f_source_release(source);
	if (!ok) {
		if (meter)
			f_volmeter_destroy(meter);
		meter = NULL;
		return false;
	}
	meter_db = -1000.0f;
	f_volmeter_add_callback(meter, on_level, NULL);
	snprintf(meter_source, sizeof(meter_source), "%s", name);
	return true;
}

/* 把 s 写成 JSON 字符串（加引号，反斜杠、引号、控制字符转义）接到 out 后面 */
static void json_str(char *out, size_t cap, const char *s)
{
	size_t n = strlen(out);
	if (n + 2 >= cap)
		return;
	out[n++] = '"';
	for (; *s && n + 8 < cap; s++) {
		unsigned char c = (unsigned char)*s;
		if (c == '"' || c == '\\') {
			out[n++] = '\\';
			out[n++] = (char)c;
		} else if (c < 0x20) {
			n += (size_t)snprintf(out + n, cap - n, "\\u%04x", c);
		} else {
			out[n++] = (char)c;
		}
	}
	out[n++] = '"';
	out[n] = 0;
}

static void handle(char *cmd, char *out, size_t cap)
{
	char *arg = strchr(cmd, ' ');
	if (arg)
		*arg++ = 0;
	/* OBS 加载完（FINISHED_LOADING）以前不碰 obs_frontend_* 的函数：那时录像的输出还没建好，
	   问"上一次录的文件"会让 OBS 崩溃（2026-11-30 实测：刚启动 1 秒就问，OBS 弹"崩溃了"） */
	if (strcmp(cmd, "status") == 0) {
		if (!ready) {
			snprintf(out, cap, "{\"ready\":false,\"active\":false,\"started_at\":0,\"stopped_at\":0,\"path\":null}");
			return;
		}
		char *path = f_get_last_recording ? f_get_last_recording() : NULL;
		snprintf(out, cap, "{\"ready\":true,\"active\":%s,\"started_at\":%.6f,\"stopped_at\":%.6f,\"path\":",
			 f_recording_active() ? "true" : "false", started_at, stopped_at);
		if (path) {
			json_str(out, cap, path);
			f_bfree(path);
		} else {
			strncat(out, "null", cap - strlen(out) - 1);
		}
		strncat(out, "}", cap - strlen(out) - 1);
	} else if (strcmp(cmd, "start") == 0 || strcmp(cmd, "stop") == 0) {
		if (!ready) {
			snprintf(out, cap, "{\"ok\":false,\"error\":\"not ready\"}");
			return;
		}
		if (cmd[2] == 'a')  /* "start" */
			f_recording_start();
		else
			f_recording_stop();
		snprintf(out, cap, "{\"ok\":true}");
	} else if (strcmp(cmd, "size") == 0 && arg) {
		void *source = f_get_source_by_name(arg);
		uint32_t w = 0, h = 0;
		if (source) {
			w = f_source_get_width(source);
			h = f_source_get_height(source);
			f_source_release(source);
		}
		snprintf(out, cap, "{\"found\":%s,\"width\":%u,\"height\":%u}", source ? "true" : "false", w, h);
	} else if (strcmp(cmd, "swap") == 0 && arg) {
		char *hide = strchr(arg, ' ');
		char *show = hide ? strchr(hide + 1, ' ') : NULL;
		bool done = false;
		if (hide && show) {
			*hide++ = 0;
			*show++ = 0;
			void *scene_source = f_get_source_by_name(arg);
			if (scene_source) {
				void *scene = f_scene_from_source(scene_source);
				void *a = scene ? f_scene_find_source(scene, hide) : NULL;
				void *b = scene ? f_scene_find_source(scene, show) : NULL;
				if (a && b) {
					f_sceneitem_set_visible(a, false);
					f_sceneitem_set_visible(b, true);
					done = true;
				}
				f_source_release(scene_source);
			}
		}
		snprintf(out, cap, "{\"ok\":%s}", done ? "true" : "false");
	} else if (strcmp(cmd, "level") == 0 && arg) {
		bool found = watch_level(arg);
		float db = meter_db;
		double peak = (found && db > -200.0f) ? pow(10.0, db / 20.0) : 0.0;
		snprintf(out, cap, "{\"found\":%s,\"peak\":%.4f}", found ? "true" : "false", peak > 1.0 ? 1.0 : peak);
	} else {
		snprintf(out, cap, "{\"error\":\"unknown command\"}");
	}
}

static DWORD WINAPI serve(LPVOID param)
{
	(void)param;
	while (!stopping) {
		HANDLE pipe = CreateNamedPipeW(pipe_name, PIPE_ACCESS_DUPLEX, PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT |
					       PIPE_REJECT_REMOTE_CLIENTS, 1, 4096, 4096, 0, NULL);
		if (pipe == INVALID_HANDLE_VALUE) {
			Sleep(200);
			continue;
		}
		if (ConnectNamedPipe(pipe, NULL) || GetLastError() == ERROR_PIPE_CONNECTED) {
			char cmd[1024] = {0}, out[4096] = {0};
			DWORD got = 0, total = 0;
			while (total < sizeof(cmd) - 1 && ReadFile(pipe, cmd + total, (DWORD)(sizeof(cmd) - 1 - total), &got, NULL) &&
			       got) {
				total += got;
				if (memchr(cmd, '\n', total))
					break;
			}
			char *nl = memchr(cmd, '\n', total);
			if (nl)
				*nl = 0;
			if (!stopping && total) {
				handle(cmd, out, sizeof(out) - 2);
				strcat(out, "\n");
				DWORD wrote = 0;
				WriteFile(pipe, out, (DWORD)strlen(out), &wrote, NULL);
				FlushFileBuffers(pipe);
			}
			DisconnectNamedPipe(pipe);
		}
		CloseHandle(pipe);
	}
	return 0;
}

#define FIND(var, dll, name) ((var) = (__typeof__(var))(void *)GetProcAddress(dll, name))

__declspec(dllexport) void obs_module_set_pointer(void *m) { module = m; }
__declspec(dllexport) void *obs_current_module(void) { return module; }
__declspec(dllexport) uint32_t obs_module_ver(void) { return 33u << 24; }
__declspec(dllexport) void obs_module_set_locale(const char *locale) { (void)locale; }
__declspec(dllexport) void obs_module_free_locale(void) {}
__declspec(dllexport) const char *obs_module_name(void) { return "Evo control"; }
__declspec(dllexport) const char *obs_module_description(void) { return "Lets Evo start and stop recording (local named pipe)"; }

__declspec(dllexport) bool obs_module_load(void)
{
	wchar_t name[200];
	DWORD n = GetEnvironmentVariableW(L"EVO_OBS_PIPE", name, 200);
	if (n == 0 || n >= 200)
		return false;  /* 不是 Evo 启动的：什么都不做（OBS 日志里是"初始化失败"，和空壳一样） */
	HMODULE obs = GetModuleHandleW(L"obs.dll"), fe = GetModuleHandleW(L"obs-frontend-api.dll");
	if (!obs || !fe)
		return false;
	FIND(f_recording_start, fe, "obs_frontend_recording_start");
	FIND(f_recording_stop, fe, "obs_frontend_recording_stop");
	FIND(f_recording_active, fe, "obs_frontend_recording_active");
	FIND(f_get_last_recording, fe, "obs_frontend_get_last_recording");
	FIND(f_add_event_callback, fe, "obs_frontend_add_event_callback");
	FIND(f_remove_event_callback, fe, "obs_frontend_remove_event_callback");
	FIND(f_bfree, obs, "bfree");
	FIND(f_blog, obs, "blog");
	FIND(f_get_source_by_name, obs, "obs_get_source_by_name");
	FIND(f_source_get_width, obs, "obs_source_get_width");
	FIND(f_source_get_height, obs, "obs_source_get_height");
	FIND(f_source_release, obs, "obs_source_release");
	FIND(f_scene_from_source, obs, "obs_scene_from_source");
	FIND(f_scene_find_source, obs, "obs_scene_find_source");
	FIND(f_sceneitem_set_visible, obs, "obs_sceneitem_set_visible");
	FIND(f_volmeter_create, obs, "obs_volmeter_create");
	FIND(f_volmeter_attach_source, obs, "obs_volmeter_attach_source");
	FIND(f_volmeter_add_callback, obs, "obs_volmeter_add_callback");
	FIND(f_volmeter_remove_callback, obs, "obs_volmeter_remove_callback");
	FIND(f_volmeter_destroy, obs, "obs_volmeter_destroy");
	if (!f_recording_start || !f_recording_stop || !f_recording_active || !f_add_event_callback || !f_bfree ||
	    !f_get_source_by_name || !f_source_get_width || !f_source_get_height || !f_source_release ||
	    !f_scene_from_source || !f_scene_find_source || !f_sceneitem_set_visible || !f_volmeter_create ||
	    !f_volmeter_attach_source || !f_volmeter_add_callback || !f_volmeter_remove_callback || !f_volmeter_destroy)
		return false;
	_snwprintf(pipe_name, 256, L"\\\\.\\pipe\\%s", name);
	f_add_event_callback(on_event, NULL);
	server_thread = CreateThread(NULL, 0, serve, NULL, 0, NULL);
	if (f_blog)
		f_blog(LOG_INFO, "[evo-control] listening on a local named pipe (no network)");
	return server_thread != NULL;
}

__declspec(dllexport) void obs_module_unload(void)
{
	if (!server_thread)
		return;
	InterlockedExchange(&stopping, 1);
	HANDLE wake = CreateFileW(pipe_name, GENERIC_READ | GENERIC_WRITE, 0, NULL, OPEN_EXISTING, 0, NULL);  /* 叫醒等连接的线程 */
	if (wake != INVALID_HANDLE_VALUE)
		CloseHandle(wake);
	WaitForSingleObject(server_thread, 1000);
	CloseHandle(server_thread);
	if (f_remove_event_callback)
		f_remove_event_callback(on_event, NULL);
	if (meter) {
		f_volmeter_remove_callback(meter, on_level, NULL);
		f_volmeter_destroy(meter);
		meter = NULL;
	}
}
