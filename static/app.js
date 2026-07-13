/* =========================================================================
   Classroom Instant Poll Tool - Frontend Logic
   ========================================================================= */
(function () {
  "use strict";

  /* ---------- Utility Functions ---------- */
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $all(sel, root) { return Array.from((root || document).querySelectorAll(sel)); }

  async function api(url, opts) {
    opts = opts || {};
    opts.headers = Object.assign({ "Content-Type": "application/json" }, opts.headers || {});
    const res = await fetch(url, opts);
    let data = null;
    try { data = await res.json(); } catch (e) { /* ignore */ }
    if (!res.ok) {
      throw new Error((data && data.error) || ("Request failed (" + res.status + ")"));
    }
    return data;
  }

  function banner(el, type, msg) {
    el.innerHTML = '<div class="banner ' + type + '">' + msg + "</div>";
    const b = el.querySelector(".banner");
    if (b && type !== "info") setTimeout(function () {
      if (b.parentNode) b.parentNode.removeChild(b);
    }, 3000);
  }

  /* Escape HTML to prevent XSS */
  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  /* ---------- Render Bar Chart (shared) ---------- */
  function renderChart(container, results, total) {
    const max = Math.max.apply(null, results.map(function (r) { return r.count; }).concat([1]));
    const lead = results.reduce(function (acc, r) {
      if (r.count > acc.max) { acc.max = r.count; acc.idx = r.index; }
      return acc;
    }, { max: -1, idx: -1 });

    container.innerHTML = results.map(function (r) {
      const pct = total > 0 ? Math.round(r.count * 100 / total) : 0;
      const widthPct = (r.count / max) * 100;
      const leadCls = (r.count > 0 && r.index === lead.idx) ? " lead" : "";
      return (
        '<div class="bar-row' + leadCls + '">' +
        '  <div class="bar-label">' +
        '    <span>' + esc(r.text) + '</span>' +
        '    <span class="pct">' + pct + '%</span>' +
        "  </div>" +
        '  <div class="bar-track">' +
        '    <div class="bar-fill" style="width:' + widthPct + '%">' + r.count + "</div>" +
        "  </div>" +
        "</div>"
      );
    }).join("");
  }

  /* ===================================================================
     Page 1: Home - Create Poll
     =================================================================== */
  function initCreatePage() {
    const form = $("#createForm");
    if (!form) return;

    const optsWrap = $("#optionsWrap");
    let optCount = 2;

    function renumber() {
      $all(".option-row .num", optsWrap).forEach(function (n, i) {
        n.textContent = String.fromCharCode(65 + i); // A, B, C...
      });
    }
    function addOption(focus) {
      if (optCount >= 8) { alert("Maximum 8 options"); return; }
      optCount++;
      const row = document.createElement("div");
      row.className = "option-row";
      row.innerHTML =
        '<span class="num"></span>' +
        '<input type="text" name="option" placeholder="Option ' + optCount + '" maxlength="60">' +
        '<button type="button" class="btn subtle sm" aria-label="Remove">✕</button>';
      row.querySelector(".btn").addEventListener("click", function () {
        if (optCount <= 2) { alert("Keep at least 2 options"); return; }
        row.remove(); optCount--; renumber();
      });
      optsWrap.appendChild(row);
      renumber();
      if (focus) row.querySelector("input").focus();
    }

    $("#addOption").addEventListener("click", function () { addOption(true); });
    // Initial 2 options, set labels
    renumber();

    form.addEventListener("submit", async function (e) {
      e.preventDefault();
      const question = $("#question").value.trim();
      const options = $all('input[name="option"]', form)
        .map(function (i) { return i.value.trim(); })
        .filter(Boolean);

      if (!question) { banner($("#msg"), "warn", "Please enter a question"); return; }
      if (options.length < 2) { banner($("#msg"), "warn", "At least 2 options required"); return; }

      const btn = $("#submitBtn");
      btn.disabled = true; btn.textContent = "Creating...";
      try {
        const data = await api("/api/polls", {
          method: "POST",
          body: JSON.stringify({ question: question, options: options })
        });
        window.location.href = "/host/" + data.id;
      } catch (err) {
        banner($("#msg"), "warn", err.message);
        btn.disabled = false; btn.textContent = "Create Poll";
      }
    });
  }

  /* ===================================================================
     Page 2: Teacher Dashboard - Live Results
     =================================================================== */
  function initHostPage() {
    const root = $("#hostRoot");
    if (!root) return;
    const pollId = root.dataset.pollId;
    const chartEl = $("#chart");
    const totalEl = $("#totalVotes");
    const tagEl = $("#closedTag");
    const toggleBtn = $("#toggleBtn");
    let isOpen = true;

    async function refresh() {
      try {
        const data = await api("/api/polls/" + pollId);
        totalEl.textContent = data.total_votes;
        renderChart(chartEl, data.results, data.total_votes);

        if (data.closed) {
          tagEl.className = "tag closed";
          tagEl.textContent = "Closed";
          toggleBtn.textContent = "Reopen";
          isOpen = false;
        } else {
          tagEl.className = "tag open";
          tagEl.textContent = "Active";
          toggleBtn.textContent = "Close Poll";
          isOpen = true;
        }
      } catch (e) { /* ignore */ }
    }

    toggleBtn.addEventListener("click", async function () {
      try {
        await api("/api/polls/" + pollId + "/close", { method: "POST" });
        refresh();
      } catch (err) { alert(err.message); }
    });

    $("#deleteBtn").addEventListener("click", async function () {
      if (!confirm("Delete this poll? This cannot be undone.")) return;
      try {
        await api("/api/polls/" + pollId, { method: "DELETE" });
        window.location.href = "/";
      } catch (err) { alert(err.message); }
    });

    $("#copyUrl").addEventListener("click", function () {
      const url = $("#voteUrl").textContent;
      navigator.clipboard.writeText(url).then(function () {
        banner($("#msg"), "success", "Link copied!");
      }).catch(function () { window.prompt("Copy manually:", url); });
    });

    refresh();
    setInterval(refresh, 2000); // Refresh every 2 seconds
  }

  /* ===================================================================
     Page 3: Student Vote Page
     =================================================================== */
  function initVotePage() {
    const root = $("#voteRoot");
    if (!root) return;
    const pollId = root.dataset.pollId;
    const form = $("#voteForm");
    const msgEl = $("#msg");
    const resultEl = $("#voteResult");
    const closedMsg = $("#closedMsg");
    const myOpt = parseInt(root.dataset.myOption) || -1;
    const myName = root.dataset.myName || "";

    // Pre-select saved option
    if (myOpt >= 0) {
      const radios = $all('input[name="option"]', form);
      if (radios[myOpt]) radios[myOpt].checked = true;
    }

    // Highlight selected option
    $all('.vote-option', form).forEach(function (el) {
      const idx = parseInt(el.dataset.index);
      if (idx === myOpt) el.classList.add("selected");
      el.addEventListener("click", function () {
        $all('.vote-option', form).forEach(function (o) { o.classList.remove("selected"); });
        el.classList.add("selected");
        el.querySelector("input").checked = true;
      });
    });

    async function showResults(data) {
      resultEl.innerHTML =
        '<div class="card">' +
        '  <h2>Results</h2>' +
        '  <div class="stats">' +
        '    <div>Total: <b>' + data.total_votes + '</b> votes</div>' +
        (myOpt >= 0 ? '<div>Your vote: <b>' + esc(data.options[myOpt]) + '</b></div>' : '') +
        '  </div>' +
        '  <div class="chart" id="voteChart"></div>' +
        '</div>';
      renderChart($("#voteChart"), data.results, data.total_votes);
    }

    async function checkStatus() {
      try {
        const data = await api("/api/polls/" + pollId);
        if (data.closed) {
          closedMsg.style.display = "";
          closedMsg.innerHTML = '<div class="banner info">This poll is now closed.</div>';
          form.style.display = "none";
          if (myOpt >= 0) showResults(data);
        } else {
          closedMsg.style.display = "none";
          if (myOpt >= 0) showResults(data);
        }
      } catch (e) { /* ignore */ }
    }

    form.addEventListener("submit", async function (e) {
      e.preventDefault();
      const nickname = $("#nickname").value.trim();
      const selected = $('input[name="option"]:checked', form);
      const option = selected ? parseInt(selected.value) : -1;

      if (!nickname) { banner(msgEl, "warn", "Please enter a nickname"); return; }
      if (option < 0) { banner(msgEl, "warn", "Please select an option"); return; }

      const btn = $("#voteBtn");
      btn.disabled = true; btn.textContent = "Submitting...";
      try {
        await api("/api/polls/" + pollId + "/vote", {
          method: "POST",
          body: JSON.stringify({ nickname: nickname, option: option })
        });
        // Show success
        form.style.display = "none";
        resultEl.innerHTML =
          '<div class="card">' +
          '  <div class="voted-state">' +
          '    <div class="check">✓</div>' +
          '    <p>Thanks, <b>' + esc(nickname) + '</b>! Your vote is recorded.</p>' +
          '    <p class="muted">You can change your vote anytime before the poll closes.</p>' +
          '  </div>' +
          '</div>';
        // Then show results
        const data = await api("/api/polls/" + pollId);
        resultEl.innerHTML =
          '<div class="card">' +
          '  <div class="voted-state">' +
          '    <div class="check">✓</div>' +
          '    <p>Thanks, <b>' + esc(nickname) + '</b>! Your vote is recorded.</p>' +
          '  </div>' +
          '  <div class="stats">' +
          '    <div>Total: <b>' + data.total_votes + '</b> votes</div>' +
          '    <div>Your vote: <b>' + esc(data.options[option]) + '</b></div>' +
          '  </div>' +
          '  <div class="chart" id="voteChart"></div>' +
          '</div>';
        renderChart($("#voteChart"), data.results, data.total_votes);
      } catch (err) {
        banner(msgEl, "warn", err.message);
        btn.disabled = false; btn.textContent = "Submit Vote";
      }
    });

    checkStatus();
    setInterval(checkStatus, 3000);
  }

  /* ===================================================================
     Page 4: Home - Create Check-in
     =================================================================== */
  function initCheckinCreate() {
    const form = $("#checkinForm");
    if (!form) return;

    form.addEventListener("submit", async function (e) {
      e.preventDefault();
      const title = $("#ciTitle").value.trim() || "Class Check-in";
      const btn = $("#ciCreateBtn");
      btn.disabled = true; btn.textContent = "Creating...";
      try {
        const data = await api("/api/checkins", {
          method: "POST", body: JSON.stringify({ title: title })
        });
        window.location.href = "/checkin/host/" + data.id;
      } catch (err) {
        banner($("#msg"), "warn", err.message);
        btn.disabled = false; btn.textContent = "Create Check-in";
      }
    });
  }

  /* ===================================================================
     Teacher Check-in Dashboard
     =================================================================== */
  function initCheckinHost() {
    const root = $("#ciHostRoot");
    if (!root) return;
    const ciId = root.dataset.ciId;
    const body = $("#ciBody");
    const countEl = $("#ciCount");
    const tagEl = $("#ciStatusTag");
    const toggleBtn = $("#ciToggleBtn");

    async function refresh() {
      try {
        const data = await api("/api/checkins/" + ciId);
        countEl.textContent = data.count;
        if (data.attendees.length === 0) {
          body.innerHTML = '<tr class="empty-row"><td colspan="4" class="center muted">' +
            "No one has checked in yet. Share the QR code with students.</td></tr>";
        } else {
          body.innerHTML = data.attendees.map(function (a, i) {
            const t = new Date(a.at * 1000);
            const ts = t.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
            return "<tr><td>" + (i + 1) + "</td><td>" + esc(a.name) +
              '</td><td class="mono">' + esc(a.n_number) +
              '</td><td class="muted">' + ts + "</td></tr>";
          }).join("");
        }
        if (data.closed) {
          tagEl.className = "tag closed";
          tagEl.textContent = "Closed";
          toggleBtn.textContent = "Reopen";
        } else {
          tagEl.className = "tag open";
          tagEl.textContent = "Open";
          toggleBtn.textContent = "Close check-in";
        }
      } catch (e) { /* ignore */ }
    }

    toggleBtn.addEventListener("click", async function () {
      try { await api("/api/checkins/" + ciId + "/close", { method: "POST" }); refresh(); }
      catch (err) { alert(err.message); }
    });

    $("#ciDeleteBtn").addEventListener("click", async function () {
      if (!confirm("Delete this check-in? This cannot be undone.")) return;
      try { await api("/api/checkins/" + ciId, { method: "DELETE" }); window.location.href = "/"; }
      catch (err) { alert(err.message); }
    });

    $("#ciCopyUrl").addEventListener("click", function () {
      const url = $("#ciJoinUrl").textContent;
      navigator.clipboard.writeText(url).then(function () {
        banner($("#msg"), "success", "Link copied!");
      }).catch(function () { window.prompt("Copy manually:", url); });
    });

    refresh();
    setInterval(refresh, 3000); // Refresh every 3 seconds
  }

  /* ===================================================================
     Student Check-in Page
     =================================================================== */
  function initCheckinJoin() {
    const root = $("#ciJoinRoot");
    if (!root) return;
    const ciId = root.dataset.ciId;
    const form = $("#ciJoinForm");
    const closedMsg = $("#ciClosedMsg");

    async function checkStatus() {
      try {
        const data = await api("/api/checkins/" + ciId);
        if (data.closed) {
          closedMsg.style.display = "";
          closedMsg.innerHTML = '<div class="banner info">This check-in is now closed.</div>';
        } else {
          closedMsg.style.display = "none";
        }
      } catch (e) { /* ignore */ }
    }

    form.addEventListener("submit", async function (e) {
      e.preventDefault();
      const name = $("#ciName").value.trim();
      const n_number = $("#ciNNumber").value.trim();
      if (!name) { banner($("#msg"), "warn", "Please enter your name"); return; }
      if (!n_number) { banner($("#msg"), "warn", "Please enter your N Number"); return; }

      const btn = $("#ciJoinBtn");
      btn.disabled = true; btn.textContent = "Checking in...";
      try {
        await api("/api/checkins/" + ciId + "/join", {
          method: "POST",
          body: JSON.stringify({ name: name, n_number: n_number })
        });
        form.style.display = "none";
        $("#ciJoinTitle").textContent = "Checked in!";
        $("#ciDone").innerHTML =
          '<div class="voted-state">' +
          '  <div class="check">✓</div>' +
          "  <p>Thank you, <b>" + esc(name) + "</b>. You are checked in.</p>" +
          '  <p class="muted">N Number: ' + esc(n_number) + "</p>" +
          "</div>";
      } catch (err) {
        banner($("#msg"), "warn", err.message);
        btn.disabled = false; btn.textContent = "Check In";
      }
    });

    checkStatus();
    setInterval(checkStatus, 3000);
  }

  /* ---------- Init ---------- */
  document.addEventListener("DOMContentLoaded", function () {
    initCreatePage();
    initCheckinCreate();
    initHostPage();
    initVotePage();
    initCheckinHost();
    initCheckinJoin();
  });
})();
