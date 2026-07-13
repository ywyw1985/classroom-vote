/* =========================================================================
   课堂即时投票工具 - 前端逻辑
   ========================================================================= */
(function () {
  "use strict";

  /* ---------- 工具函数 ---------- */
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $all(sel, root) { return Array.from((root || document).querySelectorAll(sel)); }

  async function api(url, opts) {
    opts = opts || {};
    opts.headers = Object.assign({ "Content-Type": "application/json" }, opts.headers || {});
    const res = await fetch(url, opts);
    let data = null;
    try { data = await res.json(); } catch (e) { /* ignore */ }
    if (!res.ok) {
      throw new Error((data && data.error) || ("请求失败 (" + res.status + ")"));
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

  /* 转义 HTML，避免 XSS */
  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  /* ---------- 渲染柱状图（共享） ---------- */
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
     页面 1: 首页 - 创建投票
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
      if (optCount >= 8) { alert("最多 8 个选项"); return; }
      optCount++;
      const row = document.createElement("div");
      row.className = "option-row";
      row.innerHTML =
        '<span class="num"></span>' +
        '<input type="text" name="option" placeholder="选项 ' + optCount + '" maxlength="60">' +
        '<button type="button" class="btn subtle sm" aria-label="删除">✕</button>';
      row.querySelector(".btn").addEventListener("click", function () {
        if (optCount <= 2) { alert("至少保留 2 个选项"); return; }
        row.remove(); optCount--; renumber();
      });
      optsWrap.appendChild(row);
      renumber();
      if (focus) row.querySelector("input").focus();
    }

    $("#addOption").addEventListener("click", function () { addOption(true); });
    // 初始已有 2 个，标记序号
    renumber();

    form.addEventListener("submit", async function (e) {
      e.preventDefault();
      const question = $("#question").value.trim();
      const options = $all('input[name="option"]', form)
        .map(function (i) { return i.value.trim(); })
        .filter(Boolean);

      if (!question) { banner($("#msg"), "warn", "请输入投票题目"); return; }
      if (options.length < 2) { banner($("#msg"), "warn", "至少填写 2 个选项"); return; }

      const btn = $("#submitBtn");
      btn.disabled = true; btn.textContent = "创建中...";
      try {
        const data = await api("/api/polls", {
          method: "POST",
          body: JSON.stringify({ question: question, options: options })
        });
        window.location.href = "/host/" + data.id;
      } catch (err) {
        banner($("#msg"), "warn", err.message);
        btn.disabled = false; btn.textContent = "创建投票";
      }
    });
  }

  /* ===================================================================
     页面 2: 老师大屏页 - 实时结果
     =================================================================== */
  function initHostPage() {
    const root = $("#hostRoot");
    if (!root) return;
    const pollId = root.dataset.pollId;
    const chartEl = $("#chart");
    const totalEl = $("#totalVotes");
    const closedEl = $("#closedTag");
    const toggleBtn = $("#toggleBtn");

    async function refresh() {
      try {
        const data = await api("/api/polls/" + pollId);
        $("#question").textContent = data.question;
        totalEl.textContent = data.total_votes;
        renderChart(chartEl, data.results, data.total_votes);
        if (data.closed) {
          closedEl.className = "tag closed";
          closedEl.textContent = "已关闭";
          toggleBtn.textContent = "重新开放";
          if ($("#liveDot")) $("#liveDot").style.display = "none";
        } else {
          closedEl.className = "tag open";
          closedEl.textContent = "进行中";
          toggleBtn.textContent = "关闭投票";
          if ($("#liveDot")) $("#liveDot").style.display = "";
        }
      } catch (e) {
        /* 网络抖动，下次再试 */
      }
    }

    toggleBtn.addEventListener("click", async function () {
      try {
        await api("/api/polls/" + pollId + "/close", { method: "POST" });
        refresh();
      } catch (err) { alert(err.message); }
    });

    const delBtn = $("#deleteBtn");
    if (delBtn) delBtn.addEventListener("click", async function () {
      if (!confirm("确认删除此投票？不可恢复。")) return;
      try {
        await api("/api/polls/" + pollId, { method: "DELETE" });
        window.location.href = "/";
      } catch (err) { alert(err.message); }
    });

    $("#copyUrl").addEventListener("click", function () {
      const url = $("#voteUrl").textContent;
      navigator.clipboard.writeText(url).then(function () {
        banner($("#msg"), "success", "链接已复制到剪贴板");
      }).catch(function () {
        window.prompt("请手动复制：", url);
      });
    });

    refresh();
    setInterval(refresh, 2000); // 每 2 秒轮询
  }

  /* ===================================================================
     页面 3: 学生投票页
     =================================================================== */
  function initVotePage() {
    const root = $("#voteRoot");
    if (!root) return;
    const pollId = root.dataset.pollId;
    const myOption = parseInt(root.dataset.myOption, 10);
    const myName = root.dataset.myName;
    const formEl = $("#voteForm");
    const resultEl = $("#voteResult");
    const closedMsg = $("#closedMsg");

    let selected = null;
    let pollData = null;

    async function refresh() {
      try {
        pollData = await api("/api/polls/" + pollId);
        if (pollData.closed) {
          closedMsg.style.display = "";
          closedMsg.innerHTML = '<div class="banner info">投票已结束，以下是最终结果：</div>';
          showResults();
        }
      } catch (e) { /* ignore */ }
    }

    function showResults() {
      const data = pollData;
      $("#voteTitle").textContent = data.question;
      resultEl.innerHTML =
        '<div class="stats"><div>共收到 <b>' + data.total_votes + '</b> 票</div></div>' +
        '<div class="chart" id="chart"></div>';
      renderChart($("#chart"), data.results, data.total_votes);
    }

    function showVoted(optionIdx) {
      const optText = pollData ? pollData.options[optionIdx] : "";
      $("#voteTitle").textContent = "投票成功！";
      formEl.style.display = "none";
      resultEl.innerHTML =
        '<div class="voted-state">' +
        '  <div class="check">✓</div>' +
        '  <p>你选择了 <b>' + esc(optText) + '</b></p>' +
        '  <p class="muted">可点击下方按钮修改你的选择</p>' +
        "</div>" +
        '<div class="actions"><button class="btn ghost" id="changeBtn">修改选择</button></div>' +
        '<hr style="border:none;border-top:1px solid var(--border);margin:20px 0">' +
        '<h2>实时结果</h2>' +
        '<div class="stats"><div>共收到 <b id="totalVotes">0</b> 票</div></div>' +
        '<div class="chart" id="chart"></div>';
      $("#changeBtn").addEventListener("click", function () {
        formEl.style.display = "";
        resultEl.innerHTML = "";
        $("#voteTitle").textContent = pollData.question;
      });
    }

    /* 选项点击高亮 + 单选 */
    $all(".vote-option", formEl).forEach(function (opt) {
      opt.addEventListener("click", function () {
        $all(".vote-option", formEl).forEach(function (o) {
          o.classList.remove("selected");
          o.querySelector("input").checked = false;
        });
        opt.classList.add("selected");
        opt.querySelector("input").checked = true;
        selected = parseInt(opt.dataset.index, 10);
      });
    });

    formEl.addEventListener("submit", async function (e) {
      e.preventDefault();
      const nickname = $("#nickname").value.trim();
      if (!nickname) { banner($("#msg"), "warn", "请输入昵称"); return; }
      if (selected === null) { banner($("#msg"), "warn", "请选择一个选项"); return; }

      const btn = $("#voteBtn");
      btn.disabled = true; btn.textContent = "提交中...";
      try {
        await api("/api/polls/" + pollId + "/vote", {
          method: "POST",
          body: JSON.stringify({ nickname: nickname, option: selected })
        });
        await refresh();
        showVoted(selected);
      } catch (err) {
        banner($("#msg"), "warn", err.message);
        btn.disabled = false; btn.textContent = "提交投票";
      }
    });

    /* 已投过票则直接展示结果 */
    if (!isNaN(myOption) && myOption >= 0 && myName) {
      refresh().then(function () { showVoted(myOption); });
    } else {
      refresh();
    }
    setInterval(refresh, 2000);
  }

  /* ===================================================================
     首页: 创建签到
     =================================================================== */
  function initCheckinCreate() {
    const form = $("#checkinForm");
    if (!form) return;
    form.addEventListener("submit", async function (e) {
      e.preventDefault();
      const title = $("#ciTitle").value.trim();
      const btn = $("#ciCreateBtn");
      btn.disabled = true; btn.textContent = "创建中...";
      try {
        const data = await api("/api/checkins", {
          method: "POST", body: JSON.stringify({ title: title })
        });
        window.location.href = "/checkin/host/" + data.id;
      } catch (err) {
        banner($("#msg"), "warn", err.message);
        btn.disabled = false; btn.textContent = "创建签到";
      }
    });
  }

  /* ===================================================================
     老师签到大屏页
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
        banner($("#msg"), "success", "链接已复制");
      }).catch(function () { window.prompt("请手动复制：", url); });
    });

    refresh();
    setInterval(refresh, 3000); // 每 3 秒刷新
  }

  /* ===================================================================
     学生签到页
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

  /* ---------- 启动 ---------- */
  document.addEventListener("DOMContentLoaded", function () {
    initCreatePage();
    initCheckinCreate();
    initHostPage();
    initVotePage();
    initCheckinHost();
    initCheckinJoin();
  });
})();
