// 自动生成，别手改：python tools/community_options.py 从 code/launch_options.py 写的（工具页「启动项」的清单）。
// 方案分享的服务器按它检查玩家传的方案：只收清单里的项、数字在范围里、"选一个"的组（set）只选一个。顺序就是页面上的顺序
export const OPTIONS = [
  {
    "id": "fps_cap",
    "set": "fps",
    "label": "锁帧",
    "args": "+fps_max {fps}",
    "fields": [
      {
        "key": "fps",
        "min": 30,
        "max": 1000
      }
    ]
  },
  {
    "id": "fps_uncap",
    "set": "fps",
    "label": "不锁帧",
    "args": "+fps_max 0",
    "fields": []
  },
  {
    "id": "lobby_fps",
    "set": null,
    "label": "大厅不锁 60 帧",
    "args": "+lobby_max_fps 0",
    "fields": []
  },
  {
    "id": "showfps",
    "set": null,
    "label": "显示帧数",
    "args": "+cl_showfps 1",
    "fields": []
  },
  {
    "id": "showpos",
    "set": null,
    "label": "显示速度和位置",
    "args": "+cl_showpos 1",
    "fields": []
  },
  {
    "id": "input_thread",
    "set": null,
    "label": "画面不占输入的核心",
    "args": "-no_render_on_input_thread",
    "fields": []
  },
  {
    "id": "reflex",
    "set": null,
    "label": "N 卡低延迟（Reflex）",
    "args": "+gfx_nvnUseLowLatency 1",
    "fields": []
  },
  {
    "id": "fullscreen",
    "set": "window",
    "label": "全屏",
    "args": "-fullscreen",
    "fields": []
  },
  {
    "id": "windowed",
    "set": "window",
    "label": "窗口",
    "args": "-window",
    "fields": []
  },
  {
    "id": "borderless",
    "set": "window",
    "label": "无边框窗口",
    "args": "-window -noborder",
    "fields": []
  },
  {
    "id": "fov_120",
    "set": "fov",
    "label": "视野约 120",
    "args": "+cl_fovScale 1.7",
    "fields": []
  },
  {
    "id": "fov_116",
    "set": "fov",
    "label": "视野约 116",
    "args": "+cl_fovScale 1.6325",
    "fields": []
  },
  {
    "id": "res",
    "set": null,
    "label": "分辨率",
    "args": "-w {w} -h {h}",
    "fields": [
      {
        "key": "w",
        "min": 640,
        "max": 7680
      },
      {
        "key": "h",
        "min": 480,
        "max": 4320
      }
    ]
  },
  {
    "id": "letterbox",
    "set": null,
    "label": "去黑边",
    "args": "+mat_letterbox_aspect_goal 0 +mat_letterbox_aspect_threshold 0",
    "fields": []
  },
  {
    "id": "softened",
    "set": null,
    "label": "低暴力画面",
    "args": "+cl_is_softened_locale 1",
    "fields": []
  },
  {
    "id": "novid",
    "set": null,
    "label": "跳过开场动画",
    "args": "-novid",
    "fields": []
  },
  {
    "id": "voice_zh",
    "set": "voice",
    "label": "中文配音",
    "args": "+miles_language mandarin",
    "fields": []
  },
  {
    "id": "voice_en",
    "set": "voice",
    "label": "英文配音",
    "args": "+miles_language english",
    "fields": []
  },
  {
    "id": "voice_ja",
    "set": "voice",
    "label": "日语配音",
    "args": "+miles_language japanese",
    "fields": []
  }
];
