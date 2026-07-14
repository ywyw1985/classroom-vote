/* =========================================================================
   Classroom Instant Poll Tool v2 - Frontend Logic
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
    var b = el.querySelector(".banner");
    if (b && type !== "info") setTimeout(function () {
      if (b.parentNode) b.parentNode.removeChild(b);
    }, 4000);
  }

  /* Escape HTML to prevent XSS */
  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  /* Format seconds to MM:SS or HH:MM:SS */
  function formatTime(totalSec) {
    if (totalSec <= 0) return "--";
    var h = Math.floor(totalSec / 3600);
    var m = Math.floor((totalSec % 3600) / 60);
    var s = totalSec % 60;
    if (h > 0) {
      return h + ":" + String(m).padStart(2, "0") + ":" + String(s).padStart(2, "0");
    }
    return m + ":" + String(s).padStart(2, "0");
  }

  /* ---------- Render Bar Chart (shared) ---------- */
  function renderChart(container, results, total) {
    var max = Math.max.apply(null, results.map(function (r) { return r.count; }).concat([1]));
    var lead = results.reduce(function (acc, r) {
      if (r.count > acc.max) { acc.max = r.count; acc.idx = r.index; }
      return acc;
    }, { max: -1, idx: -1 });

    container.innerHTML = results.map(function (r) {
      var pct = total > 0 ? Math.round(r.count * 100 / total) : 0;
      var widthPct = (r.count / max) * 100;
      var leadCls = (r.count > 0 && r.index === lead.idx) ? " lead" : "";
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
     Page 1: Home - Quick Join
     =================================================================== */
  function initQuickJoin() {
    var form = $("#quickJoinForm");
    if (!form) return;
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var code = $("#joinCode").value.trim().toLowerCase();
      if (!code) return;
      // Try as poll code first, then check-in code
      window.location.href = "/?code=" + code;
    });
  }

  /* ===================================================================
     Page 1: Home - Advanced Poll Creation
     =================================================================== */
  function initCreatePage() {
    var form = $("#createForm");
    if (!form) return;

    var optsWrap = $("#optionsWrap");
    var optCount = 2;

    function renumber() {
      $all(".option-row .num", optsWrap).forEach(function (n, i) {
        n.textContent = String.fromCharCode(65 + i);
      });
    }

    function addOption(focus) {
      if (optCount >= 10) { banner($("#msg"), "warn", "Maximum 10 options"); return; }
      optCount++;
      var row = document.createElement("div");
      row.className = "option-row";
      row.innerHTML =
        '<span class="num"></span>' +
        '<input type="text" name="option" placeholder="Option ' + optCount + '" maxlength="60">' +
        '<button type="button" class="btn subtle sm" aria-label="Remove">&#x2715;</button>';
      row.querySelector(".btn").addEventListener("click", function () {
        if (optCount <= 2) { banner($("#msg"), "warn", "Keep at least 2 options"); return; }
        row.remove(); optCount--; renumber();
      });
      optsWrap.appendChild(row);
      renumber();
      if (focus) row.querySelector("input").focus();
    }

    $("#addOption").addEventListener("click", function () { addOption(true); });
    renumber();

    // Toggle password field
    var pwCheckbox = $("#requiresPassword");
    var pwField = $("#passwordField");
    if (pwCheckbox && pwField) {
      pwCheckbox.addEventListener("change", function () {
        pwField.style.display = pwCheckbox.checked ? "block" : "none";
      });
    }

    form.addEventListener("submit", async function (e) {
      e.preventDefault();
      var question = $("#question").value.trim();
      var options = $all('input[name="option"]', form)
        .map(function (i) { return i.value.trim(); })
        .filter(Boolean);

      if (!question) { banner($("#msg"), "warn", "Please enter a question"); return; }
      if (options.length < 2) { banner($("#msg"), "warn", "At least 2 options required"); return; }

      var pollType = ($("#pollType").value || "single");
      var durationMin = parseInt($("#duration").value) || 0;
      var anonymous = $("#anonymous").checked;
      var requiresPassword = $("#requiresPassword").checked;
      var password = $("#pollPassword").value.trim();

      if (requiresPassword && !password) {
        banner($("#msg"), "warn", "Please enter a password for this poll");
        return;
      }

      var btn = $("#submitBtn");
      btn.disabled = true; btn.textContent = "Creating...";
      try {
        var data = await api("/api/polls", {
          method: "POST",
          body: JSON.stringify({
            question: question,
            options: options,
            poll_type: pollType,
            duration_seconds: durationMin * 60,
            anonymous: anonymous,
            requires_password: requiresPassword,
            password: password
          })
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
    var root = $("#hostRoot");
    if (!root) return;
    var pollId = root.dataset.pollId;
    var chartEl = $("#chart");
    var totalEl = $("#totalVotes");
    var tagEl = $("#closedTag");
    var toggleBtn = $("#toggleBtn");
    var liveDot = $("#liveDot");
    var timerDisplay = $("#timerDisplay");
    var pollData = null;

    async function refresh() {
      try {
        pollData = await api("/api/polls/" + pollId);
        totalEl.textContent = pollData.total_votes;

        // Update status tag
        if (pollData.closed) {
          tagEl.className = "tag closed";
          tagEl.textContent = "Closed";
          liveDot.style.background = "#9ca3af";
          liveDot.style.animation = "none";
        } else if (pollData.expired) {
          tagEl.className = "tag closed";
          tagEl.textContent = "Expired";
          liveDot.style.background = "#9ca3af";
          liveDot.style.animation = "none";
        } else {
          tagEl.className = "tag open";
          tagEl.textContent = "Active";
          liveDot.style.background = "#10b981";
          liveDot.style.animation = "pulse 1.5s infinite";
        }

        // Update toggle button text
        toggleBtn.textContent = pollData.closed ? "Reopen Poll" : "Close Poll";

        // Render chart
        renderChart(chartEl, pollData.results, pollData.total_votes);

        // Countdown timer
        if (pollData.duration_seconds && !pollData.closed && !pollData.expired) {
          var elapsed = Math.floor(Date.now() / 1000) - pollData.created_at;
          var remaining = pollData.duration_seconds - elapsed;
          if (remaining <= 0) {
            timerDisplay.textContent = "Expired";
            timerDisplay.style.color = "var(--danger)";
          } else {
            timerDisplay.textContent = "⏱ " + formatTime(remaining) + " remaining";
            timerDisplay.style.color = remaining < 60 ? "var(--danger)" : "var(--primary)";
          }
        } else if (pollData.expired) {
          timerDisplay.textContent = "⏱ Expired";
          timerDisplay.style.color = "var(--danger)";
        } else {
          timerDisplay.textContent = "";
        }
      } catch (e) { /* ignore */ }
    }

    toggleBtn.addEventListener("click", async function () {
      try { await api("/api/polls/" + pollId + "/close", { method: "POST" }); refresh(); }
      catch (err) { banner($("#msg"), "warn", err.message); }
    });

    $("#deleteBtn").addEventListener("click", async function () {
      if (!confirm("Delete this poll? This cannot be undone.")) return;
      try { await api("/api/polls/" + pollId, { method: "DELETE" }); window.location.href = "/"; }
      catch (err) { banner($("#msg"), "warn", err.message); }
    });

    $("#copyCode").addEventListener("click", function () {
      var code = $("#pollCode").textContent;
      navigator.clipboard.writeText(code).then(function () {
        banner($("#msg"), "success", "Poll code copied!");
      }).catch(function () { window.prompt("Copy manually:", code); });
    });

    $("#copyUrl").addEventListener("click", function () {
      var url = $("#voteUrl").textContent;
      navigator.clipboard.writeText(url).then(function () {
        banner($("#msg"), "success", "Link copied!");
      }).catch(function () { window.prompt("Copy manually:", url); });
    });

    refresh();
    setInterval(refresh, 3000);
  }

  /* ===================================================================
     Page 3: Student Vote Page
     =================================================================== */
  function initVotePage() {
    var root = $("#voteRoot");
    if (!root) return;
    var pollId = root.dataset.pollId;
    var pollType = root.dataset.pollType || "single";
    var anonymous = root.dataset.anonymous === "true";
    var form = $("#voteForm");
    var msgEl = $("#msg");
    var resultEl = $("#voteResult");
    var closedMsg = $("#closedMsg");
    var myOpt = parseInt(root.dataset.myOption) || -1;
    var myName = root.dataset.myName || "";

    // Pre-select if already voted
    if (myOpt >= 0) {
      $all('input[name="option"]', form).forEach(function (inp) {
        if (parseInt(inp.value) === myOpt) inp.checked = true;
      });
    }

    // Highlight selected options (works for both radio and checkbox)
    $all('.vote-option', form).forEach(function (el) {
      var idx = parseInt(el.dataset.index);
      if (idx === myOpt) el.classList.add("selected");
      el.addEventListener("click", function () {
        if (pollType === "single") {
          $all('.vote-option', form).forEach(function (o) { o.classList.remove("selected"); });
        }
        el.classList.add("selected");
        el.querySelector("input").checked = !el.querySelector("input").checked;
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
        var data = await api("/api/polls/" + pollId);
        if (data.closed || data.expired) {
          closedMsg.style.display = "";
          closedMsg.innerHTML = '<div class="banner info">' +
            (data.expired ? "This poll has expired." : "This poll is now closed.") + '</div>';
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

      // Gather selections
      var selectedInputs = $all('input[name="option"]:checked', form);
      var selections = [];
      selectedInputs.forEach(function (inp) {
        selections.push(parseInt(inp.value));
      });

      if (pollType === "single" && selections.length === 0) {
        banner(msgEl, "warn", "Please select an option"); return;
      }
      if (pollType === "multi" && selections.length === 0) {
        banner(msgEl, "warn", "Please select at least one option"); return;
      }
      if (!anonymous && !myName) {
        var nick = $("#nickname").value.trim();
        if (!nick) { banner(msgEl, "warn", "Please enter a nickname"); return; }
        myName = nick;
      }

      var btn = $("#voteBtn");
      btn.disabled = true; btn.textContent = "Submitting...";
      try {
        await api("/api/polls/" + pollId + "/vote", {
          method: "POST",
          body: JSON.stringify({
            nickname: anonymous ? "" : myName,
            selections: selections
          })
        });
        // Show success
        form.style.display = "none";
        var displayName = anonymous ? "Anonymous" : myName;
        resultEl.innerHTML =
          '<div class="card">' +
          '  <div class="voted-state">' +
          '    <div class="check">&#10003;</div>' +
          '    <p>Thanks, <b>' + esc(displayName) + '</b>! Your vote is recorded.</p>' +
          '    <p class="muted">You can change your vote anytime before the poll closes.</p>' +
          '  </div>' +
          '</div>';
        // Then show results
        var data = await api("/api/polls/" + pollId);
        resultEl.innerHTML =
          '<div class="card">' +
          '  <div class="voted-state">' +
          '    <div class="check">&#10003;</div>' +
          '    <p>Thanks, <b>' + esc(displayName) + '</b>! Your vote is recorded.</p>' +
          '  </div>' +
          '  <div class="stats">' +
          '    <div>Total: <b>' + data.total_votes + '</b> votes</div>' +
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
    var form = $("#checkinForm");
    if (!form) return;

    form.addEventListener("submit", async function (e) {
      e.preventDefault();
      var title = $("#ciTitle").value.trim() || "Class Check-in";
      var btn = $("#ciCreateBtn");
      btn.disabled = true; btn.textContent = "Creating...";
      try {
        var data = await api("/api/checkins", {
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
    var root = $("#ciHostRoot");
    if (!root) return;
    var ciId = root.dataset.ciId;
    var body = $("#ciBody");
    var countEl = $("#ciCount");
    var tagEl = $("#ciStatusTag");
    var toggleBtn = $("#ciToggleBtn");
    var absentCard = $("#absentCard");
    var absentList = $("#absentList");
    var rosterResult = $("#rosterResult");

    async function refresh() {
      try {
        var data = await api("/api/checkins/" + ciId);
        countEl.textContent = data.count;

        if (data.attendees.length === 0) {
          body.innerHTML = '<tr class="empty-row"><td colspan="4" class="center muted">' +
            "No one has checked in yet. Share the QR code with students.</td></tr>";
        } else {
          body.innerHTML = data.attendees.map(function (a, i) {
            var t = new Date(a.at * 1000);
            var ts = t.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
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

        // Absent list
        if (data.roster && data.roster.length > 0 && data.absent && data.absent.length > 0) {
          absentCard.style.display = "block";
          absentList.innerHTML = '<ul style="list-style:none;padding:0;margin:0">' +
            data.absent.map(function (name) {
              return '<li style="padding:6px 0;border-bottom:1px solid var(--border)">' + esc(name) + '</li>';
            }).join("") + '</ul>';
        } else if (data.roster && data.roster.length > 0 && (!data.absent || data.absent.length === 0)) {
          absentCard.style.display = "block";
          absentList.innerHTML = '<p class="muted" style="margin:0">Everyone has checked in! &#127881;</p>';
        } else {
          absentCard.style.display = "none";
        }
      } catch (e) { /* ignore */ }
    }

    toggleBtn.addEventListener("click", async function () {
      try { await api("/api/checkins/" + ciId + "/close", { method: "POST" }); refresh(); }
      catch (err) { banner($("#msg"), "warn", err.message); }
    });

    $("#ciDeleteBtn").addEventListener("click", async function () {
      if (!confirm("Delete this check-in? This cannot be undone.")) return;
      try { await api("/api/checkins/" + ciId, { method: "DELETE" }); window.location.href = "/"; }
      catch (err) { banner($("#msg"), "warn", err.message); }
    });

    // Copy code
    $("#ciCopyCode").addEventListener("click", function () {
      var code = ciId;
      navigator.clipboard.writeText(code).then(function () {
        banner($("#msg"), "success", "Code copied!");
      }).catch(function () { window.prompt("Copy manually:", code); });
    });

    // Copy URL
    $("#ciCopyUrl").addEventListener("click", function () {
      var url = $("#ciJoinUrl").textContent;
      navigator.clipboard.writeText(url).then(function () {
        banner($("#msg"), "success", "Link copied!");
      }).catch(function () { window.prompt("Copy manually:", url); });
    });

    // Roster import
    var rosterForm = $("#rosterForm");
    if (rosterForm) {
      rosterForm.addEventListener("submit", async function (e) {
        e.preventDefault();
        var file = $("#rosterFile").files[0];
        if (!file) { banner(rosterResult, "warn", "Please select a CSV file"); return; }

        var btn = $("#rosterUploadBtn");
        btn.disabled = true; btn.textContent = "Uploading...";
        try {
          var fd = new FormData();
          fd.append("roster", file);
          var res = await fetch("/api/checkins/" + ciId + "/roster", {
            method: "POST",
            body: fd
          });
          var data = await res.json();
          if (!res.ok) throw new Error(data.error || "Upload failed");
          banner(rosterResult, "success", "Imported " + data.imported + " students from roster.");
          refresh();
        } catch (err) {
          banner(rosterResult, "warn", err.message);
        } finally {
          btn.disabled = false; btn.textContent = "Import Roster";
        }
      });
    }

    refresh();
    setInterval(refresh, 3000);
  }

  /* ===================================================================
     Student Check-in Page
     =================================================================== */
  function initCheckinJoin() {
    var root = $("#ciJoinRoot");
    if (!root) return;
    var ciId = root.dataset.ciId;
    var form = $("#ciJoinForm");
    var closedMsg = $("#ciClosedMsg");
    var rosterSelect = $("#ciRosterSelect");
    var manualToggle = $("#ciManualToggle");
    var manualFields = $("#manualFields");

    // Roster dropdown: pre-fill name and N number
    if (rosterSelect) {
      rosterSelect.addEventListener("change", function () {
        var val = this.value;
        if (val) {
          var parts = val.split("|");
          $("#ciName").value = parts[0] || "";
          $("#ciNNumber").value = parts[1] || "";
          if (manualToggle) manualToggle.checked = false;
          if (manualFields) manualFields.style.display = "none";
        } else {
          if (manualToggle) manualToggle.checked = true;
          if (manualFields) manualFields.style.display = "block";
        }
      });

      // Manual toggle
      if (manualToggle) {
        manualToggle.addEventListener("change", function () {
          if (manualFields) {
            manualFields.style.display = this.checked ? "block" : "none";
          }
          if (!this.checked && rosterSelect) {
            rosterSelect.value = "";
          }
        });
      }
    }

    async function checkStatus() {
      try {
        var data = await api("/api/checkins/" + ciId);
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
      var name = $("#ciName").value.trim();
      var n_number = $("#ciNNumber").value.trim();
      if (!name) { banner($("#msg"), "warn", "Please enter your name"); return; }
      if (!n_number) { banner($("#msg"), "warn", "Please enter your N Number"); return; }

      var btn = $("#ciJoinBtn");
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
          '  <div class="check">&#10003;</div>' +
          '  <p>Thank you, <b>' + esc(name) + '</b>. You are checked in.</p>' +
          '  <p class="muted">N Number: ' + esc(n_number) + "</p>" +
          '</div>';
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
    initQuickJoin();
    initCreatePage();
    initCheckinCreate();
    initHostPage();
    initVotePage();
    initCheckinHost();
    initCheckinJoin();
  });
})();
