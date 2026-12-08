(function () {
  "use strict";
  var CSRF = document.querySelector('meta[name="csrf"]').content;
  var $ = function (id) { return document.getElementById(id); };

  function h(tag, attrs) {
    var el = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === "class") el.className = attrs[k];
      else if (k.slice(0, 2) === "on") el.addEventListener(k.slice(2), attrs[k]);
      else if (attrs[k] !== false && attrs[k] != null) el.setAttribute(k, attrs[k]);
    });
    for (var i = 2; i < arguments.length; i++) {
      var c = arguments[i];
      if (c == null || c === false) continue;
      el.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
    }
    return el;
  }
  function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); return el; }
  function api(method, url) {
    return fetch(url, { method: method, credentials: "same-origin", headers: { "X-CSRF-Token": CSRF } })
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || r.status); return j; }); });
  }

  function ago(ts) {
    var s = Math.max(0, Date.now() / 1000 - ts);
    if (s < 60) return "just now";
    if (s < 3600) return Math.floor(s / 60) + " min ago";
    if (s < 86400) return Math.floor(s / 3600) + " h ago";
    return new Date(ts * 1000).toLocaleString();
  }
  function device(ua) {
    ua = ua || "";
    var b = /Edg\//.test(ua) ? "Edge" : /OPR\//.test(ua) ? "Opera" : /Chrome\//.test(ua) ? "Chrome" : /Firefox\//.test(ua) ? "Firefox" : /Safari\//.test(ua) ? "Safari" : "Unknown";
    var o = /Android/.test(ua) ? "Android" : /iPhone|iPad/.test(ua) ? "iOS" : /Windows/.test(ua) ? "Windows" : /Mac OS/.test(ua) ? "macOS" : /Linux/.test(ua) ? "Linux" : "";
    return o ? b + " · " + o : b;
  }
  var KIND = { login: ["Signed in", "add"], register: ["New account", "update"], failed: ["Failed sign-in", "remove"] };

  var events = [], latest = 0, firstLoad = true, alertsOn = false;

  function render() {
    var q = $("find").value.trim().toLowerCase();
    var rows = clear($("rows"));
    var list = events.filter(function (e) {
      return !q || [e.full_name, e.email, e.ip].join(" ").toLowerCase().indexOf(q) !== -1;
    });
    $("empty").hidden = list.length > 0;
    list.forEach(function (e) {
      var k = KIND[e.kind] || [e.kind, ""];
      var who = e.role === "admin" ? "Admin" : (e.full_name || "—");
      rows.appendChild(h("tr", { "class": e.seen ? "" : "new" },
        h("td", { title: new Date(e.created_at * 1000).toLocaleString() }, ago(e.created_at)),
        h("td", null, h("b", null, who), h("div", { "class": "hint", style: "margin:0" }, e.email || "")),
        h("td", null, h("span", { "class": "tag " + k[1] }, k[0])),
        h("td", null, e.ip || ""),
        h("td", null, device(e.user_agent)),
        h("td", null, e.user_id && e.role === "student" ? h("button", { "class": "btn small", type: "button", onclick: function () { openStudent(e.user_id); } }, "View record") : null)));
    });
  }

  function renderStats(s) {
    var box = clear($("stats"));
    [["students", "Students"], ["logins_24h", "Sign-ins (24 h)"], ["failed_24h", "Failed attempts (24 h)"], ["unseen", "Unread events"], ["quizzes", "Quizzes taken"]]
      .forEach(function (p) { box.appendChild(h("div", { "class": "stat" }, h("b", null, String(s[p[0]])), h("span", null, p[1]))); });
    document.title = (s.unseen ? "(" + s.unseen + ") " : "") + "Student activity · StudentFolio admin";
  }

  function toast(text) {
    var t = h("div", { "class": "toast", role: "status" }, text);
    document.body.appendChild(t);
    setTimeout(function () { t.remove(); }, 6000);
  }

  function announce(fresh) {
    fresh.filter(function (e) { return e.kind === "login" && e.role === "student" || e.kind === "register"; }).slice(0, 3).forEach(function (e) {
      var msg = (e.full_name || e.email) + (e.kind === "register" ? " just created an account" : " just signed in");
      toast(msg);
      if (alertsOn && "Notification" in window && Notification.permission === "granted") new Notification("StudentFolio", { body: msg });
    });
  }

  function poll() {
    var kind = $("kind").value;
    var after = firstLoad || kind !== lastKind ? 0 : latest;
    lastKind = kind;
    api("GET", "/api/admin/logins?after=" + after + (kind ? "&kind=" + kind : "")).then(function (r) {
      renderStats(r.stats);
      if (after === 0) { events = r.events; }
      else if (r.events.length) {
        events = r.events.concat(events).slice(0, 200);
        announce(r.events);
      }
      latest = Math.max(latest, r.stats.latest_id);
      firstLoad = false;
      render();
    }).catch(function () { /* keep showing what we have; try again next tick */ });
  }
  var lastKind = "";
  $("kind").addEventListener("change", function () { firstLoad = true; poll(); });
  $("find").addEventListener("input", render);
  $("mark").addEventListener("click", function () { api("POST", "/api/admin/logins/seen").then(function () { events.forEach(function (e) { e.seen = 1; }); render(); poll(); }); });
  $("notify").addEventListener("click", function () {
    if (!("Notification" in window)) { toast("This browser doesn’t support desktop alerts."); return; }
    Notification.requestPermission().then(function (p) {
      alertsOn = p === "granted";
      $("notify").textContent = alertsOn ? "Desktop alerts on" : "Alerts blocked";
    });
  });
  setInterval(function () { if (!document.hidden) { poll(); } }, 8000);
  document.addEventListener("visibilitychange", function () { if (!document.hidden) poll(); });
  poll();

  // ---------------------------------------------------------------- student record
  function section(title, node) { return [h("h3", null, title), node]; }
  function list(items, fmt, none) {
    if (!items.length) return h("p", { "class": "hint" }, none);
    var ul = h("ul");
    items.forEach(function (x) {
      var li = h("li");
      [].concat(fmt(x)).forEach(function (c) { li.appendChild(typeof c === "string" ? document.createTextNode(c) : c); });
      ul.appendChild(li);
    });
    return ul;
  }
  function openStudent(id) {
    var d = clear($("drawer")); d.hidden = false;
    d.appendChild(h("p", { "class": "hint" }, "Loading…"));
    api("GET", "/api/admin/students/" + id).then(function (r) {
      clear(d);
      var p = r.profile, s = r.sections;
      d.appendChild(h("div", { "class": "row", style: "justify-content:space-between;margin:0" },
        h("h2", { style: "margin:0" }, p.full_name || r.user.email),
        h("button", { "class": "btn small", type: "button", onclick: function () { d.hidden = true; } }, "Close")));
      var kv = h("dl", { "class": "kv" });
      [["Email", r.user.email], ["Joined", new Date(r.user.created_at * 1000).toLocaleDateString()], ["Headline", p.headline || "—"],
       ["Location", p.location || "—"], ["Phone", p.phone || "—"], ["Profile", r.completeness.percent + "% complete"],
       ["Portfolio", (p.is_public ? "Public" : "Private") + " · " + p.views + " visits"]]
        .forEach(function (x) { kv.appendChild(h("dt", null, x[0])); kv.appendChild(h("dd", null, x[1])); });
      d.appendChild(kv);
      d.appendChild(h("p", null, h("a", { href: "/u/" + p.slug, target: "_blank", rel: "noopener" }, "Open portfolio ↗")));

      var tests = {};
      r.tests.forEach(function (t) { var k = t.skill.toLowerCase(); tests[k] = Math.max(tests[k] || 0, Math.round(100 * t.score / t.total)); });
      d.append.apply(d, section("Skills (" + s.skills.length + ")", list(s.skills, function (k) {
        var t = tests[k.name.toLowerCase()];
        return k.name + " · " + k.level + "/5" + (t != null ? " · quiz " + t + "%" : "");
      }, "None yet")));
      d.append.apply(d, section("Quiz history", list(r.tests, function (t) {
        return t.skill + ": " + t.score + "/" + t.total + " (" + ago(t.created_at) + (t.source === "ai" ? ", AI-written" : "") + ")";
      }, "No quizzes taken")));
      d.append.apply(d, section("Certificates (" + r.certificates.length + ")", list(r.certificates, function (c) {
        return [c.title + " – " + c.status + " ", h("a", { href: "/files/certificate/" + c.id, target: "_blank", rel: "noopener" }, "open")];
      }, "None uploaded")));
      d.append.apply(d, section("Education", list(s.education, function (e) { return [e.degree, e.field].filter(Boolean).join(" ") + " – " + e.institution; }, "None")));
      d.append.apply(d, section("Projects", list(s.projects, function (x) { return x.title; }, "None")));
      d.append.apply(d, section("Assistant updates", list(r.assistant, function (a) {
        var res = {}; try { res = JSON.parse(a.result || "{}"); } catch (_) { }
        var bits = ["added", "updated", "removed"].filter(function (k) { return (res[k] || []).length; }).map(function (k) { return k + " " + res[k].join(", "); });
        return ago(a.created_at) + " (" + a.channel + "): " + (bits.join("; ") || "no change");
      }, "None")));
      d.append.apply(d, section("Recent sign-ins", list(r.logins, function (l) {
        return ago(l.created_at) + " – " + l.kind + " · " + (l.ip || "?") + " · " + device(l.user_agent);
      }, "None")));
    }).catch(function (e) { clear(d); d.appendChild(h("p", { "class": "msg bad" }, e.message)); });
  }
})();
