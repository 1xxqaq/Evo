/* 设置页「收支公示」卡片里的水池（2026-12-02 用户要的：在 React Bits 上看了水波的效果，选了"水位表示结余"）。
   照那种效果的样子自己写的，没有用 React Bits 的代码（它的许可证 MIT + Commons Clause 不让改写后再发布，和 AGPL 也合不到一起）。

   - 水位 = 结余占收入的比例（<canvas data-level="0–1">，finance_data.level 算好的），最高画到卡片的 MAX_LEVEL；0 就是空池子
   - 支出比收入多（data-deficit="1"，12-02 用户要的）：没有水，卡片底部一条红色的波浪线（颜色是 --bad），
     平静时也是弯的（DEFICIT_WAVE）；鼠标划过照样起波纹、溅起红色的小水珠
   - 打开时水从底下涨上来；水面是一排小柱子连成的弹簧（常见的一维水波：每根被拉回原位，再带动左右两根），
     鼠标在卡片上划过时按移动的快慢压一下那里的水面，波纹往两边散开、慢慢平静；刚打开、鼠标移进来时水面轻轻晃几下；
     划得快时溅起几颗小水珠，落回水面再荡一下（12-02 用户说"水花还不够大"，加大了波纹、加了水珠）
   - 原则 2（轻量）：水面平静了就停下，不再每帧画（CPU 回到 0）；页面看不见（最小化、切到别的页）时也停
   - Windows 里关了"动画效果"（prefers-reduced-motion）：直接画静止的水面，鼠标划过不起波纹
   - 颜色读 CSS 变量 --water-rgb、--water-top、--water-bottom、--water-line（style.css，深浅两套；浅色的很淡，
     字压在水上对比度照样够），换主题时重画
   用法：evoFinanceWater(canvas)。卡片被换掉（重新读取）以后对新的 canvas 再调一次，旧的自己停下 */
(function () {
  "use strict";
  var GAP = 4;               // 每根小柱子多宽（像素）
  var TENSION = 0.025;       // 拉回原位的力
  var DAMP = 0.022;          // 阻力：越大平静得越快
  var SPREAD = 0.22;         // 带动左右两根的力
  var PUSH = 0.4;            // 鼠标划过时压水面的力（乘移动的像素数）；12-02 用户说"水花还不够大"，从 0.18 调上来
  var PUSH_MAX = 16;
  var PUSH_WIDTH = 3;        // 一次压几根（左右各几根，越远越轻）
  var DROP_SPEED = 10;       // 鼠标一帧移动超过这么多像素，溅起小水珠
  var DROPS_MAX = 40;
  var GRAVITY = 0.2;         // 水珠往下掉的加速度（像素 / 帧²）
  var MAX_LEVEL = 0.86;      // 水满时（结余 = 收入）水面在卡片高度的这个位置
  var RISE_MS = 1400;        // 打开时涨水多久
  var SWAY = 2.4;            // 轻轻晃的幅度（像素），每帧乘 SWAY_DECAY 慢慢停下
  var SWAY_DECAY = 0.988;
  var STILL = 0.04;          // 都小于这个就算平静了
  var DEFICIT_PX = 7;        // 亏了：红色波浪线离卡片底边多少像素
  var DEFICIT_WAVE = 2.5;    // 亏了：红色波浪线平静时的起伏（像素），停下以后照样是弯的
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)");

  function colors() {
    var s = getComputedStyle(document.documentElement);
    function num(name, fallback) { var v = parseFloat(s.getPropertyValue(name)); return isNaN(v) ? fallback : v; }
    return { rgb: s.getPropertyValue("--water-rgb").trim() || "76, 154, 255",
             top: num("--water-top", 0.16), bottom: num("--water-bottom", 0.26), line: num("--water-line", 0.7),
             bad: s.getPropertyValue("--bad").trim() || "#FF8A8A" };
  }

  window.evoFinanceWater = function (canvas) {
    if (!canvas || !canvas.getContext) return;
    var box = canvas.parentElement;
    var ctx = canvas.getContext("2d");
    var deficit = canvas.dataset.deficit === "1";
    // level：正常时是水位（0–1）；亏了时是红线从底边下面升上来的进度（0–1）
    var target = deficit ? 1 : Math.min(Math.max(parseFloat(canvas.dataset.level) || 0, 0), 1);
    var level = reduce.matches ? target : 0;
    var started = performance.now();
    var width = 0, height = 0, h = [], v = [], drops = [];  // drops：溅起来的小水珠 {x, y, vx, vy, r}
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

    function base() {  // 平静时水面（亏了时是红线）离卡片顶多少像素
      return deficit ? height + 4 - level * (DEFICIT_PX + 4) : height - level * height * MAX_LEVEL;
    }

    function surface(i, back) {  // 第 i 根柱子的水面高度（离卡片顶多少像素）
      var x = i * GAP, wave = back
        ? sway * 0.8 * Math.sin(x * 0.045 - phase * 1.2 + 1.7)
        : sway * (0.65 * Math.sin(x * 0.03 + phase) + 0.35 * Math.sin(x * 0.075 - phase * 1.4));
      if (deficit && !back) wave += DEFICIT_WAVE * Math.sin(x * 0.11 + phase * 0.5);  // 红线一直是弯的
      var y = base() + (back ? h[i] * 0.5 : h[i]) + wave;
      return Math.min(Math.max(y, 2), height);  // 浪再大也不出卡片
    }

    function column(x) { return Math.min(Math.max(Math.round(x / GAP), 0), h.length - 1); }

    function trace(back) {  // 一层水的轮廓（不另起路径，可以接在别的路径后面）
      ctx.moveTo(0, height);
      for (var i = 0; i < h.length; i++) ctx.lineTo(Math.min(i * GAP, width), surface(i, back));
      ctx.lineTo(width, height);
      ctx.closePath();
    }

    function draw() {
      ctx.clearRect(0, 0, width, height);
      if (level <= 0.001 || !width) return;
      if (!deficit) fillWater();
      ctx.beginPath();  // 水面一道亮线；亏了时只有这一道红线
      for (var i = 0; i < h.length; i++) ctx[i ? "lineTo" : "moveTo"](Math.min(i * GAP, width), surface(i, false));
      ctx.strokeStyle = deficit ? paint.bad : "rgba(" + paint.rgb + "," + paint.line + ")";
      ctx.lineWidth = deficit ? 2 : 1.5;
      ctx.stroke();
      if (drops.length) {  // 溅起来的小水珠
        ctx.fillStyle = deficit ? paint.bad : "rgba(" + paint.rgb + "," + Math.min(1, paint.line + 0.15) + ")";
        drops.forEach(function (d) { ctx.beginPath(); ctx.arc(d.x, d.y, d.r, 0, Math.PI * 2); ctx.fill(); });
      }
    }

    function fillWater() {
      var top = base();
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
    }

    function fly() {  // 水珠往上飞、掉下来；落回水面时在那里再荡一下
      drops = drops.filter(function (d) {
        d.vy += GRAVITY;
        d.x += d.vx;
        d.y += d.vy;
        if (d.x < -4 || d.x > width + 4) return false;
        if (d.vy > 0 && d.y >= surface(column(d.x), false)) {
          v[column(d.x)] += d.r * 1.1;
          return false;
        }
        return true;
      });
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
      fly();
      var moving = step();
      if (t >= 1 && sway < STILL && moving < STILL && !drops.length) {  // 平静了：画最后一帧，停下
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
      if (reduce.matches) { level = target; sway = 0; drops = []; for (var i = 0; i < h.length; i++) h[i] = v[i] = 0; }
      draw();
    }

    function onMove(e) {
      if (reduce.matches || level <= 0.001) return;
      var rect = canvas.getBoundingClientRect();
      var x = e.clientX - rect.left, y = e.clientY - rect.top;
      if (y < base() - 40) return;  // 离水面太远（在水面上方 40 像素以外）不起波纹
      if (x < 0 || x > width) return;
      var i = column(x), speed = Math.hypot(e.movementX || 0, e.movementY || 0);
      var push = Math.min(speed * PUSH, PUSH_MAX);
      for (var k = -PUSH_WIDTH; k <= PUSH_WIDTH; k++) {  // 压一小段，越往两边越轻
        if (i + k >= 0 && i + k < h.length) v[i + k] += push * (1 - Math.abs(k) / (PUSH_WIDTH + 1));
      }
      if (speed > DROP_SPEED) {  // 划得快：溅起几颗小水珠，越快越多、飞得越高
        var count = 1 + (speed > 25 ? 1 : 0) + (speed > 45 ? 1 : 0);
        for (var n = 0; n < count && drops.length < DROPS_MAX; n++) {
          drops.push({ x: x, y: surface(i, false) - 1, r: 1.2 + Math.random() * 1.4,
                       vx: (e.movementX || 0) * 0.05 + (Math.random() - 0.5) * 1.6,
                       vy: -(1.8 + Math.min(speed, 60) * 0.06 + Math.random() * 1.4) });
        }
      }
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
