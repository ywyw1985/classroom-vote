# 课堂即时投票工具

一个轻量的课堂互动工具：老师创建单选题，学生用手机扫码即可投票，结果在大屏实时更新柱状图。

## 功能

- ✅ 老师创建单选题投票（2–8 个选项）
- ✅ 自动生成二维码 + 投票码，学生扫码即投
- ✅ 大屏实时柱状图（每 2 秒刷新）
- ✅ 学生用「简单昵称」参与，Cookie 防重复，支持改票
- ✅ 多轮投票：首页保留历史投票记录
- ✅ 开放 / 关闭投票、删除投票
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

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/polls` | 创建投票 `{question, options}` |
| GET  | `/api/polls/<id>` | 获取投票与结果 |
| POST | `/api/polls/<id>/vote` | 投票 `{nickname, option}` |
| POST | `/api/polls/<id>/close` | 切换开/关 |
| DELETE | `/api/polls/<id>` | 删除投票 |
| GET  | `/api/polls/<id>/qrcode.png` | 二维码图片 |

## 目录结构

```
classroom-vote/
├── app.py                 # Flask 后端（路由 + API + 内存存储）
├── requirements.txt
├── README.md
├── static/
│   ├── style.css          # 响应式样式 + 柱状图
│   └── app.js             # 创建/投票/轮询/图表渲染
└── templates/
    ├── base.html          # 公共框架
    ├── index.html         # 首页（创建 + 历史）
    ├── host.html          # 老师大屏结果页
    ├── vote.html          # 学生投票页
    └── error.html         # 错误页
```

## 说明与限制

- **数据存内存**：进程重启后投票清空，适合一节课内的即时使用。
- **运行参数**：`python3 app.py --port 8080 --host 0.0.0.0`
- **Python**：需 3.7+，依赖 Flask、qrcode。
- **端口占用**：启动时会检测端口，冲突时给出明确提示并退出，换端口即可。
