/* 设置页「收支公示」卡片里的水池（2026-12-02 用户要的：在 React Bits 上看了水波的效果，选了"水位表示结余"）。
   照那种效果的样子自己写的，没有用 React Bits 的代码（它的许可证 MIT + Commons Clause 不让改写后再发布，和 AGPL 也合不到一起）。

   - 水位 = 结余占收入的比例（<canvas data-level="0–1">，finance_data.level 算好的），最高画到卡片的 MAX_LEVEL；0 就是空池子
   - 打开时水从底下涨上来；水面是一排小柱子连成的弹簧（常见的一维水波：每根被拉回原位，再带动左右两根），
     鼠标在卡片上划过时按移动的快慢压一下那里的水面，波纹往两边散开、慢慢平静；刚打开、鼠标移进来时水面轻轻晃几下
   - 原则 2（轻量）：水面平静了就停下，不再每帧画（CPU 回到 0）；页面看不见（最小化、切到别的页）时也停
   - Windows 里关了"动画效果"（prefers-reduced-motion）：直接画静止的水面，鼠标划过不起波纹
   - 颜色读 CSS 变量 --water-rgb、--water-top、--water-bottom、--water-line（style.css，深浅两套；浅色的很淡，
     字压在水上对比度照样够），换主题时重画
   用法：evoFinanceWater(canvas)。卡片被换掉（重新读取）以后对新的 canvas 再调一次，旧的自己停下 */
(function () {
  "use strict";
  var GAP = 4;               // 每根小柱子多宽（像素）
  var TENSION = 0.03;        // 拉回原位的力
  var DAMP = 0.035;          // 阻力：越大平静得越快
  var SPREAD = 0.2;          // 带动左右两根的力
  var PUSH = 0.18;           // 鼠标划过时压水面的力（乘移动的像素数）
  var PUSH_MAX = 6;
  var MAX_LEVEL = 0.86;      // 水满时（结余 = 收入）水面在卡片高度的这个位置
  var RISE_MS = 1400;        // 打开时涨水多久
  var SWAY = 2.4;            // 轻轻晃的幅度（像素），每帧乘 SWAY_DECAY 慢慢停下
  var SWAY_DECAY = 0.988;
  var STILL = 0.04;          // 都小于这个就算平静了
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)");

  function colors() {
    var s = getComputedStyle(document.documentElement);
    function num(name, fallback) { var v = parseFloat(s.getPropertyValue(name)); return isNaN(v) ? fallback : v; }
    return { rgb: s.getPropertyValue("--water-rgb").trim() || "76, 154, 255",
             top: num("--water-top", 0.16), bottom: num("--water-bottom", 0.26), line: num("--water-line", 0.7) };
  }

  window.evoFinanceWater = function (canvas) {
    if (!canvas || !canvas.getContext) return;
    var box = canvas.parentElement;
    var ctx = canvas.getContext("2d");
    var target = Math.min(Math.max(parseFloat(canvas.dataset.level) || 0, 0), 1);
    var level = reduce.matches ? target : 0;
    var started = performance.now();
    var width = 0, height = 0, h = [], v = [];
    var sway = reduce.matches ? 0 : SWAY, phase = 0, raf = 0, paint = colors();

    function resize() {
      var rect = canvas.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
      width = rect.width; height = rect.height;
      canvas.width = Math.max(1, Math.round(width * dpr));
      canvas.height = Math.max(1, Math.round(height * dpr));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      var n = Math.max(2, Math.ceil(width / GAP) + 1);
      while (h.length < n) { h.push(0); v.push(0); }
      h.length = v.length = n;
    }

    function surface(i, back) {  // 第 i 根柱子的水面高度（离卡片顶多少像素）
      var x = i * GAP, wave = back
        ? sway * 0.8 * Math.sin(x * 0.045 - phase * 1.2 + 1.7)
        : sway * (0.65 * Math.sin(x * 0.03 + phase) + 0.35 * Math.sin(x * 0.075 - phase * 1.4));
      return height - level * height * MAX_LEVEL + (back ? h[i] * 0.5 : h[i]) + wave;
    }

    function trace(back) {  // 一层水的轮廓（不另起路径，可以接在别的路径后面）
      ctx.moveTo(0, height);
      for (var i = 0; i < h.length; i++) ctx.lineTo(Math.min(i * GAP, width), surface(i, back));
      ctx.lineTo(width, height);
      ctx.closePath();
    }

    function draw() {
      ctx.clearRect(0, 0, width, height);
      if (level <= 0.001 || !width) return;
      var top = height - level * height * MAX_LEVEL;
      // 后面一层：淡一点、和前面错开，看起来有深度。只画在前面那层水面的上方（裁掉重叠的部分），
      // 不然两层叠在一起颜色变浓，浅色主题下压在水上的灰字就不够清楚了
      ctx.save();
      ctx.beginPath();
      ctx.rect(0, 0, width, height);
      trace(false);
      ctx.clip("evenodd");
      ctx.beginPath();
      trace(true);
      ctx.fillStyle = "rgba(" + paint.rgb + "," + paint.top * 0.7 + ")";
      ctx.fill();
      ctx.restore();
      var grad = ctx.createLinearGradient(0, top, 0, height);
      grad.addColorStop(0, "rgba(" + paint.rgb + "," + paint.top + ")");
      grad.addColorStop(1, "rgba(" + paint.rgb + "," + paint.bottom + ")");
      ctx.fillStyle = grad;
      ctx.beginPath();
      trace(false);
      ctx.fill();
      ctx.beginPath();  // 水面一道亮线
      for (var i = 0; i < h.length; i++) ctx[i ? "lineTo" : "moveTo"](Math.min(i * GAP, width), surface(i, false));
      ctx.strokeStyle = "rgba(" + paint.rgb + "," + paint.line + ")";
      ctx.lineWidth = 1.5;
      ctx.stroke();
    }

    function step() {
      var i, n = h.length, moving = 0, left = [], right = [];
      for (i = 0; i < n; i++) {
        v[i] += -TENSION * h[i] - DAMP * v[i];
        h[i] += v[i];
      }
      for (var pass = 0; pass < 2; pass++) {
        for (i = 0; i < n; i++) {
          left[i] = i > 0 ? SPREAD * (h[i] - h[i - 1]) : 0;
          right[i] = i < n - 1 ? SPREAD * (h[i] - h[i + 1]) : 0;
        }
        for (i = 0; i < n; i++) {
          if (i > 0) { v[i - 1] += left[i]; h[i - 1] += left[i]; }
          if (i < n - 1) { v[i + 1] += right[i]; h[i + 1] += right[i]; }
        }
      }
      for (i = 0; i < n; i++) moving = Math.max(moving, Math.abs(h[i]), Math.abs(v[i]));
      return moving;
    }

    function tick(now) {
      raf = 0;
      if (!canvas.isConnected) return stop();  // 卡片被换掉了
      var t = Math.min((now - started) / RISE_MS, 1);
      level = target * (1 - Math.pow(1 - t, 3));
      phase += 0.04;
      sway *= SWAY_DECAY;
      var moving = step();
      if (t >= 1 && sway < STILL && moving < STILL) {  // 平静了：画最后一帧，停下
        sway = 0;
        for (var i = 0; i < h.length; i++) h[i] = v[i] = 0;
        draw();
        return;
      }
      draw();
      if (!document.hidden) raf = requestAnimationFrame(tick);
    }

    function wake() {
      if (!raf && !reduce.matches && !document.hidden && canvas.isConnected) raf = requestAnimationFrame(tick);
    }

    function still() {  // 不动画，只按现在的样子重画（换主题、改大小、关了动画效果）
      paint = colors();
      if (reduce.matches) { level = target; sway = 0; for (var i = 0; i < h.length; i++) h[i] = v[i] = 0; }
      draw();
    }

    function onMove(e) {
      if (reduce.matches || level <= 0.001) return;
      var rect = canvas.getBoundingClientRect();
      var x = e.clientX - rect.left, y = e.clientY - rect.top;
      if (y < height - level * height * MAX_LEVEL - 24) return;  // 离水面太远（在水面上方 24 像素以外）不起波纹
      var i = Math.round(x / GAP);
      if (i < 0 || i >= h.length) return;
      var push = Math.min(Math.hypot(e.movementX || 0, e.movementY || 0) * PUSH, PUSH_MAX);
      v[i] += push;
      if (i > 0) v[i - 1] += push * 0.5;
      if (i < h.length - 1) v[i + 1] += push * 0.5;
      wake();
    }

    function onEnter() {
      if (reduce.matches) return;
      sway = Math.max(sway, SWAY * 0.5);
      wake();
    }

    var sizer = window.ResizeObserver ? new ResizeObserver(function () { resize(); still(); }) : null;
    var themer = new MutationObserver(still);
    function onVisible() { if (!document.hidden) wake(); }
    function stop() {
      if (raf) cancelAnimationFrame(raf);
      raf = 0;
      if (sizer) sizer.disconnect();
      themer.disconnect();
      box.removeEventListener("pointermove", onMove);
      box.removeEventListener("pointerenter", onEnter);
      document.removeEventListener("visibilitychange", onVisible);
      reduce.removeEventListener("change", still);
    }

    resize();
    if (sizer) sizer.observe(canvas);
    themer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "class"] });
    box.addEventListener("pointermove", onMove);
    box.addEventListener("pointerenter", onEnter);
    document.addEventListener("visibilitychange", onVisible);
    reduce.addEventListener("change", still);
    draw();
    wake();
  };
})();
