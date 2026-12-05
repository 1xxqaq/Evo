// 「组队」页的脚本（squad.html；接口见 code/panel_squad.py，规则见 docs/组队大厅.md）。
// 服务器回来的字（昵称）一律用 textContent 放；只有自己写死的图标用 innerHTML。页面开着时每 15 秒刷新一次（窗口在后台时不刷）。
(function () {
  "use strict";
  var CFG = JSON.parse(document.getElementById("sq-config").textContent);
  var TOKEN = CFG.token;
  var REFRESH_MS = 15000;
  var MIN = 60000;
  var KEY = "evo-squad";  // localStorage：上次看的标签、筛选
  var PIGEON = '<svg class="sq-pigeon" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M3 15.5c2.2-4.6 6.3-7 10.6-7l2.7-3c1.7 0 3.2 1.1 3.2 2.6l2 .7-2.1.9c-.3 4.7-3.6 8.8-8.9 8.8H7.2L3.6 21l.9-4.4z"></path></svg>';
  var COLOR_NAMES = CFG.colors;  // ["没来", "白", "蓝", "紫", "金", "红"]

  var st = { tab: "ranked", data: null, raw: "", cal: null, calRaw: "", timer: null, loading: false, failed: null, updated: 0 };
  var filters = { server: "", rank: "", when: "", open: false, mode: "" };
  try {
    var saved = JSON.parse(localStorage.getItem(KEY) || "{}");
    if (saved && typeof saved === "object") {
      if (["ranked", "other", "cal"].indexOf(saved.tab) >= 0) st.tab = saved.tab;
      ["server", "rank", "when", "mode"].forEach(function (k) { if (typeof saved[k] === "string") filters[k] = saved[k]; });
      filters.open = saved.open === true;
    }
  } catch (e) {}

  function $(id) { return document.getElementById(id); }
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = text;
    return n;
  }
  function remember() {
    try { localStorage.setItem(KEY, JSON.stringify({ tab: st.tab, server: filters.server, rank: filters.rank, when: filters.when, open: filters.open, mode: filters.mode })); } catch (e) {}
  }
  function urlFor(name, a, b) {
    var u = CFG.urls[name];
    if (b !== undefined) return u.replace(/\/0\/0$/, "/" + a + "/" + b);
    return u.replace(/\/0$/, "/" + a);
  }
  function post(url, fields) {
    var body = new FormData();
    body.append("token", TOKEN);
    Object.keys(fields || {}).forEach(function (k) { body.append(k, fields[k]); });
    return fetch(url, { method: "POST", body: body }).then(function (r) {
      return r.json().catch(function () { return { ok: false, error: "Evo 没看懂这个请求（" + r.status + "），刷新页面再试" }; });
    }, function () { return { ok: false, error: "连不上 Evo 自己（窗口可能刚重启），刷新页面再试" }; });
  }
  function getJSON(url) {
    return fetch(url).then(function (r) {
      return r.json().catch(function () { return { ok: false, error: "Evo 没看懂这个请求（" + r.status + "），刷新页面再试" }; });
    }, function () { return { ok: false, error: "连不上 Evo 自己（窗口可能刚重启），刷新页面再试" }; });
  }

  // 提示浮在窗口下面：挪到 body 下（.page 是 container，会变成 position: fixed 的参照物，提示就跑到页面最下面去了）
  document.body.appendChild($("sq-msg"));
  var msgTimer = null;
  function say(text, kind) {
    var box = $("sq-msg");
    $("sq-msg-text").textContent = text;
    box.classList.toggle("bad", kind === "bad");
    box.classList.toggle("good", kind === "good");
    box.hidden = false;
    clearTimeout(msgTimer);
    msgTimer = setTimeout(function () { box.hidden = true; }, kind === "bad" ? 9000 : 6000);
  }

  // ---------- 说法 ----------
  var WEEK = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"];
  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function dayStart(d) { return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime(); }
  function dayName(ms, now) {
    var diff = Math.round((dayStart(new Date(ms)) - dayStart(new Date(now))) / 86400000);
    var d = new Date(ms);
    return ({ 0: "今天", 1: "明天", 2: "后天" })[diff] || ((d.getMonth() + 1) + "月" + d.getDate() + "日");
  }
  function clock(ms) { var d = new Date(ms); return pad(d.getHours()) + ":" + pad(d.getMinutes()); }
  function whenText(start, now) { return start === null || start === undefined ? "现在就打" : dayName(start, now) + " " + clock(start); }
  function minutesText(ms) {
    var m = Math.max(0, Math.round(ms / MIN));
    if (m < 60) return m + " 分钟";
    var h = Math.floor(m / 60);
    return h + " 小时" + (m % 60 ? " " + (m % 60) + " 分钟" : "");
  }
  function modeLabel(mode) { return (CFG.modes[mode] || { label: "组队" }).label; }
  function carText(car, now) {
    if (!car) return "你的车";
    var when = car.start === null || car.start === undefined ? "现在就打的" : whenText(car.start, now) + " 的";
    return when + modeLabel(car.mode) + "车（" + serversText(car) + "）";
  }
  function serversText(car) {  // 车选的服务器（可以多选，2026-12-05）："港服、新加坡服"
    return (car.servers || []).map(function (k) { return CFG.servers[k] || k; }).join("、");
  }
  function onServer(car, key) { return !key || (car.servers || []).indexOf(key) >= 0; }
  function rankText(rank) {
    if (!rank || typeof rank.tier !== "number") return null;
    return CFG.tiers[rank.tier] + (rank.division ? " " + rank.division : "");
  }
  function rangeText(r) {
    if (!r) return null;
    if (r[0] === 0 && r[1] === CFG.tiers.length - 1) return "段位不限";
    return r[0] === r[1] ? CFG.tiers[r[0]] : CFG.tiers[r[0]] + "–" + CFG.tiers[r[1]];
  }
  function memberName(m) { return m.name || (m.anon ? "匿名玩家" : "Evo 玩家"); }

  // ---------- 一个人的卡片 ----------
  function seatNode(m, opts) {
    opts = opts || {};
    var li = el(opts.tag || "li", "sq-seat");
    var top = el("div", "sq-seat-top");
    var name = el("span", "sq-name" + (m.anon ? " anon" : ""), memberName(m));
    name.title = memberName(m);
    top.appendChild(name);
    if (m.owner) top.appendChild(el("span", "sq-tag owner", "车主"));
    if (m.you) top.appendChild(el("span", "sq-tag you", "你"));
    if (opts.kick && !m.you) {
      var kick = el("button", "btn-text", "请下车");
      kick.type = "button";
      kick.setAttribute("aria-label", "把 " + memberName(m) + " 请下车");
      kick.addEventListener("click", function () { opts.kick(m); });
      top.appendChild(kick);
    }
    li.appendChild(top);

    var card = m.card;
    if (card) {
      var stats = el("div", "sq-stats");
      var rt = rankText(card.rank);
      if (rt) {
        var rank = el("span", "sq-rank");
        var icon = CFG.rank_icons[card.rank.tier];
        if (icon) { var img = el("img"); img.src = icon; img.alt = ""; rank.appendChild(img); }
        rank.appendChild(document.createTextNode(rt));
        stats.appendChild(rank);
      }
      if (card.kd !== null && card.kd !== undefined) stats.appendChild(el("span", "", "KD " + card.kd.toFixed(2)));
      if (card.dmg !== null && card.dmg !== undefined) stats.appendChild(el("span", "", "场伤 " + card.dmg));
      var games = el("span", "muted", card.games ? "Evo 记录的 " + card.games + " 局" : "本赛季还没有排位记录");
      stats.appendChild(games);
      li.appendChild(stats);
      if (card.legends && card.legends.length) {
        var row = el("div", "sq-legends");
        card.legends.forEach(function (id) {
          var info = CFG.legends[id] || { name: id };
          var dot = el("span", "sq-legend");
          dot.title = info.name;
          dot.setAttribute("role", "img");
          dot.setAttribute("aria-label", info.name);
          if (info.icon) {  // 单色图标，颜色跟着文字（同 style.css 的 .legend-icon），深浅主题都看得清
            var im = el("span", "legend-icon");
            im.style.setProperty("--icon", "url('" + CFG.legend_base + id + ".svg')");
            dot.appendChild(im);
          } else dot.textContent = info.name.slice(0, 1);
          row.appendChild(dot);
        });
        li.appendChild(row);
      }
    } else if (!m.anon && opts.noCardText !== false) {
      li.appendChild(el("div", "sq-stats muted", "没有展示数据"));
    }

    if ((m.positions && m.positions.length) || (m.identities && m.identities.length)) {
      var roles = el("div", "sq-roles");
      (m.positions || []).forEach(function (p) { roles.appendChild(el("span", "sq-role", CFG.positions[p] || p)); });
      (m.identities || []).forEach(function (i) { roles.appendChild(el("span", "sq-role id", CFG.identities[i] || i)); });
      li.appendChild(roles);
    }

    if (!m.anon) {
      var rep = el("div", "sq-rep");
      if (m.rating) {
        var r = el("span", "sq-rep-item");
        r.appendChild(el("span", "sq-dot c" + m.rating.color));
        r.appendChild(document.createTextNode("评分 " + COLOR_NAMES[m.rating.color] + "（" + m.rating.n + " 次）"));
        r.title = "队友给的平均颜色：" + m.rating.avg.toFixed(1) + "（1 白 … 5 红）";
        rep.appendChild(r);
      } else {
        rep.appendChild(el("span", "sq-rep-item", "评分：不到 " + CFG.show_min + " 次"));
      }
      var p = el("span", "sq-rep-item");
      p.innerHTML = PIGEON;
      p.appendChild(document.createTextNode(m.pigeon ? "鸽子率 " + Math.round(m.pigeon.rate * 100) + "%" : "鸽子率：参加不到 " + CFG.show_min + " 次"));
      if (m.pigeon) p.title = "鸽了 " + m.pigeon.pigeons + " 次 / 参加过 " + m.pigeon.cars + " 辆车";
      rep.appendChild(p);
      li.appendChild(rep);
    }

    if (m.oopz) {
      var oz = el("div", "sq-oopz");
      oz.appendChild(el("span", "muted", "Oopz"));
      oz.appendChild(el("span", "num", m.oopz));
      var copy = el("button", "sq-copy", "复制");
      copy.type = "button";
      copy.setAttribute("aria-label", "复制 " + memberName(m) + " 的 Oopz ID");
      copy.addEventListener("click", function () { copyText(m.oopz, copy); });
      oz.appendChild(copy);
      li.appendChild(oz);
    }
    return li;
  }

  function copyText(text, button) {
    function done(ok) {
      var old = "复制";
      button.textContent = ok ? "已复制" : "复制不了，手动选中";
      setTimeout(function () { button.textContent = old; }, 2000);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () { done(true); }, function () { done(fallbackCopy(text)); });
    } else done(fallbackCopy(text));
  }
  function fallbackCopy(text) {
    var t = el("textarea");
    t.value = text;
    t.style.position = "fixed"; t.style.opacity = "0";
    document.body.appendChild(t);
    t.select();
    var ok = false;
    try { ok = document.execCommand("copy"); } catch (e) {}
    t.remove();
    return ok;
  }

  // ---------- 一辆车 ----------
  function findMine(id) {
    var d = st.data;
    return d && d.mine.cars.filter(function (c) { return c.id === id; })[0];
  }
  function myPending(id) {
    var d = st.data;
    return d && d.mine.applications.filter(function (a) { return a.car === id && a.state === "pending"; })[0];
  }

  function carHead(car, now) {
    var head = el("div", "sq-car-head");
    head.appendChild(el("span", "sq-mode" + (car.mode === "ranked" ? " ranked" : ""), modeLabel(car.mode)));
    var when = el("span", "sq-when" + (car.start === null ? " now" : ""), whenText(car.start, now));
    head.appendChild(when);
    var meta = el("span", "sq-meta");
    meta.appendChild(el("span", "", serversText(car)));
    meta.appendChild(el("span", "", car.join === "apply" ? "申请制" : "自由加入"));
    if (car.mode === "ranked") {
      var rr = rangeText(car.rank);
      if (rr) meta.appendChild(el("span", "", rr));
      if (car.need && car.need.length) meta.appendChild(el("span", "", "缺" + car.need.map(function (p) { return CFG.positions[p]; }).join("、")));
    }
    meta.appendChild(el("span", "num", car.count + "/" + car.size));
    if (car.start === null && car.created && car.state === "open") meta.appendChild(el("span", "", "挂了 " + minutesText(now - car.created)));
    head.appendChild(meta);
    return head;
  }

  function seatsNode(car, opts) {
    var ul = el("ul", "sq-seats");
    var bySlot = {};
    car.members.forEach(function (m) { bySlot[m.slot] = m; });
    for (var i = 1; i <= car.size; i++) {
      if (bySlot[i]) ul.appendChild(seatNode(bySlot[i], opts));
      else ul.appendChild(el("li", "sq-seat empty", "空位"));
    }
    return ul;
  }

  // 列表里的一辆车（opts.inDialog：日历的详情里）
  function listCarNode(car, now) {
    var li = el("li", "card sq-car");
    var head = carHead(car, now);
    var act = el("div", "sq-car-act");
    var mine = findMine(car.id);
    var pending = myPending(car.id);
    if (mine) {
      li.classList.add("is-mine");
      act.appendChild(el("span", "sq-status good", mine.you_own ? "你建的车" : "你在车上"));
    } else if (pending) {
      act.appendChild(el("span", "sq-status warn", "已申请，等车主处理"));
      act.appendChild(actionButton("撤回申请", "btn", function (b) { withdraw(pending.id, b); }));
    } else if (car.count >= car.size) {
      act.appendChild(el("span", "sq-status", "满了"));
    } else {
      var label = car.join === "apply" ? "申请上车" : "上车";
      var go = actionButton(label, "btn btn-primary", function () { openJoin(car); });
      go.setAttribute("aria-haspopup", "dialog");
      act.appendChild(go);
    }
    head.appendChild(act);
    li.appendChild(head);
    li.appendChild(seatsNode(car, {}));
    return li;
  }

  function actionButton(label, cls, fn) {
    var b = el("button", cls, label);
    b.type = "button";
    b.addEventListener("click", function () { fn(b); });
    return b;
  }

  function busy(button, on) {
    if (!button) return;
    button.disabled = on;
    button.setAttribute("aria-busy", on ? "true" : "false");
  }

  // 我的车（带 Oopz ID、申请、踢人、下车）
  function mineCarNode(car, now) {
    var li = el("li", "card sq-car is-mine");
    var head = carHead(car, now);
    var act = el("div", "sq-car-act");
    var others = car.count - 1;
    var leaveLabel = car.you_own ? (others > 0 ? "解散这辆车" : "取消这辆车") : "下车";
    act.appendChild(actionButton(leaveLabel, "btn btn-danger", function (b) { askLeave(car, b); }));
    head.appendChild(act);
    li.appendChild(head);

    var missing = car.size - car.count;
    var lines = [];
    if (car.start === null) {
      lines.push(missing > 0 ? "还差 " + missing + " 个人，人一齐就发车。" : "人齐了，马上发车。");
      if (car.you_own) lines.push("你的 Evo 关了 5 分钟会自动取消；挂满 1 小时也会取消（还剩 " + minutesText(car.created + 60 * MIN - now) + "）。");
    } else {
      lines.push((missing > 0 ? "还差 " + missing + " 个人。" : "人齐了。") + "到 " + whenText(car.start, now) + "、人齐就发车；到点人不齐会自动取消，开打前 15 分钟提醒一次。");
    }
    lines.push("发车以后去 Oopz 找队友：下面有大家的 Oopz ID。");
    if (car.leave_pigeon) lines.push(car.you_own ? "现在解散会得到一只鸽子（离开打不到 2 小时）。" : "现在下车会得到一只鸽子（离开打不到 15 分钟）。");
    var note = el("p", "sq-note" + (car.leave_pigeon ? " warn" : ""), lines.join(""));
    li.appendChild(note);

    if (car.you_own && car.applications && car.applications.length) {
      var box = el("div", "sq-apps");
      box.appendChild(el("h3", "", car.applications.length + " 个人申请上车（" + CFG.apply_minutes + " 分钟没处理会作废）"));
      car.applications.forEach(function (a) {
        var row = el("div", "sq-app");
        var seat = seatNode({ anon: a.anon, name: a.name, card: a.card, positions: a.positions, identities: a.identities, rating: a.rating, pigeon: a.pigeon }, { tag: "div" });
        var left = el("span", "muted", "还剩 " + minutesText(a.expires - now));
        seat.querySelector(".sq-seat-top").appendChild(left);
        left.style.marginLeft = "auto";
        row.appendChild(seat);
        var btns = el("div", "sq-app-act");
        btns.appendChild(actionButton("同意", "btn btn-primary", function (b) { decide(car, a, true, b); }));
        btns.appendChild(actionButton("拒绝", "btn", function (b) { decide(car, a, false, b); }));
        row.appendChild(btns);
        box.appendChild(row);
      });
      li.appendChild(box);
    }
    li.appendChild(seatsNode(car, { kick: car.you_own ? function (m) { askKick(car, m); } : null }));
    return li;
  }

  // 刚发车的车（6 小时内）：带大家的 Oopz ID，去 Oopz 找人
  function departedNode(car, now) {
    var li = el("li", "card sq-car is-mine");
    var head = carHead(car, now);
    var act = el("div", "sq-car-act");
    act.appendChild(el("span", "sq-status good", "已发车 · " + clock(car.ended)));
    head.appendChild(act);
    li.appendChild(head);
    li.appendChild(el("p", "sq-note", "发车了！去 Oopz 找队友：下面是大家的 Oopz ID（发车 6 小时内都在这里）。"));
    li.appendChild(seatsNode(car, {}));
    return li;
  }

  function pendingAppNode(a, now) {
    var li = el("li", "card sq-car");
    var car = a.detail;
    if (car) {
      var head = carHead(car, now);
      var act = el("div", "sq-car-act");
      act.appendChild(actionButton("撤回申请", "btn", function (b) { withdraw(a.id, b); }));
      head.appendChild(act);
      li.appendChild(head);
    }
    li.appendChild(el("p", "sq-note warn", "已申请，等车主处理：还剩 " + minutesText(a.expires - now) + "，" + CFG.apply_minutes + " 分钟没处理会作废。上了车才看得到大家的 Oopz ID。"));
    if (car) li.appendChild(seatsNode(car, {}));
    return li;
  }

  // ---------- 评分 ----------
  function rateNode(car, now) {
    var li = el("li", "card sq-car");
    var head = el("div", "sq-car-head");
    head.appendChild(el("span", "sq-mode" + (car.mode === "ranked" ? " ranked" : ""), modeLabel(car.mode)));
    head.appendChild(el("span", "sq-when", carText(car, now)));
    head.appendChild(el("span", "sq-meta", (car.rated_all ? "评完了，" : "") + "评分截止还有 " + minutesText(car.until - now)));
    var act = el("div", "sq-car-act");
    if (!car.rated_all) act.appendChild(actionButton("不评了", "btn", function (b) { skipRate(car, b); }));
    head.appendChild(act);
    li.appendChild(head);
    var box = el("div", "");
    car.members.forEach(function (m) {
      if (m.you || !(String(m.slot) in car.ratings)) return;
      var row = el("div", "sq-rate-mate");
      row.appendChild(el("span", "sq-rate-who", memberName(m)));
      var group = el("div", "sq-rate-btns");
      group.setAttribute("role", "group");
      group.setAttribute("aria-label", "给 " + memberName(m) + " 评分");
      var current = car.ratings[String(m.slot)];
      [1, 2, 3, 4, 5, 0].forEach(function (v) {
        var b = el("button", "sq-rate-btn" + (v === 0 ? " none" : ""));
        b.type = "button";
        if (v > 0) b.appendChild(el("span", "sq-dot c" + v));
        b.appendChild(document.createTextNode(COLOR_NAMES[v]));
        b.setAttribute("aria-pressed", current === v ? "true" : "false");
        b.addEventListener("click", function () { rate(car, m, v, b); });
        group.appendChild(b);
      });
      row.appendChild(group);
      box.appendChild(row);
    });
    li.appendChild(box);
    return li;
  }

  // ---------- 画 ----------
  function render() {
    var d = st.data;
    var now = d ? d.now : Date.now();
    // 身份
    if (d && d.me) {
      var who = $("sq-who");
      who.textContent = "";
      who.classList.remove("warn");
      if (d.me.banned) {
        who.classList.add("warn");
        who.appendChild(el("span", "", "你暂时不能使用组队大厅（建车、上车、申请）。"));
      } else if (d.me.signed) {
        if (d.me.name) {
          var s = el("span", "", "你以 ");
          s.appendChild(el("strong", "", d.me.name));
          s.appendChild(document.createTextNode(" 的身份组队"));
          who.appendChild(s);
          if (d.me.rating) who.appendChild(el("span", "", "评分 " + COLOR_NAMES[d.me.rating.color] + "（" + d.me.rating.n + " 次）"));
          if (d.me.pigeon) who.appendChild(el("span", "", "鸽子率 " + Math.round(d.me.pigeon.rate * 100) + "%"));
        } else {
          who.classList.add("warn");
          who.appendChild(el("span", "", (CFG.name_blocked[d.me.name_block] || "你的昵称不能公开") + "，组队大厅里显示成“Evo 玩家”。"));
          var a = el("a", "", "去账户页改个昵称");
          a.href = CFG.account_url;
          who.appendChild(a);
        }
      } else {
        who.appendChild(el("span", "", "你现在是匿名玩家"));
        var login = el("a", "", "登录 Evo 账户");
        login.href = CFG.account_url;
        who.appendChild(login);
      }
    }
    // 评分
    var rates = d ? d.mine.rate.filter(function (c) { return !c.skipped && Object.keys(c.ratings || {}).length; }) : [];
    $("sq-rate").hidden = !rates.length;
    var rl = $("sq-rate-list");
    rl.textContent = "";
    rates.forEach(function (c) { rl.appendChild(rateNode(c, now)); });
    if (d && !st.jumped) {  // 从总览页的评分卡片点"去评分"来的（/squad#sq-rate）：第一次读到数据时滚到评分区
      st.jumped = true;
      if (location.hash === "#sq-rate" && rates.length) {
        $("sq-rate").scrollIntoView({ block: "start" });
        $("h-sq-rate").focus({ preventScroll: true });
      }
    }
    // 我的车
    var mineCars = d ? d.mine.cars : [];
    var gone = d ? d.mine.departed : [];
    var pend = d ? d.mine.applications.filter(function (a) { return a.state === "pending"; }) : [];
    $("sq-mine").hidden = !(mineCars.length || pend.length || gone.length);
    var ml = $("sq-mine-list");
    ml.textContent = "";
    gone.forEach(function (c) { ml.appendChild(departedNode(c, now)); });
    mineCars.forEach(function (c) { ml.appendChild(mineCarNode(c, now)); });
    pend.forEach(function (a) { ml.appendChild(pendingAppNode(a, now)); });
    renderList();
  }

  function passes(car, now) {
    if (st.tab === "ranked" && car.mode !== "ranked") return false;
    if (st.tab === "other" && car.mode === "ranked") return false;
    if (!onServer(car, filters.server)) return false;  // 选了几个服务器的车，筛其中哪一个都看得到
    if (st.tab === "other" && filters.mode && car.mode !== filters.mode) return false;
    if (st.tab === "ranked" && filters.rank !== "" && car.rank) {
      var t = Number(filters.rank);
      if (t < car.rank[0] || t > car.rank[1]) return false;
    }
    if (filters.when === "now" && car.start !== null) return false;
    if (filters.when === "later" && car.start === null) return false;
    if (filters.open && (car.count >= car.size || findMine(car.id) || myPending(car.id))) return false;
    return true;
  }

  function renderList() {
    var list = $("sq-list");
    var stateBox = $("sq-state");
    var cal = st.tab === "cal";
    $("sq-cal").hidden = !cal;
    $("sq-f-rank").hidden = st.tab !== "ranked";
    $("sq-mode-chips").hidden = st.tab !== "other";
    $("sq-f-when").hidden = cal;
    $("sq-f-open").parentNode.hidden = cal;
    list.hidden = cal;
    if (cal) { stateBox.hidden = true; renderCal(); return; }
    list.setAttribute("aria-labelledby", st.tab === "ranked" ? "tab-ranked" : "tab-other");
    list.setAttribute("role", "tabpanel");
    if (!st.data) {
      if (st.failed) {
        list.hidden = true;
        showState("连不上组队服务器", st.failed, "再试一次", function () { load(true); });
      }
      return;
    }
    list.setAttribute("aria-busy", "false");
    var now = st.data.now;
    var all = st.data.cars.filter(function (c) { return (st.tab === "ranked") === (c.mode === "ranked"); });
    var shown = all.filter(function (c) { return passes(c, now); });
    list.textContent = "";
    shown.forEach(function (c) { list.appendChild(listCarNode(c, now)); });
    if (!shown.length) {
      list.hidden = true;
      if (all.length) showState("筛完没有车", "换个筛选条件看看，或者自己建一辆。", "清除筛选", clearFilters);
      else showState("现在没有等人的" + (st.tab === "ranked" ? "排位" : "") + "车", "自己建一辆，等别人来上车。", "建车", function () { openCreate(); });
    } else {
      list.hidden = false;
      stateBox.hidden = true;
    }
  }

  function showState(title, text, label, fn) {
    var box = $("sq-state");
    $("sq-state-title").textContent = title;
    $("sq-state-text").textContent = text;
    var b = $("sq-state-btn");
    b.textContent = label;
    b.onclick = fn;
    box.hidden = false;
  }

  function clearFilters() {
    filters.server = ""; filters.rank = ""; filters.when = ""; filters.open = false; filters.mode = "";
    syncFilters();
    remember();
    renderList();
  }

  function syncFilters() {
    $("sq-f-server").value = filters.server;
    $("sq-f-rank").value = filters.rank;
    $("sq-f-when").value = filters.when;
    $("sq-f-open").checked = filters.open;
    document.querySelectorAll("#sq-mode-chips .sq-chip").forEach(function (b) {
      b.setAttribute("aria-pressed", b.dataset.mode === filters.mode ? "true" : "false");
    });
    document.querySelectorAll(".sq-tabs [role=tab]").forEach(function (b) {
      b.setAttribute("aria-selected", b.dataset.tab === st.tab ? "true" : "false");
      b.tabIndex = b.dataset.tab === st.tab ? 0 : -1;
    });
  }

  // ---------- 日历（今天起 7 天，一天一列） ----------
  function calRange() {
    var start = dayStart(new Date());
    return [start, start + 7 * 86400000];
  }
  function loadCal() {
    var r = calRange();
    return getJSON(CFG.urls.calendar + "?from=" + r[0] / 1000 + "&to=" + r[1] / 1000 + "&t=" + encodeURIComponent(TOKEN)).then(function (res) {
      if (!res.ok) { st.calFailed = res.error; renderCal(); return; }
      st.calFailed = null;
      var raw = JSON.stringify(res.cars);
      if (raw === st.calRaw && st.cal) return;
      st.calRaw = raw;
      st.cal = res;
      renderCal();
    });
  }
  function renderCal() {
    var grid = $("sq-cal-grid");
    grid.textContent = "";
    if (!st.cal) {
      grid.appendChild(el("p", "sq-note", st.calFailed ? "读不到日历：" + st.calFailed : "正在读取…"));
      return;
    }
    var now = st.cal.now;
    var r = calRange();
    for (var i = 0; i < 7; i++) {
      var from = r[0] + i * 86400000, to = from + 86400000;
      var dayCars = st.cal.cars.filter(function (c) { return c.start >= from && c.start < to && onServer(c, filters.server); });
      var col = el("section", "sq-cal-day" + (i === 0 ? " today" : ""));
      var d = new Date(from);
      var h = el("h3", "", i === 0 ? "今天" : i === 1 ? "明天" : WEEK[d.getDay()]);
      h.appendChild(el("span", "muted", (d.getMonth() + 1) + "/" + d.getDate() + (i < 2 ? " " + WEEK[d.getDay()] : "")));
      col.appendChild(h);
      if (!dayCars.length) col.appendChild(el("p", "sq-cal-empty", "没有车"));
      var ul = el("ul", "sq-cal-list");
      dayCars.forEach(function (c) {
        var li = el("li");
        var b = el("button", "sq-cal-item" + (c.mode === "ranked" ? " ranked" : "") + (c.count >= c.size ? " full" : ""));
        b.type = "button";
        b.appendChild(el("span", "num", clock(c.start)));
        b.appendChild(el("span", "", modeLabel(c.mode) + " · " + serversText(c)));
        b.appendChild(el("span", "muted", c.count + "/" + c.size + (c.count >= c.size ? " 满了" : "") + (findMine(c.id) ? " · 你在车上" : "")));
        b.setAttribute("aria-haspopup", "dialog");
        b.addEventListener("click", function () { openDetail(c, now); });
        li.appendChild(b);
        ul.appendChild(li);
      });
      col.appendChild(ul);
      grid.appendChild(col);
    }
  }
  function openDetail(car, now) {
    var body = $("sq-detail-body");
    body.textContent = "";
    body.appendChild(listCarNode(car, now));
    openDialog($("sq-detail"));
  }

  // ---------- 读数据 ----------
  function load(force) {
    if (st.loading) return Promise.resolve();
    st.loading = true;
    var url = CFG.urls.data + "?kind=all&t=" + encodeURIComponent(TOKEN) + (force ? "&force=1" : "");  // 排位、其他一起拿，换标签不用再问
    return getJSON(url).then(function (res) {
      st.loading = false;
      if (!res.ok) {
        st.failed = res.error || "读不到";
        $("sq-refresh").textContent = st.data ? "刷新失败：" + st.failed : "";
        if (!st.data) renderList();
        return;
      }
      st.failed = null;
      st.updated = Date.now();
      $("sq-refresh").textContent = "每 15 秒自动刷新";
      var raw = JSON.stringify([res.me, res.mine, res.cars]);
      if (raw !== st.raw) {
        st.raw = raw;
        st.data = res;
        render();
      }
      if (st.tab === "cal") return loadCal();
    });
  }
  function tick() {
    if (document.hidden) return;
    load(false);
  }

  // ---------- 动作 ----------
  function after(res, okText) {
    if (!res.ok) { say(res.error || "没成功", "bad"); return false; }
    if (okText) say(okText, "good");
    load(true);
    return true;
  }
  function withdraw(id, b) {
    busy(b, true);
    post(urlFor("withdraw", id)).then(function (res) { busy(b, false); after(res, "申请撤回了"); });
  }
  function decide(car, a, accept, b) {
    busy(b, true);
    post(urlFor("decide", car.id, a.id), { accept: accept ? 1 : 0 }).then(function (res) {
      busy(b, false);
      after(res, accept ? "同意了，" + memberName(a) + " 上车了" : "拒绝了");
    });
  }
  function rate(car, m, v, b) {
    busy(b, true);
    post(urlFor("rate", car.id), { slot: m.slot, value: v }).then(function (res) {
      busy(b, false);
      after(res, "给 " + memberName(m) + " 评了「" + COLOR_NAMES[v] + "」");
    });
  }
  function skipRate(car, b) {
    busy(b, true);
    post(urlFor("skip", car.id)).then(function (res) { busy(b, false); after(res, "这辆车不评了"); });
  }

  var pendingConfirm = null;
  function confirmAsk(title, text, goLabel, fn) {
    $("h-sq-confirm").textContent = title;
    $("sq-confirm-text").textContent = text;
    $("sq-confirm-go").textContent = goLabel;
    pendingConfirm = fn;
    openDialog($("sq-confirm"));
  }
  $("sq-confirm-go").addEventListener("click", function () {
    var fn = pendingConfirm;
    pendingConfirm = null;
    $("sq-confirm").close();
    if (fn) fn();
  });

  function askLeave(car, b) {
    var others = car.count - 1;
    var title, text, go;
    if (car.leave_pigeon) {
      title = "会得到一只鸽子";
      text = "现在解散或退出会得到一只鸽子，确定吗？" + (car.you_own ? "车上的人都会收到通知。" : "");
      go = car.you_own ? "确定解散" : "确定下车";
    } else if (car.you_own && others > 0) {
      title = "解散这辆车？"; text = "车上的人都会收到通知。"; go = "解散";
    } else if (car.you_own) {
      title = "取消这辆车？"; text = "车上只有你一个人，取消了不算鸽子。"; go = "取消这辆车";
    } else {
      title = "下车？"; text = car.start === null ? "现在就打的车，下车不算鸽子。" : "离开打还有 " + minutesText(car.start - st.data.now) + "，现在下车不算鸽子。"; go = "下车";
    }
    confirmAsk(title, text, go, function () {
      busy(b, true);
      post(urlFor("leave", car.id)).then(function (res) {
        busy(b, false);
        if (!res.ok) { say(res.error || "没成功", "bad"); return; }
        say((res.dissolved ? "车取消了" : "下车了") + (res.pigeon ? "，得了一只鸽子" : ""), res.pigeon ? "bad" : "good");
        load(true);
      });
    });
  }
  function askKick(car, m) {
    confirmAsk("把 " + memberName(m) + " 请下车？", "对方会收到通知，之后不能再上这辆车。被请下车不算鸽子。", "请下车", function () {
      post(urlFor("kick", car.id), { slot: m.slot }).then(function (res) { after(res, "请 " + memberName(m) + " 下车了"); });
    });
  }

  // ---------- 弹窗 ----------
  var lastFocus = null;
  function openDialog(d) {
    lastFocus = document.activeElement;
    if (!d.open) d.showModal();
    var h = d.querySelector("h2");
    if (h) h.focus();
  }
  document.querySelectorAll("dialog").forEach(function (d) {
    d.addEventListener("close", function () { if (lastFocus && document.body.contains(lastFocus)) lastFocus.focus(); });
    d.addEventListener("click", function (e) { if (e.target === d) d.close(); });  // 点弹窗外面关掉
    d.querySelectorAll("[data-close]").forEach(function (b) { b.addEventListener("click", function () { d.close(); }); });
  });

  function formError(form, text) {
    var p = form.querySelector("[data-error]");
    p.textContent = text || "";
    p.hidden = !text;
  }

  // "我这一份"（建车、上车两个弹窗共用）
  function fillSeat(form, mode) {
    var p = CFG.prefs;
    formError(form, "");
    form.querySelectorAll(".sq-ranked-only").forEach(function (n) { n.hidden = mode !== "ranked"; });
    form.oopz.value = p.oopz || "";
    form.querySelectorAll("input[name=positions]").forEach(function (c) { c.checked = p.positions.indexOf(Number(c.value)) >= 0; });
    form.querySelectorAll("input[name=identities]").forEach(function (c) { c.checked = p.identities.indexOf(c.value) >= 0; });
    if (form.show) form.show.checked = p.show;
    if (form.account && p.account !== null) form.account.value = String(p.account);
    if (form.mail) form.mail.checked = p.mail;
    checkOopz(form, false);
    preview(form);
  }
  function seatFrom(form) {
    var accountId = form.account ? Number(form.account.value) : (CFG.accounts[0] ? CFG.accounts[0].id : null);
    return {
      oopz: form.oopz.value.trim(),
      positions: [].slice.call(form.querySelectorAll("input[name=positions]:checked")).map(function (c) { return Number(c.value); }),
      identities: [].slice.call(form.querySelectorAll("input[name=identities]:checked")).map(function (c) { return c.value; }),
      show: form.show ? form.show.checked : false,
      account: accountId,
      mail: form.mail ? form.mail.checked : false
    };
  }
  function checkOopz(form, loud) {
    var v = form.oopz.value.trim();
    var ok = /^\d{5,12}$/.test(v);
    var help = form.querySelector("[data-oopz-help]");
    var bad = loud && !ok;
    form.oopz.classList.toggle("bad", bad);
    form.oopz.setAttribute("aria-invalid", bad ? "true" : "false");
    help.classList.toggle("bad", bad);
    help.textContent = bad
      ? (v ? "Oopz ID 只能是 5–12 位数字" : "要填 Oopz ID：大家靠它在 Oopz 里找到你")
      : "只有同车的人看得到";
    return ok;
  }
  function preview(form) {
    var box = form.querySelector("[data-preview]");
    if (!box) return;
    var show = form.show && form.show.checked;
    var row = form.querySelector("[data-account-row]");
    if (row) row.hidden = !show;
    box.hidden = !show;
    box.textContent = "";
    if (!show) return;
    var seat = seatFrom(form);
    var acct = CFG.accounts.filter(function (a) { return a.id === seat.account; })[0] || CFG.accounts[0];
    box.appendChild(el("p", "sq-help", "别人看到的你"));
    var card = acct ? acct.card : null;
    box.appendChild(seatNode({ name: (st.data && st.data.me && st.data.me.name) || null, anon: false, you: true, card: card }, { tag: "div", noCardText: true }));
    if (!card || !card.games) box.appendChild(el("p", "sq-help", "本赛季还没有 Evo 记录的排位局：卡片上只有段位"));
  }
  [$("sq-create-form"), $("sq-join-form")].forEach(function (form) {
    form.oopz.addEventListener("input", function () {
      var clean = form.oopz.value.replace(/\D/g, "");
      if (clean !== form.oopz.value) form.oopz.value = clean;
      if (form.oopz.classList.contains("bad")) checkOopz(form, true);
    });
    form.oopz.addEventListener("blur", function () { if (form.oopz.value) checkOopz(form, true); });
    if (form.show) form.show.addEventListener("change", function () { preview(form); });
    if (form.account) form.account.addEventListener("change", function () { preview(form); });
  });

  // 建车
  var createForm = $("sq-create-form");
  function slotOptions() {
    var now = Date.now();
    var daySel = createForm.day;
    var keep = daySel.value;
    daySel.textContent = "";
    var today = dayStart(new Date());
    for (var i = 0; i < CFG.max_days; i++) {
      var from = today + i * 86400000;
      var last = from + 86400000 - CFG.slot_minutes * MIN;
      if (last <= now) continue;
      var d = new Date(from);
      var o = el("option", "", (i === 0 ? "今天" : i === 1 ? "明天" : i === 2 ? "后天" : (d.getMonth() + 1) + "月" + d.getDate() + "日") + " " + WEEK[d.getDay()]);
      o.value = String(from);
      daySel.appendChild(o);
    }
    if (keep && daySel.querySelector("option[value='" + keep + "']")) daySel.value = keep;
    timeOptions();
  }
  function timeOptions() {
    var now = Date.now();
    var from = Number(createForm.day.value);
    var sel = createForm.time;
    var keep = sel.value ? Number(sel.value) - Number(sel.dataset.day || 0) : 21 * 60 * MIN;
    sel.textContent = "";
    var step = CFG.slot_minutes * MIN;
    for (var t = from; t < from + 86400000; t += step) {
      if (t <= now) continue;
      var o = el("option", "", clock(t));
      o.value = String(t);
      sel.appendChild(o);
    }
    sel.dataset.day = String(from);
    var want = from + keep;
    if (sel.querySelector("option[value='" + want + "']")) sel.value = String(want);
  }
  function createMode() { var c = createForm.querySelector("input[name=mode]:checked"); return c ? c.value : "ranked"; }
  function createWhen() { return createForm.querySelector("input[name=when]:checked").value; }
  function syncCreate() {
    var mode = createMode();
    createForm.querySelectorAll(".sq-ranked-only").forEach(function (n) { n.hidden = mode !== "ranked"; });
    var later = createWhen() === "later";
    createForm.querySelector(".sq-later").hidden = !later;
    $("sq-when-help").textContent = later
      ? "到点人不齐会自动取消"
      : "挂满 1 小时或 Evo 关了 5 分钟会自动取消";
    var applyMode = createForm.querySelector("input[name=join]:checked").value === "apply";
    $("sq-join-help").textContent = applyMode ? CFG.apply_minutes + " 分钟没处理的申请会作废" : "";
    $("sq-join-help").hidden = !applyMode;
    var lo = createForm.rank_lo, hi = createForm.rank_hi;
    if (Number(lo.value) > Number(hi.value)) hi.value = lo.value;
  }
  createForm.addEventListener("change", function (e) {
    if (e.target.name === "day") timeOptions();
    if (e.target.name === "rank_hi" && Number(createForm.rank_lo.value) > Number(createForm.rank_hi.value)) createForm.rank_lo.value = createForm.rank_hi.value;
    syncCreate();
  });
  function openCreate() {
    slotOptions();
    fillSeat(createForm, createMode());
    syncCreate();
    openDialog($("sq-create"));
  }
  $("sq-new").addEventListener("click", openCreate);
  createForm.addEventListener("submit", function (e) {
    e.preventDefault();
    if (!checkOopz(createForm, true)) { createForm.oopz.focus(); return; }
    var mode = createMode();
    var later = createWhen() === "later";
    if (later && !createForm.time.value) { formError(createForm, "今天已经没有能约的时间了，换一天"); return; }
    var servers = [].slice.call(createForm.querySelectorAll("input[name=server]:checked")).map(function (c) { return c.value; });
    if (!servers.length) { formError(createForm, "选一个服务器"); return; }
    var body = {
      mode: mode,
      servers: servers,
      join: createForm.querySelector("input[name=join]:checked").value,
      start: later ? Number(createForm.time.value) / 1000 : null,
      seat: seatFrom(createForm)
    };
    if (mode === "ranked") {
      body.rank = [Number(createForm.rank_lo.value), Number(createForm.rank_hi.value)];
      body.need = [].slice.call(createForm.querySelectorAll("input[name=need]:checked")).map(function (c) { return Number(c.value); });
    }
    var go = $("sq-create-go");
    busy(go, true);
    post(CFG.urls.create, { data: JSON.stringify(body) }).then(function (res) {
      busy(go, false);
      if (!res.ok) { formError(createForm, res.error || "没建成"); return; }
      rememberSeat(body.seat, mode);
      $("sq-create").close();
      say(later ? "车建好了，等人上车。开打前 15 分钟会提醒你。"
        : "准备发车，Lets gooooooooo! 注意：请不要关闭 Evo，车主的 Evo 关了 5 分钟车会自动取消。", "good");  // 现在就打的这句是用户 12-05 写的
      load(true);
    });
  });

  // 上车 / 申请
  var joinForm = $("sq-join-form");
  var joinCar = null;
  function openJoin(car) {
    joinCar = car;
    var apply = car.join === "apply";
    $("h-sq-join").textContent = (apply ? "申请上车：" : "上车：") + carText(car, st.data ? st.data.now : Date.now());
    $("sq-join-desc").textContent = apply
      ? "申请不能留言，车主看你的卡片决定同意或拒绝；" + CFG.apply_minutes + " 分钟没处理会作废。被拒绝、作废以后不能再申请这辆车。"
      : (car.start === null ? "上车就占一个位置，人一齐就发车。" : "上车就占一个位置，人齐并且到 " + whenText(car.start, Date.now()) + " 就发车。开打前 15 分钟以内下车会得到一只鸽子。");
    $("sq-join-go").textContent = apply ? "申请" : "上车";
    fillSeat(joinForm, car.mode);
    if ($("sq-detail").open) $("sq-detail").close();
    openDialog($("sq-join"));
  }
  joinForm.addEventListener("submit", function (e) {
    e.preventDefault();
    if (!joinCar) return;
    if (!checkOopz(joinForm, true)) { joinForm.oopz.focus(); return; }
    var seat = seatFrom(joinForm);
    var go = $("sq-join-go");
    busy(go, true);
    post(urlFor("join", joinCar.id), { data: JSON.stringify({ seat: seat, mode: joinCar.mode }) }).then(function (res) {
      busy(go, false);
      if (!res.ok) { formError(joinForm, res.error || "没上去"); return; }
      rememberSeat(seat, joinCar.mode);
      $("sq-join").close();
      if (res.applied) say("申请发出去了，等车主处理（" + CFG.apply_minutes + " 分钟没处理会作废）。", "good");
      else if (res.departed) say("人齐了，发车！去 Oopz 找队友：上面“我的车”里有大家的 Oopz ID。", "good");
      else say("上车了。人齐了会通知你。", "good");
      load(true);
    });
  });
  function rememberSeat(seat, mode) {
    var p = CFG.prefs;
    if (/^\d{5,12}$/.test(seat.oopz)) p.oopz = seat.oopz;
    if (mode === "ranked") { p.positions = seat.positions; p.identities = seat.identities; }
    p.show = seat.show;
    if (seat.account !== null) p.account = seat.account;
    if (CFG.signed_in) p.mail = seat.mail;
  }

  // ---------- 工具条 ----------
  document.querySelectorAll(".sq-tabs [role=tab]").forEach(function (b, i, all) {
    b.addEventListener("click", function () { switchTab(b.dataset.tab); });
    b.addEventListener("keydown", function (e) {
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      var next = all[(i + (e.key === "ArrowRight" ? 1 : all.length - 1)) % all.length];
      next.focus();
      switchTab(next.dataset.tab);
    });
  });
  function switchTab(tab) {
    st.tab = tab;
    syncFilters();
    remember();
    renderList();
    if (tab === "cal") loadCal();
  }
  $("sq-f-server").addEventListener("change", function () { filters.server = this.value; remember(); renderList(); });
  $("sq-f-rank").addEventListener("change", function () { filters.rank = this.value; remember(); renderList(); });
  $("sq-f-when").addEventListener("change", function () { filters.when = this.value; remember(); renderList(); });
  $("sq-f-open").addEventListener("change", function () { filters.open = this.checked; remember(); renderList(); });
  document.querySelectorAll("#sq-mode-chips .sq-chip").forEach(function (b) {
    b.addEventListener("click", function () { filters.mode = b.dataset.mode; syncFilters(); remember(); renderList(); });
  });

  syncFilters();
  renderList();
  load(false);
  st.timer = setInterval(tick, REFRESH_MS);
  document.addEventListener("visibilitychange", function () { if (!document.hidden && Date.now() - st.updated > REFRESH_MS) load(false); });
})();
