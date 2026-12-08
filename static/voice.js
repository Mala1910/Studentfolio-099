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

  var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  var synth = window.speechSynthesis;
  var st = { active: false, mode: "idle", greeted: false, silence: 0, rec: null, pending: null, quiz: null, qi: 0, answers: [] };

  // ------------------------------------------------------------ UI helpers
  function status(t) { $("v-status").textContent = t; }
  function log(who, text) {
    var box = $("v-log");
    box.appendChild(h("div", { "class": "bubble " + who }, text));
    box.scrollTop = box.scrollHeight;
  }
  function setMic(on) {
    $("v-mic").classList.toggle("on", on);
    $("v-mic").setAttribute("aria-pressed", String(on));
    $("v-mic").setAttribute("aria-label", on ? "Stop the voice assistant" : "Start the voice assistant");
  }
  function lang() { return $("v-lang").value; }

  // ------------------------------------------------------------ speaking
  function say(text) {
    log("bot", text);
    if (!synth || !$("v-speak").checked) return Promise.resolve();
    return new Promise(function (resolve) {
      synth.cancel();
      var u = new SpeechSynthesisUtterance(text.replace(/%/g, " percent"));
      u.lang = lang();
      var voices = synth.getVoices();
      var v = voices.filter(function (x) { return x.lang === lang(); })[0] ||
              voices.filter(function (x) { return x.lang.slice(0, 2) === lang().slice(0, 2); })[0];
      if (v) u.voice = v;
      var done = false;
      function fin() { if (!done) { done = true; clearTimeout(t); resolve(); } }
      var t = setTimeout(fin, 8000 + text.length * 90);   // never hang if the browser drops the end event
      u.onend = fin; u.onerror = fin;
      status("Speaking…");
      synth.speak(u);
    });
  }

  // ------------------------------------------------------------ listening
  function listen() {
    return new Promise(function (resolve) {
      if (!SR) { resolve(null); return; }
      var rec = new SR(), got = "", finished = false;
      st.rec = rec;
      rec.lang = lang(); rec.interimResults = true; rec.continuous = false; rec.maxAlternatives = 1;
      function fin(v) { if (!finished) { finished = true; st.rec = null; resolve(v); } }
      rec.onstart = function () { status("Listening… speak now"); };
      rec.onresult = function (e) {
        var t = "";
        for (var i = 0; i < e.results.length; i++) t += e.results[i][0].transcript;
        got = t.trim();
        status("Heard: " + got);
      };
      rec.onerror = function (e) {
        if (e.error === "not-allowed" || e.error === "service-not-allowed") { st.denied = true; }
        else if (e.error === "network") { st.network = true; }
        fin(null);
      };
      rec.onend = function () { fin(got || null); };
      try { rec.start(); } catch (_) { fin(null); }
    });
  }

  // ------------------------------------------------------------ the conversation loop
  function start() {
    st.active = true; st.denied = false; st.network = false; st.silence = 0;
    setMic(true);
    (st.greeted ? Promise.resolve() : say("Hi! Tell me your skills, say test me, or ask for jobs. Say help to hear what I can do.")
    ).then(function () { st.greeted = true; return converse(); });
  }
  function stop(reason) {
    st.active = false; setMic(false);
    if (st.rec) { try { st.rec.abort(); } catch (_) { } }
    if (synth) synth.cancel();
    status(reason || "Tap the microphone to talk");
  }
  function converse() {
    if (!st.active) return Promise.resolve();
    return listen().then(function (text) {
      if (!st.active) return;
      if (st.denied) { log("bot", "The microphone is blocked. Allow it in the address bar, or type below."); return stop("Microphone blocked"); }
      if (st.network) { log("bot", "The browser's speech service isn't reachable. You can type below instead."); return stop("Speech service unreachable"); }
      if (!text) {
        st.silence++;
        if (st.silence >= 2) return say("I'm not hearing anything, so I'll stop listening. Tap the microphone when you're ready.").then(function () { stop(); });
        return say(promptFor()).then(converse);
      }
      st.silence = 0;
      log("user", text);
      return handle(text).then(function () {
        var expecting = st.mode !== "idle";
        if (st.active && (expecting || $("v-hands").checked)) return converse();
        stop();
      });
    }).catch(function (e) { return say("Sorry, something went wrong. " + e.message).then(function () { if (st.active) return converse(); }); });
  }
  function promptFor() {
    return st.mode === "quiz" ? "Which option? A, B, C or D." :
           st.mode === "confirm" ? "Shall I save that? Say yes or no." :
           st.mode === "topic" ? "Which skill should I test you on?" : "Go ahead, I'm listening.";
  }

  // ------------------------------------------------------------ routing one sentence
  function handle(text) {
    if (st.mode === "quiz") return quizAnswer(text);
    if (st.mode === "topic") {
      st.mode = "idle";
      if (/\b(stop|cancel|never ?mind)\b/i.test(text)) return say("Okay.");
      text = "test me on " + text;
    }
    if (st.mode === "confirm") {
      var t = text.toLowerCase().replace(/[^a-z' ]/g, "").trim();
      if (/^(yes|yeah|yep|yup|sure|ok|okay|save|save it|confirm|go ahead|do it|please do|yes please|correct|right)\b/.test(t)) return confirmYes();
      if (/^(no|nope|nah|not now|cancel|don't|do not|stop)\b/.test(t)) { st.mode = "idle"; st.pending = null; return say("Okay, I won't change anything."); }
      st.mode = "idle"; st.pending = null;     // they said something new: treat it as a fresh command
    }
    return api("POST", "/api/assistant/intent", { text: text }).then(function (r) { return route(r, text); });
  }

  function route(r, text) {
    switch (r.intent) {
      case "cancel": st.mode = "idle"; return say("Okay, stopped.").then(function () { if (/\b(bye|goodbye|exit|quit)\b/i.test(text)) stop(); });
      case "yes": case "no": return say("Okay. What would you like to do next?");
      case "help": return say("You can say things like: I know Python well and a bit of Docker. Or: test me on SQL. Or: suggest jobs for me. Or: what are my skills.");
      case "list_skills": return listSkills();
      case "jobs": return doJobs();
      case "quiz": return r.skill ? startQuiz({ skill: r.skill }) : r.certificate_id ? startQuiz({ certificate_id: r.certificate_id }) : askTopic(r.options || []);
      case "skills": return takeSkills(text, r.also_jobs);
      default: return say("Sorry, I didn't catch that. Try: I know Python well, test me on SQL, or suggest jobs.");
    }
  }

  // ------------------------------------------------------------ skills by voice
  function takeSkills(text, alsoJobs) {
    return api("POST", "/api/assistant/parse", { text: text }).then(function (r) {
      var items = r.items.filter(function (i) { return !i.custom; });
      var fresh = items.filter(function (i) { return i.action !== "exists"; });
      if (!items.length) return say("I couldn't spot a skill in that. Try naming it, like Python or Figma.");
      if (!fresh.length) return say("You already have " + items.map(function (i) { return i.name; }).join(" and ") + " listed.").then(function () { return alsoJobs ? doJobs() : null; });
      var parts = fresh.map(function (i) {
        return i.action === "remove" ? "remove " + i.name : i.name + ", level " + i.level + " of 5";
      });
      st.pending = { items: fresh, heard: text, alsoJobs: alsoJobs };
      st.mode = "confirm";
      showSkills(fresh);
      return say("I heard: " + parts.join("; ") + ". Shall I save this to your resume and portfolio?");
    });
  }
  function showSkills(items) {
    var box = clear($("v-extra"));
    var ul = h("ul", { "class": "found" });
    items.forEach(function (i) { ul.appendChild(h("li", { style: "grid-template-columns:1fr auto auto" }, h("b", null, i.name), h("span", { "class": "tag " + i.action }, i.action === "remove" ? "Remove" : i.action === "update" ? "Level change" : "New"), h("span", null, i.action === "remove" ? "" : i.level + "/5"))); });
    box.appendChild(h("div", { "class": "card" }, h("h2", null, "Waiting for your OK"), ul));
  }
  function confirmYes() {
    var p = st.pending; st.pending = null; st.mode = "idle";
    var items = p.items.map(function (i) { return { name: i.name, level: i.level, category: i.category, action: i.action }; });
    return api("POST", "/api/assistant/apply", { items: items, channel: "voice", heard: p.heard }).then(function (r) {
      clear($("v-extra"));
      var msg = p.doneMsg || "Saved. Your resume and portfolio are updated.";
      return say(msg).then(function () {
        return p.alsoJobs ? doJobs() : say("Want me to test you on it, or suggest jobs?");
      });
    });
  }
  function listSkills() {
    return api("GET", "/api/assistant/targets").then(function (r) {
      if (!r.skills.length) return say("You haven't added any skills yet. Try saying: I know Python well.");
      var names = r.skills.slice(0, 8).map(function (s) { return s.name + " level " + s.level; });
      return say("You have " + r.skills.length + " skills: " + names.join(", ") + (r.skills.length > 8 ? ", and more." : "."));
    });
  }

  // ------------------------------------------------------------ jobs by voice
  function doJobs() {
    return api("GET", "/api/assistant/jobs?entry=1").then(function (r) {
      var box = clear($("v-extra"));
      if (!r.roles.length) return say(r.note || "I need a few skills first. Tell me what you know.");
      r.roles.slice(0, 5).forEach(function (role) {
        var links = h("div", { "class": "links" });
        role.links.forEach(function (l) { links.appendChild(h("a", { "class": "btn small", href: l.url, target: "_blank", rel: "noopener noreferrer" }, l.site + " ↗")); });
        box.appendChild(h("div", { "class": "role" }, h("header", null, h("h3", null, role.role), role.fit != null ? h("span", { "class": "fit" }, role.fit + "% match") : null), links));
      });
      var top = r.roles.slice(0, 3).map(function (x) { return x.role + (x.fit != null ? ", " + x.fit + "%" : ""); });
      return say("Your best matches are: " + top.join("; ") + ". I've put search links for LinkedIn, Naukri, Indeed and more on the screen.");
    });
  }

  // ------------------------------------------------------------ spoken quiz
  function askTopic(options) {
    st.mode = "topic";
    return say("What should I test you on? " + (options.length ? "For example: " + options.join(", ") + "." : "")).then(function () {
      return null;
    });
  }
  function startQuiz(body) {
    return api("POST", "/api/assistant/quiz/start", body).then(function (q) {
      st.quiz = q; st.qi = 0; st.answers = []; st.mode = "quiz";
      return say("Starting a " + q.questions.length + " question quiz on " + q.topic + ". Answer with A, B, C or D. Say repeat to hear a question again, or stop to quit.").then(askQuestion);
    }).catch(function (e) { st.mode = "idle"; return say(e.message); });
  }
  function askQuestion() {
    var q = st.quiz.questions[st.qi], L = "ABCD";
    var box = clear($("v-extra"));
    var card = h("div", { "class": "card" }, h("h2", null, "Question " + (st.qi + 1) + " of " + st.quiz.questions.length), h("p", null, q.q));
    q.options.forEach(function (o, i) { card.appendChild(h("div", { "class": "opt" }, h("span", null, L[i] + ".  " + o))); });
    box.appendChild(card);
    return say("Question " + (st.qi + 1) + ". " + q.q + " " + q.options.map(function (o, i) { return L[i] + ": " + o + "."; }).join(" "));
  }

  var HOMOPHONES = { a: ["a", "eh", "hey", "ay"], b: ["b", "be", "bee", "bi"], c: ["c", "see", "sea", "cee"], d: ["d", "dee", "di"] };
  var ORDINALS = { first: 0, one: 0, "1": 0, second: 1, two: 1, "2": 1, third: 2, three: 2, "3": 2, fourth: 3, four: 3, "4": 3, last: 3 };
  function norm(s) { return s.toLowerCase().replace(/[^a-z0-9 +#]/g, " ").replace(/\s+/g, " ").trim(); }
  function parseChoice(text, options) {
    var t = norm(text), words = t.split(" ");
    var m = t.match(/\b(?:option|answer|choice|letter)\s+(\w+)/);       // "option B"
    if (m) {
      var w = m[1];
      for (var k in HOMOPHONES) if (HOMOPHONES[k].indexOf(w) !== -1) return "abcd".indexOf(k);
      if (w in ORDINALS) return ORDINALS[w];
    }
    for (var i = 0; i < options.length; i++) {                           // they said the answer itself
      var o = norm(options[i]);
      if (o.length >= 3 && t.indexOf(o) !== -1) return i;
    }
    var ord = words.filter(function (x) { return ["first", "second", "third", "fourth", "last"].indexOf(x) !== -1; })[0];
    if (ord) return ORDINALS[ord];
    if (words.length <= 3) {                                             // bare "B" / "bee" / "number two"
      for (var j = 0; j < words.length; j++) {
        for (var key in HOMOPHONES) if (HOMOPHONES[key].indexOf(words[j]) !== -1) return "abcd".indexOf(key);
        if (words[j] in ORDINALS) return ORDINALS[words[j]];
      }
    }
    return null;
  }
  function quizAnswer(text) {
    var t = text.toLowerCase();
    if (/\b(stop|cancel|quit|exit|end)\b/.test(t)) { st.mode = "idle"; st.quiz = null; clear($("v-extra")); return say("Quiz stopped. Nothing on your profile was changed."); }
    if (/\b(repeat|again|say that|come again)\b/.test(t)) return askQuestion();
    var q = st.quiz.questions[st.qi];
    var pick = /\bskip|pass on|don'?t know\b/.test(t) ? -1 : parseChoice(text, q.options);
    if (pick == null) return say("Sorry, I didn't get an option. Say A, B, C or D.");
    st.answers.push(pick < 0 ? null : pick);
    st.qi++;
    if (st.qi < st.quiz.questions.length) return say(pick < 0 ? "Skipped." : "Got it, " + "ABCD"[pick] + ".").then(askQuestion);
    return finishQuiz();
  }
  function finishQuiz() {
    var q = st.quiz; st.mode = "idle";
    return api("POST", "/api/assistant/quiz/" + q.id + "/submit", { answers: st.answers }).then(function (r) {
      var box = clear($("v-extra"));
      var card = h("div", { "class": "card" }, h("p", { "class": "score" }, r.score + " / " + r.total + " · " + r.pct + "%"));
      r.review.forEach(function (x, i) {
        card.appendChild(h("div", { "class": "opt " + (x.ok ? "right" : "wrong") }, h("span", null, (i + 1) + ". " + x.q + " → " + x.options[x.correct])));
      });
      box.appendChild(card);
      var msg = "You scored " + r.score + " out of " + r.total + ", that's " + r.pct + " percent. " +
                (r.passed ? "You passed! " : "That's below the pass mark of 60 percent, so nothing on your profile changed. ");
      var wrong = r.review.map(function (x, i) { return [x, i]; }).filter(function (p) { return !p[0].ok; }).slice(0, 2);
      wrong.forEach(function (p) { msg += "Question " + (p[1] + 1) + ": the right answer was " + p[0].options[p[0].correct] + ". " + (p[0].why || ""); });
      var after = Promise.resolve();
      if (r.passed && (!r.in_profile || r.current_level !== r.suggested_level)) {
        st.pending = { items: [{ name: r.skill, level: r.suggested_level, category: null, action: r.in_profile ? "update" : "add" }],
                       heard: "Quiz result: " + r.skill + " " + r.pct + "%", alsoJobs: false,
                       doneMsg: "Done. Your " + r.skill + " level is now " + r.suggested_level + " on your resume and portfolio." };
        st.mode = "confirm";
        msg += " Shall I " + (r.in_profile ? "set your " + r.skill + " level to " : "add " + r.skill + " to your skills at level ") + r.suggested_level + "?";
      }
      st.quiz = null;
      return say(msg);
    }).catch(function (e) { st.mode = "idle"; return say(e.message); });
  }

  // ------------------------------------------------------------ wiring
  if (!SR) {
    $("v-mic").disabled = true;
    $("v-status").textContent = "Your browser can't listen. Use Chrome, Edge or Safari, or type commands below.";
  } else {
    status("Tap the microphone to talk");
  }
  $("v-mic").addEventListener("click", function () { if (st.active) stop(); else start(); });
  $("v-form").addEventListener("submit", function (e) {
    e.preventDefault();
    var t = $("v-text").value.trim();
    if (!t) return;
    $("v-text").value = "";
    log("user", t);
    handle(t).then(function () { if (st.active) return; }).catch(function (er) { return say(er.message); });
  });
  Array.prototype.forEach.call(document.querySelectorAll("[data-say]"), function (b) {
    b.addEventListener("click", function () {
      var t = b.getAttribute("data-say");
      log("user", t);
      handle(t).catch(function (er) { return say(er.message); });
    });
  });
  if (synth && synth.onvoiceschanged !== undefined) synth.onvoiceschanged = function () { };
  window.voiceAgent = { stop: function () { if (st.active) stop(); else if (synth) synth.cancel(); } };
})();
