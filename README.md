# 课堂即时投票与签到工具

一个轻量的课堂互动工具，两大功能：

1. **投票**：老师创建单选题，学生手机扫码即投，大屏实时柱状图。
2. **签到**：学生填写 Name + N Number 完成签到，老师可导出名单 CSV。

## 功能

**投票**
- ✅ 老师创建单选题投票（2–8 个选项）
- ✅ 自动生成二维码 + 投票码，学生扫码即投
- ✅ 大屏实时柱状图（每 2 秒刷新）
- ✅ 学生用「简单昵称」参与，Cookie 防重复，支持改票
- ✅ 开放 / 关闭投票、删除投票

**签到**
- ✅ 老师创建签到 session（可自定义标题）
- ✅ 学生英文界面填写 **Name + N Number** 签到
- ✅ 同一 N Number 重复签到会更新而非重复添加
- ✅ 大屏实时显示签到名单（每 3 秒刷新）
- ✅ 一键**导出 CSV** 名单（带时间戳，Excel 友好）
- ✅ 开放 / 关闭签到、删除签到

**通用**
- ✅ 多轮记录：首页保留投票 + 签到历史
- ✅ 响应式界面，手机 / 平板 / 大屏通用

## 快速开始

```bash
cd classroom-vote
pip3 install -r requirements.txt
python3 app.py
```

启动后浏览器打开 **http://localhost:8080**

> 让同 Wi-Fi 下的学生访问 `http://<老师电脑的局域网IP>:8080` 即可投票（已默认监听 `0.0.0.0`）。
> 用 `ipconfig getifaddr en0`（或 en1）可查到本机局域网 IP。

### ⚠️ 端口说明（macOS 用户必读）

macOS 12+ 默认占用 **5000** 端口（AirPlay 隔空播放接收器），所以本工具**默认用 8080**。
若启动时提示「端口已被占用」，换一个端口即可：

```bash
python3 app.py --port 8000
```

也可以去 `系统设置 → 通用 → 隔空播放与接力` 关闭「隔空播放接收器」来释放 5000。

## 使用流程

```
老师 (电脑/大屏)                  学生 (手机)
─────────────                    ──────────
1. 首页创建投票
   ↓ 生成二维码 + 6位投票码
2. 投影二维码           ──扫码──>  打开投票页
                                  输入昵称 + 选答案
3. 大屏实时柱状图  <──自动刷新2s──  提交完成
4. 可关闭 / 删除投票
```

## API 一览

**投票**

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/polls` | 创建投票 `{question, options}` |
| GET  | `/api/polls/<id>` | 获取投票与结果 |
| POST | `/api/polls/<id>/vote` | 投票 `{nickname, option}` |
| POST | `/api/polls/<id>/close` | 切换开/关 |
| DELETE | `/api/polls/<id>` | 删除投票 |
| GET  | `/api/polls/<id>/qrcode.png` | 二维码图片 |

**签到**

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/checkins` | 创建签到 `{title}` |
| GET  | `/api/checkins/<id>` | 获取签到详情与名单 |
| POST | `/api/checkins/<id>/join` | 学生签到 `{name, n_number}` |
| POST | `/api/checkins/<id>/close` | 切换开/关 |
| DELETE | `/api/checkins/<id>` | 删除签到 |
| GET  | `/api/checkins/<id>/export.csv` | 导出名单 CSV |
| GET  | `/api/checkins/<id>/qrcode.png` | 签到二维码 |

## 目录结构

```
classroom-vote/
├── app.py                 # Flask 后端（投票 + 签到 + 内存存储 + 二维码）
├── requirements.txt       # Flask + qrcode + gunicorn
├── render.yaml            # Render 一键部署配置
├── README.md
├── static/
│   ├── style.css          # 响应式样式 + 柱状图 + 签到名单表
│   └── app.js             # 创建/投票/签到/轮询/图表渲染
└── templates/
    ├── base.html          # 公共框架
    ├── index.html         # 首页（创建投票+签到 + 历史）
    ├── host.html          # 投票大屏结果页
    ├── vote.html          # 学生投票页
    ├── checkin_host.html  # 签到大屏页（英文）
    ├── checkin_join.html  # 学生签到页（英文）
    └── error.html         # 错误页
```

---

## 部署到 Render（免费，获得公网网址）

本地运行只能在同一 Wi-Fi 内访问；部署到 Render 后，学生**任何网络**都能访问一个固定公网网址（如 `https://classroom-vote.onrender.com`）。

### 步骤（约 10 分钟）

**1. 把代码推到 GitHub**

先在 GitHub 新建一个仓库（如 `classroom-vote`），然后：

```bash
cd classroom-vote
git remote add origin https://github.com/<你的用户名>/classroom-vote.git
git push -u origin main     # 或 master，视你的默认分支
```

> 还没有仓库？在 https://github.com/new 创建，**不要**勾选 README/gitignore（本仓库已有）。

**2. 在 Render 创建服务**

1. 打开 https://render.com → 注册/登录（可用 GitHub 账号）
2. 点 **New +** → **Blueprint**
3. 选择刚才的 GitHub 仓库
4. Render 会自动读取 `render.yaml`，配置已就绪：
   - **Start Command**: `gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4`
   - **Plan**: Free
5. 点 **Apply** → 等待构建（首次约 2–3 分钟）
6. 构建完成后，顶部会显示公网网址，例如：
   `https://classroom-vote.onrender.com`

**3. 课堂使用**

- 老师：浏览器打开上面的公网网址 → 创建投票/签到
- 学生：扫描二维码（自动指向公网网址），任何网络都能访问 ✅

### Render 免费档注意事项

- **冷启动**：免费档 15 分钟无访问会休眠，下次访问需等 ~30 秒唤醒。课堂前提前打开一次即可。
- **内存存储**：Render 重新部署或服务重启后数据会清空（本工具数据存内存）。每节课重新创建即可。
- 流量超额免费额度会暂停服务当月，但课堂量级远用不完。

> 也可在 Render 直接用 **New → Web Service**（手动配置），跳过 Blueprint——但用 `render.yaml` 更省事。

---

## 说明与限制

- **数据存内存**：进程重启后清空，适合一节课内的即时使用。
- **运行参数**：`python3 app.py --port 8080 --host 0.0.0.0`
- **Python**：需 3.7+，依赖 Flask、qrcode。
- **端口占用**：启动时会检测端口，冲突时给出明确提示并退出，换端口即可。
