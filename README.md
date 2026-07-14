# Classroom Instant Poll & Check-in Tool

A full-featured classroom engagement tool with polls and attendance tracking.

## Features

### Polls
- ✅ **Single-choice and multi-select** polls
- ✅ **Anonymous voting** mode toggle
- ✅ **Password-protected** polls
- ✅ **Countdown timer** with auto-expire
- ✅ QR code + 6-digit poll code for quick student access
- ✅ Real-time bar chart results on teacher dashboard (auto-refreshes every 3s)
- ✅ Students can change their vote before the poll closes
- ✅ Open/close/delete polls

### Check-in
- ✅ Students enter **Name + N Number** to check in
- ✅ **Class roster import** from CSV for absent detection
- ✅ Real-time attendee list with timestamps
- ✅ **Absent student list** auto-detected after roster import
- ✅ One-click **CSV export** (Excel-friendly)
- ✅ Open/close/delete check-in sessions

### General
- ✅ SQLite persistence across restarts
- ✅ Teacher password protection for admin pages
- ✅ Responsive design — works on phones, tablets, and desktops
- ✅ Sticky navigation bar with login/logout/settings
- ✅ Quick poll code entry on home page
- ✅ Deployable on [Render](https://render.com)

## Quick Start (Local)

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Run the app
python3 app.py

# 3. Open http://localhost:8080 in your browser
```

> Students on the same Wi-Fi can access `http://<your-IP>:8080` to vote.

### ⚠️ Port Note (macOS Users)

macOS 12+ occupies **port 5000** by default (AirPlay Receiver). This tool uses **8080** by default.

If you see a port conflict, use a different port:

```bash
python3 app.py --port 8081
```

## How It Works

```
Teacher (computer/big screen)        Student (phone)
─────────────────────────────        ─────────────────
1. Create a poll on home page
   → Choose single/multi-select
   → Set anonymous, password, timer options
   ↓ Generate QR code + 6-digit poll code
2. Project QR code           ──scan──>  Open poll page
                                    Enter nickname (or anonymous) + select answer
3. Big screen shows results  <──auto──  Submit (bar chart updates every 3s)
4. Close / delete poll when done
```

## Poll Options Explained

| Option | Description |
|--------|-------------|
| **Poll Type** | `Single Choice` (radio buttons) or `Multi-Select` (checkboxes) |
| **Anonymous** | Hide student names from results |
| **Password Required** | Students must enter a password before voting |
| **Duration** | Auto-close after X minutes (0 = unlimited) |

## Check-in with Roster

1. Create a check-in session
2. Upload a CSV with columns: `Name, N Number`
3. The system tracks who has checked in
4. An absent student list is shown automatically
5. Students can check in with just Name + N Number

## API Reference

### Polls

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/polls` | Create poll `{question, options, poll_type, duration_seconds, anonymous, requires_password, password}` |
| GET | `/api/polls/<id>` | Get poll and results |
| POST | `/api/polls/<id>/vote` | Vote `{nickname, selections}` |
| POST | `/api/polls/<id>/close` | Toggle open/close |
| DELETE | `/api/polls/<id>` | Delete poll (requires auth) |
| GET | `/api/polls/<id>/qrcode.png` | QR code image |
| GET | `/api/polls/<id>/export.csv` | Export results as CSV |

### Check-in

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/checkins` | Create check-in `{title}` |
| GET | `/api/checkins/<id>` | Get check-in details, roster, and absent list |
| POST | `/api/checkins/<id>/join` | Student check-in `{name, n_number}` |
| POST | `/api/checkins/<id>/close` | Toggle open/close |
| DELETE | `/api/checkins/<id>` | Delete check-in (requires auth) |
| POST | `/api/checkins/<id>/roster` | Upload roster CSV |
| GET | `/api/checkins/<id>/qrcode.png` | QR code image |
| GET | `/api/checkins/<id>/export.csv` | Export attendee list as CSV |

### Authentication

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/auth/check` | Check auth status |
| POST | `/api/auth/login` | Login `{password}` |

## Project Structure

```
├── app.py                 # Flask backend (SQLite, polls, check-ins, auth)
├── requirements.txt       # Python dependencies
├── render.yaml            # Render deployment config
├── static/
│   ├── style.css          # Responsive styles + nav bar + charts
│   └── app.js             # Frontend logic (polls, check-ins, timers, roster)
├── templates/
│   ├── base.html          # Base template with navigation bar
│   ├── index.html         # Home page (create polls/check-ins, history, quick join)
│   ├── host.html          # Teacher poll results dashboard
│   ├── vote.html          # Student poll page (single/multi-select)
│   ├── vote_password.html # Password entry for protected polls
│   ├── checkin_host.html  # Teacher check-in dashboard (roster, absent list)
│   ├── checkin_join.html  # Student check-in page (roster dropdown)
│   ├── login.html         # Teacher login page
│   ├── settings.html      # Password management
│   └── error.html         # Error page
└── README.md
```

## Deployment on Render

### Steps

1. **Push to GitHub**
   ```bash
   git add .
   git commit -m "v2: full-featured polls with SQLite, auth, and check-in"
   git push origin main
   ```

2. **Deploy on Render**
   - Go to [dashboard.render.com](https://dashboard.render.com)
   - Click **New** → **Blueprint**
   - Connect your GitHub repo
   - Click **Apply**

3. **Set Teacher Password**
   - Visit your deployed URL
   - Click **Teacher Login** → **Settings**
   - Set a password to protect the admin dashboard

### Notes
- **SQLite persistence**: Data is stored in `data/polls.db` and survives restarts
- **Cold start**: Starter/free tier may sleep. Open the page once before class (~30s wake-up)
- **Health check**: The `/health` endpoint reports active poll and check-in counts
