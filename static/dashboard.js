(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const CSRF = $('meta[name=csrf]').content;

  async function api(method, url, body) {
    const opt = { method, headers: { 'X-CSRF-Token': CSRF } };
    if (body instanceof FormData) opt.body = body;
    else if (body) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
    const r = await fetch(url, opt);
    const data = await r.json().catch(() => ({}));
    if (r.status === 401) location.href = '/login';
    if (!r.ok) throw new Error(data.error || 'Something went wrong');
    return data;
  }

  let toastT;
  function toast(msg, bad) {
    const t = $('#toast');
    t.textContent = msg; t.className = 'show' + (bad ? ' bad' : '');
    clearTimeout(toastT); toastT = setTimeout(() => t.className = '', 2800);
  }

  // ---- section definitions (drive both the forms and the lists)
  const LEVELS = ['', 'Beginner', 'Basic', 'Intermediate', 'Advanced', 'Expert'];
  const DEFS = {
    education: { title: 'Education', icon: '🎓', add: 'Add education',
      fields: [
        { k: 'institution', l: 'College / University', req: 1 },
        { k: 'degree', l: 'Degree', ph: 'B.Tech, B.Sc, MBA…' },
        { k: 'field', l: 'Field of study', ph: 'Computer Science' },
        { k: 'start_year', l: 'Start year', ph: '2023' },
        { k: 'end_year', l: 'End year (or expected)', ph: '2027' },
        { k: 'grade', l: 'CGPA / Percentage', ph: '8.6 CGPA' }],
      row: r => [`${r.degree || ''}${r.field ? ' in ' + r.field : ''}` || r.institution, [r.degree ? r.institution : '', [r.start_year, r.end_year].filter(Boolean).join(' - '), r.grade].filter(Boolean).join(' · ')] },
    skills: { title: 'Skills', icon: '🛠️', add: 'Add skill',
      fields: [
        { k: 'name', l: 'Skill', req: 1, ph: 'Python, React, Figma…', list: 1 },
        { k: 'level', l: 'Proficiency', type: 'level' },
        { k: 'category', l: 'Category', type: 'select', opts: ['Technical', 'Tools', 'Languages', 'Soft skills'] }],
      row: r => [r.name, `${LEVELS[r.level] || ''} · ${r.category || ''}`] },
    projects: { title: 'Projects', icon: '🚀', add: 'Add project',
      fields: [
        { k: 'title', l: 'Project title', req: 1 },
        { k: 'description', l: 'What did you build?', type: 'textarea', ph: 'One bullet per line.\nBuilt a REST API serving 500+ users…\nReduced page load time by 30%…' },
        { k: 'tech', l: 'Technologies used', ph: 'Python, Flask, SQLite' },
        { k: 'link', l: 'Link (GitHub / live demo)', ph: 'https://github.com/you/project' }],
      row: r => [r.title, [r.tech, r.description].filter(Boolean).join('\n')] },
    experience: { title: 'Experience', icon: '💼', add: 'Add experience',
      fields: [
        { k: 'company', l: 'Company / Organisation', req: 1 },
        { k: 'role', l: 'Role', ph: 'Software Intern' },
        { k: 'start', l: 'Start', ph: 'Jun 2025' },
        { k: 'end', l: 'End', ph: 'Aug 2025 or Present' },
        { k: 'description', l: 'What did you do?', type: 'textarea', ph: 'One bullet per line, start with action verbs.' }],
      row: r => [`${r.role || 'Role'} · ${r.company}`, [[r.start, r.end].filter(Boolean).join(' - '), r.description].filter(Boolean).join('\n')] },
    achievements: { title: 'Achievements', icon: '🏆', add: 'Add achievement',
      fields: [{ k: 'text', l: 'Achievement', req: 1, type: 'textarea', ph: 'Won 1st place in the college hackathon (120 teams)' }],
      row: r => [r.text, ''] },
  };
  const NAV = [
    ['overview', '🏠', 'Overview'], ['profile', '👤', 'Profile'],
    ['education'], ['skills'], ['projects'], ['experience'],
    ['certificates', '📜', 'Certificates'], ['achievements'], ['jobs', '🎯', 'Job Matches'], ['output', '✨', 'Resume & Portfolio'],
  ];

  let S = null, tab = location.hash.slice(1) || 'overview', previewTpl = null;

  async function load() {
    S = await api('GET', '/api/me');
    if (!previewTpl) previewTpl = S.profile.resume_template;
    render();
  }

  function render() {
    if (!NAV.some(n => n[0] === tab)) tab = 'overview';
    $('#nav').innerHTML = NAV.map(([id, ic, label]) => {
      const d = DEFS[id];
      const top = S.recommendations.jobs[0];
      const count = d ? S.sections[id].length : id === 'certificates' ? S.certificates.length
        : id === 'jobs' ? (top ? top.percent + '%' : '') : '';
      return `<button class="nav ${tab === id ? 'on' : ''}" data-tab="${id}"><span>${ic || d.icon}</span>${esc(label || d.title)}${count !== '' ? `<span class="n">${count}</span>` : ''}</button>`;
    }).join('');
    const v = VIEWS[tab] ? VIEWS[tab]() : '';
    $('#view').innerHTML = v;
    $('#side').classList.remove('open');
    window.scrollTo(0, 0);
  }

  // ---- job recommendations
  const pctClass = p => p >= 75 ? 'hi' : p >= 50 ? 'mid' : 'lo';
  const PCLS = { 'must-have': 'must', 'important': 'imp2', 'nice-to-have': 'nice' };

  function jobCard(j) {
    const groups = ['must-have', 'important', 'nice-to-have']
      .map(pr => [pr, j.missing.filter(m => m.priority === pr)]).filter(g => g[1].length);
    const have = j.matched.map(m => {
      const why = m.implied_by ? `Counted because you know ${esc(m.implied_by)}` : `Required: ${esc(m.requirement)} (weight ${m.weight})`;
      return `<span class="cs ok ${m.implied_by ? 'imp' : ''}" title="${why}">✓ ${esc(m.skill)}${m.weak ? ' · practise' : ''}${m.implied_by ? ' · via ' + esc(m.implied_by) : ''}</span>`;
    }).join('');
    return `<details class="card job" ${j.rank <= 3 ? 'open' : ''}>
      <summary><span class="rk">#${j.rank}</span>
        <span class="jt"><span><b>${esc(j.title)}</b> <span class="badge b-brand">${esc(j.area)}</span></span>
          <span class="muted jl">${esc(j.label)} · must-haves ${j.must_have} · ${j.matched_weight}/${j.total_weight} points</span></span>
        <span class="pct ${pctClass(j.percent)}">${j.percent}%</span></summary>
      <div class="jb">
        <div class="progress"><i class="${pctClass(j.percent)}" style="width:${j.percent}%"></i></div>
        <p class="muted" style="margin:.7rem 0 0">${esc(j.summary)}</p>
        <div class="jh">Skills you have (${j.matched.length})</div><div class="chips">${have}</div>
        ${groups.length ? groups.map(([pr, list]) => `<div class="jh">Missing · ${pr} (${list.length})</div>
          <div class="chips">${list.map(m => `<button class="cs miss ${PCLS[pr]}" data-act="quick-skill" data-name="${esc(m.skill)}" title="${esc(m.hint)} Click to add it if you already know it.">+ ${esc(m.requirement)} <i>+${m.gain}%</i></button>`).join('')}</div>`).join('')
          : '<div class="jh">🎉 You meet every requirement for this role.</div>'}
        ${(j.links || []).length ? `<div class="jh">Find this job</div><div class="chips">${j.links.map(l => `<a class="btn btn-sm" href="${esc(l.url)}" target="_blank" rel="noopener noreferrer">${esc(l.site)} ↗</a>`).join('')}</div>` : ''}
      </div></details>`;
  }

  function topRolesCard() {
    const jobs = S.recommendations.jobs.slice(0, 3);
    return `<div class="card" style="margin-bottom:1.2rem"><div class="head" style="margin-bottom:.6rem"><h3 style="margin:0">🎯 Your best-fit roles</h3>
      <button class="btn btn-sm" data-tab="jobs">See all matches</button></div>
      ${jobs.map(j => `<div class="todo" style="display:block"><div style="display:flex;justify-content:space-between;font-weight:600"><span>${esc(j.title)}</span><span class="pct-sm ${pctClass(j.percent)}">${j.percent}%</span></div>
        <div class="progress" style="margin-top:.3rem"><i class="${pctClass(j.percent)}" style="width:${j.percent}%"></i></div></div>`).join('')
        || '<p class="muted" style="margin:0">Add a few skills and we will rank the roles that fit you.</p>'}</div>`;
  }

  // ---- views
  const VIEWS = {
    overview() {
      const c = S.completeness, a = S.ats, p = S.profile;
      const verified = S.certificates.filter(x => x.status === 'verified').length;
      return `
      <div class="head"><div><h2>Hi ${esc(p.full_name.split(' ')[0] || 'there')} 👋</h2>
        <div class="muted">Complete your dashboard and your resume and portfolio build themselves.</div></div>
        <button class="btn btn-primary" data-tab="output">✨ See my resume & portfolio</button></div>
      <div class="stats">
        <div class="card stat"><span class="muted">Profile complete</span><b>${c.percent}%</b><div class="progress"><i style="width:${c.percent}%"></i></div></div>
        <div class="card stat"><span class="muted">Resume (ATS) score</span><b>${a.score}<small class="muted">/100</small></b><div class="progress"><i style="width:${a.score}%"></i></div></div>
        <div class="card stat"><span class="muted">Certificates verified</span><b>${verified}<small class="muted">/${S.certificates.length}</small></b></div>
        <div class="card stat"><span class="muted">Portfolio visits</span><b>${p.views}</b></div>
      </div>
      ${topRolesCard()}
      <div class="card"><h3>${c.missing.length ? 'Next steps' : '🎉 Your profile is complete'}</h3>
        ${c.missing.map(m => `<div class="todo"><span>${esc(m.text)} <span class="badge b-brand">+${m.weight}%</span></span><button class="btn btn-sm" data-tab="${m.tab}">Go</button></div>`).join('') || '<p class="muted">Everything is filled in. Share your portfolio link!</p>'}
      </div>`;
    },

    profile() {
      const p = S.profile;
      const f = (k, l, extra = '') => `<div class="field"><label for="p_${k}">${l}</label><input class="input" id="p_${k}" name="${k}" value="${esc(p[k])}" ${extra}></div>`;
      return `
      <div class="head"><h2>Profile</h2></div>
      <div class="card" style="margin-bottom:1rem"><div class="item" style="align-items:center">
        <div style="display:flex;gap:1rem;align-items:center">
          ${p.photo ? `<img class="photo" src="/files/photo/${S.user.id}?v=${Date.now()}" alt="Your photo">` : `<div class="photo">${esc((p.full_name[0] || '?').toUpperCase())}</div>`}
          <div><b>Profile photo</b><div class="hint">PNG or JPG, up to 2 MB. Shown on resume and portfolio.</div></div></div>
        <div class="actions"><label class="btn btn-sm" style="margin:0">Upload<input type="file" id="photoIn" accept="image/png,image/jpeg" class="sr"></label>
          ${p.photo ? '<button class="btn btn-sm btn-danger" data-act="photo-del">Remove</button>' : ''}</div></div></div>
      <form class="card" id="profileForm">
        <div class="row">${f('full_name', 'Full name', 'required maxlength=80')}${f('headline', 'Headline', 'placeholder="Final-year CSE student | Full-stack developer" maxlength=120')}</div>
        <div class="row">${f('phone', 'Phone', 'placeholder="+91 98765 43210"')}${f('location', 'Location', 'placeholder="Coimbatore, India"')}</div>
        <div class="field"><label for="p_summary">Professional summary</label>
          <textarea class="input" id="p_summary" name="summary" maxlength="900" placeholder="Leave empty and we'll write one for you from your details.">${esc(p.summary)}</textarea>
          <div class="hint">Empty = auto-generated from your education, skills, projects and certificates.</div></div>
        <div class="row">${f('linkedin', 'LinkedIn', 'placeholder="linkedin.com/in/you"')}${f('github', 'GitHub', 'placeholder="github.com/you"')}${f('website', 'Website', 'placeholder="yoursite.com"')}</div>
        <hr style="border:0;border-top:1px solid var(--line);margin:1.2rem 0">
        <div class="row">
          <div class="field"><label for="p_slug">Portfolio URL</label>
            <div style="display:flex;align-items:center;gap:.3rem"><span class="muted">/u/</span><input class="input" id="p_slug" name="slug" value="${esc(p.slug)}" required pattern="[a-z0-9][a-z0-9\\-]{2,39}"></div></div>
          <div class="field"><label for="p_theme">Portfolio theme</label>
            <select class="input" id="p_theme" name="theme">${S.themes.map(t => `<option ${p.theme === t ? 'selected' : ''}>${t}</option>`).join('')}</select></div>
          <div class="field"><label for="p_tpl">Default resume template</label>
            <select class="input" id="p_tpl" name="resume_template">${S.templates.map(t => `<option ${p.resume_template === t ? 'selected' : ''}>${t}</option>`).join('')}</select></div>
        </div>
        <label style="display:flex;gap:.6rem;align-items:center;font-weight:500"><input type="checkbox" name="is_public" ${p.is_public ? 'checked' : ''}> Make my portfolio public (anyone with the link can view it)</label>
        <div style="margin-top:1.2rem"><button class="btn btn-primary">Save profile</button></div>
      </form>`;
    },

    certificates() {
      const badge = c => c.status === 'verified' ? '<span class="badge b-ok">✓ Verified</span>'
        : c.status === 'rejected' ? '<span class="badge b-bad">Rejected</span>' : '<span class="badge b-warn">Pending review</span>';
      return `
      <div class="head"><div><h2>Certificates</h2><div class="muted">Upload the file; an admin verifies it and a ✓ appears on your portfolio.</div></div>
        <button class="btn btn-primary" data-act="cert-add">+ Upload certificate</button></div>
      <div class="list">${S.certificates.map(c => `
        <div class="card item"><div>
          <h4>${esc(c.title)} ${badge(c)}</h4>
          <p>${esc([c.issuer, c.issue_date].filter(Boolean).join(' · '))}</p>
          ${c.admin_note ? `<p><b>Reviewer note:</b> ${esc(c.admin_note)}</p>` : ''}
          <p><a href="/files/certificate/${c.id}" target="_blank" rel="noopener">View file (${esc(c.original_name)})</a>
          ${c.credential_url ? ` · <a href="${esc(c.credential_url)}" target="_blank" rel="noopener">Credential link</a>` : ''}</p></div>
          <div class="actions"><button class="btn btn-sm" data-act="cert-edit" data-id="${c.id}">Edit</button>
          <button class="btn btn-sm btn-danger" data-act="cert-del" data-id="${c.id}">Delete</button></div></div>`).join('')
        || '<div class="card empty">No certificates yet. Upload your first one.</div>'}</div>`;
    },

    jobs() {
      const R = S.recommendations;
      if (!R.skill_count) return `<div class="head"><h2>🎯 Job Matches</h2></div>
        <div class="card empty">Add your skills and we'll rank the roles that fit you best.<br><br>
        <button class="btn btn-primary" data-act="add" data-s="skills">+ Add skill</button></div>`;
      return `<div class="head"><div><h2>🎯 Job Matches</h2>
        <div class="muted">Calculated from your ${S.sections.skills.length} skills. It updates the moment you change them.</div></div>
        <button class="btn btn-primary" data-act="add" data-s="skills">+ Add skill</button></div>
      ${R.unrecognized.length ? `<div class="card" style="margin-bottom:1rem"><span class="muted">Not in our job catalog yet, so they don't affect matching:</span> ${R.unrecognized.map(esc).join(', ')}</div>` : ''}
      ${R.learn_next.length ? `<div class="card" style="margin-bottom:1rem"><h3>📚 Learn next</h3>
        <div class="muted" style="margin:-.3rem 0 .6rem">Skills that move you closest to your strongest roles.</div>
        ${R.learn_next.map(l => `<div class="todo"><div><b>${esc(l.skill)}</b><div class="muted" style="font-size:13px">${esc(l.hint)}</div>
          <div class="chips" style="margin-top:.35rem">${l.roles.map(r => `<span class="badge b-ok">${esc(r.title)} +${r.gain}%</span>`).join('')}</div></div>
          <button class="btn btn-sm" data-act="quick-skill" data-name="${esc(l.skill)}">I know this</button></div>`).join('')}</div>` : ''}
      <div class="list">${R.jobs.map(jobCard).join('')}</div>`;
    },

    output() {
      const p = S.profile, a = S.ats, url = `${location.origin}/u/${p.slug}`;
      return `
      <div class="head"><div><h2>Resume & Portfolio</h2><div class="muted">Generated live from your dashboard - edit anything and it updates.</div></div></div>
      <div class="card" style="margin-bottom:1rem">
        <h3>Your resume</h3>
        <div class="chips" style="margin-bottom:1rem">${S.templates.map(t => `<button class="chip ${previewTpl === t ? 'on' : ''}" data-act="tpl" data-t="${t}">${t[0].toUpperCase() + t.slice(1)}</button>`).join('')}
          <a class="btn btn-sm btn-primary" href="/resume/${previewTpl}" target="_blank" rel="noopener">Open / Download PDF</a></div>
        <iframe class="preview" title="Resume preview" src="/resume/${previewTpl}?embed=1"></iframe>
        <div class="hint">In the full view press <b>Download PDF</b> (or Ctrl/Cmd+P) and choose "Save as PDF".</div>
      </div>
      <div class="row">
        <div class="card"><h3>Your portfolio</h3>
          <p class="muted">${p.is_public ? '🟢 Public' : '🔒 Private - only you can see it'} · theme <b>${esc(p.theme)}</b> · ${p.views} visits</p>
          <input class="input" readonly value="${esc(url)}" id="plink" style="margin-bottom:.7rem">
          <div class="actions"><a class="btn btn-sm btn-primary" href="/u/${esc(p.slug)}" target="_blank" rel="noopener">Open portfolio</a>
            <button class="btn btn-sm" data-act="copy">Copy link</button>
            <button class="btn btn-sm" data-tab="profile">Change theme</button></div></div>
        <div class="card"><h3>Resume score: ${a.score}/100</h3><div class="progress" style="margin-bottom:.8rem"><i style="width:${a.score}%"></i></div>
          ${a.tips.map(t => `<div class="todo"><span>💡 ${esc(t)}</span></div>`).join('') || '<p class="muted">Excellent - this resume is ATS-friendly.</p>'}</div>
      </div>`;
    },
  };

  // generic list sections
  Object.keys(DEFS).forEach(id => {
    VIEWS[id] = () => {
      const d = DEFS[id];
      return `<div class="head"><h2>${d.icon} ${d.title}</h2><button class="btn btn-primary" data-act="add" data-s="${id}">+ ${d.add}</button></div>
      <div class="list">${S.sections[id].map(r => {
        const [t, sub] = d.row(r);
        return `<div class="card item"><div><h4>${id === 'skills' ? `${esc(t)} <span class="stars">${'★'.repeat(r.level)}${'☆'.repeat(5 - r.level)}</span>` : esc(t)}</h4>${sub ? `<p>${esc(sub)}</p>` : ''}</div>
          <div class="actions"><button class="btn btn-sm" data-act="edit" data-s="${id}" data-id="${r.id}">Edit</button>
          <button class="btn btn-sm btn-danger" data-act="del" data-s="${id}" data-id="${r.id}">Delete</button></div></div>`;
      }).join('') || `<div class="card empty">Nothing here yet. ${esc(d.add)} to get started.</div>`}</div>`;
    };
  });

  // ---- modal
  const dlg = $('#dlg'), dlgForm = $('#dlgForm');
  function field(f, val) {
    const id = 'd_' + f.k, v = val ?? '';
    let input;
    if (f.type === 'textarea') input = `<textarea class="input" id="${id}" name="${f.k}" placeholder="${esc(f.ph || '')}" ${f.req ? 'required' : ''}>${esc(v)}</textarea>`;
    else if (f.type === 'level') input = `<select class="input" id="${id}" name="${f.k}">${[1,2,3,4,5].map(n => `<option value="${n}" ${+v === n || (!v && n === 3) ? 'selected' : ''}>${LEVELS[n]}</option>`).join('')}</select>`;
    else if (f.type === 'select') input = `<select class="input" id="${id}" name="${f.k}">${f.opts.map(o => `<option ${v === o ? 'selected' : ''}>${o}</option>`).join('')}</select>`;
    else input = `<input class="input" id="${id}" name="${f.k}" value="${esc(v)}" placeholder="${esc(f.ph || '')}" ${f.req ? 'required' : ''} ${f.list ? 'list="skillvocab" autocomplete="off"' : ''}>`
      + (f.list ? `<datalist id="skillvocab">${S.skill_vocab.map(s => `<option value="${esc(s)}">`).join('')}</datalist>` : '');
    return `<div class="field"><label for="${id}">${esc(f.l)}${f.req ? ' *' : ''}</label>${input}${f.list ? '<div class="hint">Pick from the suggestions so we can match it to job requirements.</div>' : ''}</div>`;
  }
  function openDialog(title, fieldsHtml, onSubmit, okLabel = 'Save') {
    dlgForm.innerHTML = `<h3>${esc(title)}</h3>${fieldsHtml}<div class="dlg-foot"><button type="button" class="btn" id="dlgCancel">Cancel</button><button class="btn btn-primary" id="dlgOk">${okLabel}</button></div>`;
    $('#dlgCancel').onclick = () => dlg.close();
    dlgForm.onsubmit = async e => {
      e.preventDefault();
      const btn = $('#dlgOk'); btn.disabled = true;
      try { await onSubmit(new FormData(dlgForm)); dlg.close(); await load(); }
      catch (ex) { toast(ex.message, true); }
      btn.disabled = false;
    };
    dlg.showModal();
    const first = dlgForm.querySelector('input,textarea,select'); if (first) first.focus();
  }

  const CERT_FIELDS = [
    { k: 'title', l: 'Certificate title', req: 1, ph: 'AWS Cloud Practitioner' },
    { k: 'issuer', l: 'Issued by', ph: 'Amazon Web Services' },
    { k: 'issue_date', l: 'Issue date', ph: '2026-05 (YYYY-MM)' },
    { k: 'credential_url', l: 'Credential URL (optional)', ph: 'https://…' }];

  function itemDialog(section, row, prefill = {}) {
    const d = DEFS[section];
    openDialog(`${row ? 'Edit' : 'Add'} ${d.title.toLowerCase().replace(/s$/, '')}`,
      d.fields.map(f => field(f, row ? row[f.k] : prefill[f.k])).join(''),
      async fd => {
        const body = Object.fromEntries(fd.entries());
        if (row) await api('PUT', `/api/${section}/${row.id}`, body); else await api('POST', `/api/${section}`, body);
        toast('Saved ✓');
      });
  }

  // ---- events
  document.addEventListener('click', async e => {
    const t = e.target.closest('[data-tab],[data-act],#menu');
    if (!t) return;
    if (t.id === 'menu') return $('#side').classList.toggle('open');
    if (t.dataset.tab) { tab = t.dataset.tab; location.hash = tab; return render(); }
    const { act, s, id } = t.dataset;
    try {
      if (act === 'add') itemDialog(s);
      else if (act === 'edit') itemDialog(s, S.sections[s].find(r => r.id == id));
      else if (act === 'quick-skill') itemDialog('skills', null, { name: t.dataset.name });
      else if (act === 'del') { if (confirm('Delete this entry?')) { await api('DELETE', `/api/${s}/${id}`); toast('Deleted'); await load(); } }
      else if (act === 'cert-add') openDialog('Upload certificate',
        CERT_FIELDS.map(f => field(f)).join('') +
        `<div class="field"><label for="d_file">Certificate file * <span class="muted">(PDF, PNG or JPG, max 5 MB)</span></label><input class="input" id="d_file" type="file" name="file" accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg" required></div>`,
        async fd => { await api('POST', '/api/certificates', fd); toast('Uploaded - pending review'); }, 'Upload');
      else if (act === 'cert-edit') { const c = S.certificates.find(r => r.id == id);
        openDialog('Edit certificate', CERT_FIELDS.map(f => field(f, c[f.k])).join('') +
          '<p class="hint">Changing the title or issuer sends it back for re-verification.</p>',
          async fd => { await api('PUT', `/api/certificates/${id}`, Object.fromEntries(fd.entries())); toast('Saved ✓'); }); }
      else if (act === 'cert-del') { if (confirm('Delete this certificate and its file?')) { await api('DELETE', `/api/certificates/${id}`); toast('Deleted'); await load(); } }
      else if (act === 'photo-del') { await api('DELETE', '/api/photo'); toast('Photo removed'); await load(); }
      else if (act === 'tpl') { previewTpl = t.dataset.t; render(); }
      else if (act === 'copy') { await navigator.clipboard.writeText($('#plink').value); toast('Link copied ✓'); }
    } catch (ex) { toast(ex.message, true); }
  });

  document.addEventListener('submit', async e => {
    if (e.target.id !== 'profileForm') return;
    e.preventDefault();
    const fd = new FormData(e.target), body = Object.fromEntries(fd.entries());
    body.is_public = fd.has('is_public');
    try { await api('PUT', '/api/profile', body); toast('Profile saved ✓'); await load(); }
    catch (ex) { toast(ex.message, true); }
  });

  document.addEventListener('change', async e => {
    if (e.target.id !== 'photoIn' || !e.target.files[0]) return;
    const fd = new FormData(); fd.append('file', e.target.files[0]);
    try { await api('POST', '/api/photo', fd); toast('Photo updated ✓'); await load(); }
    catch (ex) { toast(ex.message, true); }
  });

  window.addEventListener('hashchange', () => { tab = location.hash.slice(1) || 'overview'; if (S) render(); });
  load().catch(ex => { $('#view').innerHTML = `<div class="alert">${esc(ex.message)}</div>`; });
})();
