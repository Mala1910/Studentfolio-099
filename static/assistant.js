(function () {
  "use strict";
  var CSRF = document.querySelector('meta[name="csrf"]').content;
  var $ = function (id) { return document.getElementById(id); };

  // tiny DOM builder: text always goes through textContent, so nothing a user typed can run as HTML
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
  function say(el, kind, text) { clear(el); if (text) el.appendChild(h("div", { "class": "msg " + kind, role: kind === "bad" ? "alert" : "status" }, text)); }

  function api(method, url, body) {
    return fetch(url, {
      method: method, credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": CSRF },
      body: body ? JSON.stringify(body) : undefined
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) throw new Error(j.error || "Something went wrong (" + r.status + ")");
        return j;
      });
    });
  }

  // ------------------------------------------------------------ tabs
  var tabs = ["voice", "skills", "quiz", "jobs"];
  function show(name) {
    tabs.forEach(function (t) {
      $("t-" + t).setAttribute("aria-selected", String(t === name));
      $("p-" + t).hidden = t !== name;
    });
    if (name !== "voice" && window.voiceAgent) window.voiceAgent.stop();
    if (name === "quiz") loadTargets();
    if (name === "jobs") loadJobs();
  }
  tabs.forEach(function (t) { $("t-" + t).addEventListener("click", function () { show(t); }); });

  // ------------------------------------------------------------ 1. skills: typing + voice
  var channel = "typed", heard = "", found = [];
  var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  var rec = null, listening = false;

  if (!SR) {
    $("mic").disabled = true;
    $("lang").hidden = true;
    $("voice-note").textContent = "Voice input needs a browser with speech recognition (Chrome, Edge or Safari). Typing works everywhere.";
  } else {
    $("voice-note").textContent = "Voice is turned into text by your browser’s speech service, and only the text is sent to StudentFolio.";
    $("mic").addEventListener("click", function () {
      if (listening) { rec.stop(); return; }
      rec = new SR();
      rec.lang = $("lang").value;
      rec.interimResults = true;
      rec.continuous = false;
      var base = $("say").value ? $("say").value.replace(/\s+$/, "") + " " : "";
      rec.onstart = function () { listening = true; $("mic").classList.add("on"); $("mic").setAttribute("aria-label", "Stop listening"); };
      rec.onresult = function (e) {
        var t = "";
        for (var i = 0; i < e.results.length; i++) t += e.results[i][0].transcript;
        $("say").value = (base + t).slice(0, 1000);
        channel = "voice";
      };
      rec.onerror = function (e) {
        var m = { "not-allowed": "Microphone access was blocked. Allow it in the browser’s address bar, or type instead.",
                  "no-speech": "I didn’t hear anything. Try again.", "network": "The speech service isn’t reachable. Try typing." };
        say($("parse-msg"), "warn", m[e.error] || "Voice input stopped (" + e.error + ").");
      };
      rec.onend = function () {
        listening = false; $("mic").classList.remove("on"); $("mic").setAttribute("aria-label", "Speak your skills");
        if ($("say").value.trim().length > 1) analyze();
      };
      try { rec.start(); } catch (_) { /* already started */ }
    });
  }
  $("say").addEventListener("input", function () { channel = "typed"; });

  function analyze() {
    heard = $("say").value.trim();
    say($("parse-msg"), "", ""); say($("apply-msg"), "", "");
    $("analyze").disabled = true;
    api("POST", "/api/assistant/parse", { text: heard }).then(function (r) {
      found = r.items;
      renderFound();
      if (!found.length) say($("parse-msg"), "warn", "I couldn’t spot a skill in that. Try naming it, like “Python” or “Figma”.");
    }).catch(function (e) { found = []; renderFound(); say($("parse-msg"), "bad", e.message); })
      .then(function () { $("analyze").disabled = false; });
  }
  $("analyze").addEventListener("click", analyze);

  var ACTION_TEXT = { add: "New", update: "Level change", remove: "Remove", exists: "Already listed" };
  function renderFound() {
    var ul = clear($("found"));
    found.forEach(function (it, i) {
      var can = it.action !== "exists";
      var cb = h("input", { type: "checkbox", "aria-label": "Include " + it.name, checked: can && !it.custom ? "checked" : false, disabled: can ? false : "disabled" });
      cb.addEventListener("change", function () { it.on = cb.checked; });
      it.on = can && !it.custom;
      var lvl = h("select", { "aria-label": "Level for " + it.name, disabled: it.action === "remove" || !can ? "disabled" : false });
      [1, 2, 3, 4, 5].forEach(function (n) { lvl.appendChild(h("option", { value: n, selected: n === it.level ? "selected" : false }, n + "/5")); });
      lvl.addEventListener("change", function () { it.level = +lvl.value; });
      var label = ACTION_TEXT[it.action] + (it.action === "update" ? " (" + it.old_level + " → " + it.level + ")" : "");
      ul.appendChild(h("li", null, cb,
        h("span", null, h("b", null, it.name), " ", h("span", { "class": "hint", style: "margin:0" }, it.category)),
        lvl,
        h("span", { "class": "tag " + (it.custom ? "custom" : it.action) }, it.custom ? "Not in my list – check spelling" : label)));
    });
    $("apply-row").hidden = !found.some(function (x) { return x.action !== "exists"; });
  }

  $("apply").addEventListener("click", function () {
    var items = found.filter(function (x) { return x.on; }).map(function (x) {
      return { name: x.name, level: x.level, category: x.category, action: x.action === "exists" ? "update" : x.action };
    });
    if (!items.length) { say($("apply-msg"), "warn", "Tick at least one skill first."); return; }
    $("apply").disabled = true;
    api("POST", "/api/assistant/apply", { items: items, channel: channel, heard: heard }).then(function (r) {
      var parts = [];
      if (r.added.length) parts.push("added " + r.added.join(", "));
      if (r.updated.length) parts.push("updated " + r.updated.join(", "));
      if (r.removed.length) parts.push("removed " + r.removed.join(", "));
      var box = clear($("apply-msg"));
      box.appendChild(h("div", { "class": "msg ok", role: "status" },
        "Done – " + (parts.join("; ") || "no changes") + ". Your resume and portfolio now show this. ",
        h("a", { href: r.resume_url }, "View resume"), " · ",
        h("a", { href: r.portfolio_url }, "View portfolio" + (r.portfolio_public ? "" : " (private preview)"))));
      box.appendChild(h("div", { "class": "row" },
        h("button", { "class": "btn", type: "button", onclick: function () { show("quiz"); } }, "Test these skills →"),
        h("button", { "class": "btn", type: "button", onclick: function () { show("jobs"); } }, "See matching jobs →")));
      found = []; clear($("found")); $("apply-row").hidden = true; $("say").value = "";
      jobsLoaded = false;
    }).catch(function (e) { say($("apply-msg"), "bad", e.message); })
      .then(function () { $("apply").disabled = false; });
  });

  // ------------------------------------------------------------ 2. quiz
  var quiz = null;
  function loadTargets() {
    api("GET", "/api/assistant/targets").then(function (r) {
      var sp = clear($("skill-picks")), cp = clear($("cert-picks"));
      if (!r.skills.length) sp.appendChild(h("div", { "class": "empty" }, "No skills yet – add some on the first tab."));
      r.skills.forEach(function (s) {
        sp.appendChild(h("div", { "class": "pick" },
          h("span", null, h("b", null, s.name), h("small", null, s.best_pct != null ? "Best score " + s.best_pct + "%" : s.in_bank ? "Not tested yet" : "No built-in quiz")),
          h("button", { "class": "btn small", type: "button", disabled: s.in_bank || r.ai_quizzes ? false : "disabled", onclick: function () { start({ skill: s.name }); } }, "Test")));
      });
      if (!r.certificates.length) cp.appendChild(h("div", { "class": "empty" }, "Upload a certificate on your dashboard to test from it."));
      r.certificates.forEach(function (c) {
        cp.appendChild(h("div", { "class": "pick" },
          h("span", null, h("b", null, c.title), h("small", null, (c.issuer || "Certificate") + " · " + c.status)),
          h("button", { "class": "btn small", type: "button", disabled: c.in_bank ? false : "disabled", title: c.in_bank ? "" : "No quiz available for this topic yet", onclick: function () { start({ certificate_id: c.id }); } }, "Test")));
      });
    }).catch(function (e) { say($("pick-msg"), "bad", e.message); });
  }
  $("topic-go").addEventListener("click", function () { start({ skill: $("topic").value }); });

  function start(body) {
    say($("pick-msg"), "", "");
    api("POST", "/api/assistant/quiz/start", body).then(function (q) {
      quiz = q; renderQuiz();
    }).catch(function (e) { say($("pick-msg"), "bad", e.message); });
  }

  function speak(text) {
    if (!window.speechSynthesis) return;
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(new SpeechSynthesisUtterance(text));
  }

  function renderQuiz() {
    $("quiz-pick").hidden = true;
    var run = clear($("quiz-run")); run.hidden = false;
    var picked = quiz.questions.map(function () { return null; });
    run.appendChild(h("div", { "class": "card" },
      h("h2", null, "Quiz: " + quiz.topic),
      h("p", { "class": "hint", style: "margin:0" }, quiz.questions.length + " questions · finish within " + quiz.minutes + " minutes" + (quiz.source === "ai" ? " · questions written by AI" : ""))));
    quiz.questions.forEach(function (q, qi) {
      var box = h("div", { "class": "q" },
        h("h3", null, h("span", null, (qi + 1) + ". " + q.q),
          h("button", { "class": "btn small", type: "button", "aria-label": "Read question aloud", onclick: function () { speak(q.q + ". " + q.options.map(function (o, i) { return "Option " + "ABCD"[i] + ": " + o; }).join(". ")); } }, "🔊")));
      q.options.forEach(function (o, oi) {
        var r = h("input", { type: "radio", name: "q" + qi, value: oi });
        r.addEventListener("change", function () { picked[qi] = oi; });
        box.appendChild(h("label", { "class": "opt" }, r, h("span", null, o)));
      });
      run.appendChild(box);
    });
    var msg = h("div", {});
    var go = h("button", { "class": "btn primary", type: "button" }, "Submit answers");
    go.addEventListener("click", function () {
      if (picked.some(function (x) { return x === null; })) { say(msg, "warn", "Answer every question first."); return; }
      go.disabled = true;
      api("POST", "/api/assistant/quiz/" + quiz.id + "/submit", { answers: picked }).then(renderResult)
        .catch(function (e) { go.disabled = false; say(msg, "bad", e.message); });
    });
    run.appendChild(h("div", { "class": "row" }, go, h("button", { "class": "btn", type: "button", onclick: leaveQuiz }, "Cancel")));
    run.appendChild(msg);
    window.scrollTo(0, 0);
  }

  function leaveQuiz() { $("quiz-run").hidden = true; $("quiz-pick").hidden = false; loadTargets(); }

  function renderResult(r) {
    var run = clear($("quiz-run"));
    var action = null;
    if (r.passed) {
      if (!r.in_profile) {
        action = h("button", { "class": "btn primary", type: "button", onclick: function (ev) { applyLevel(r, "add", ev.target); } }, "Add " + r.skill + " to my skills (level " + r.suggested_level + ")");
      } else if (r.current_level !== r.suggested_level) {
        action = h("button", { "class": "btn primary", type: "button", onclick: function (ev) { applyLevel(r, "update", ev.target); } },
          "Set my " + r.skill + " level to " + r.suggested_level + " (now " + r.current_level + ")");
      }
    }
    run.appendChild(h("div", { "class": "card" },
      h("p", { "class": "score" }, r.score + " / " + r.total + "  ·  " + r.pct + "%"),
      h("div", { "class": "msg " + (r.passed ? "ok" : "warn"), role: "status" },
        r.passed ? "Passed – your " + r.skill + " skill is backed up by this result. Suggested level: " + r.suggested_level + "/5."
                 : "Not passed yet. Review the answers below and try again – nothing about your profile changed."),
      h("div", { "class": "row" }, action, h("button", { "class": "btn", type: "button", onclick: leaveQuiz }, "Back to tests")),
      h("div", { id: "level-msg" })));
    r.review.forEach(function (q, qi) {
      var box = h("div", { "class": "q" }, h("h3", null, (qi + 1) + ". " + q.q));
      q.options.forEach(function (o, oi) {
        var cls = oi === q.correct ? "right" : oi === q.chosen ? "wrong" : "";
        box.appendChild(h("div", { "class": "opt " + cls }, h("span", null, (oi === q.correct ? "✓ " : oi === q.chosen ? "✗ " : "") + o)));
      });
      if (q.why) box.appendChild(h("p", { "class": "why" }, q.why));
      run.appendChild(box);
    });
    window.scrollTo(0, 0);
  }

  function applyLevel(r, action, btn) {
    btn.disabled = true;
    api("POST", "/api/assistant/apply", { items: [{ name: r.skill, level: r.suggested_level, action: action }], channel: "typed", heard: "Quiz result: " + r.skill + " " + r.pct + "%" })
      .then(function () { say($("level-msg"), "ok", "Saved. Your resume and portfolio are updated."); jobsLoaded = false; })
      .catch(function (e) { btn.disabled = false; say($("level-msg"), "bad", e.message); });
  }

  // ------------------------------------------------------------ 3. jobs
  var jobsLoaded = false;
  function loadJobs(force) {
    if (jobsLoaded && !force) return;
    var out = clear($("jobs-out"));
    var q = "?entry=" + ($("entry").checked ? 1 : 0) + ($("loc").dataset.touched ? "&location=" + encodeURIComponent($("loc").value) : "");
    out.appendChild(h("div", { "class": "empty" }, "Matching your skills…"));
    api("GET", "/api/assistant/jobs" + q).then(function (r) {
      jobsLoaded = true;
      if (!$("loc").dataset.touched) $("loc").value = r.location || "";
      clear(out);
      if (!r.roles.length) { out.appendChild(h("div", { "class": "card empty" }, r.note || "No matches yet.")); return; }
      r.roles.forEach(function (role) {
        var chips = h("div", { "class": "chips" });
        role.matched.forEach(function (m) { chips.appendChild(h("span", { "class": "chip" }, m)); });
        var links = h("div", { "class": "links" });
        role.links.forEach(function (l) {
          links.appendChild(h("a", { "class": "btn small", href: l.url, target: "_blank", rel: "noopener noreferrer" }, l.site + " ↗"));
        });
        out.appendChild(h("div", { "class": "role" },
          h("header", null, h("h3", null, role.role), role.fit != null ? h("span", { "class": "fit" }, role.fit + "% match") : null),
          h("div", { "class": "hint", style: "margin-bottom:6px" }, "Because you know:"), chips, links));
      });
    }).catch(function (e) { clear(out); say(out, "bad", e.message); });
  }
  $("loc").addEventListener("input", function () { $("loc").dataset.touched = "1"; });
  $("jobs-go").addEventListener("click", function () { loadJobs(true); });

  // links to resume / portfolio in the header
  api("GET", "/api/me").then(function (r) {
    if (r.profile) {
      $("open-resume").href = "/resume/" + r.profile.resume_template;
      $("open-portfolio").href = "/u/" + r.profile.slug;
    }
  }).catch(function () { });
})();
