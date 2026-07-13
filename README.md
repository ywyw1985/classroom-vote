# Classroom Instant Poll & Check-in Tool

A lightweight classroom engagement tool with two features:

1. **Polls**: Teachers create single-choice polls. Students scan a QR code to vote, with real-time bar chart results displayed on screen.
2. **Check-in**: Students enter Name + N Number to check in. Teachers can export the attendee list as CSV.

## Features

### Polls
- ✅ Teachers create single-choice polls (2–8 options)
- ✅ Auto-generates QR code + poll code for students to scan
- ✅ Real-time bar chart results on teacher dashboard (refreshes every 2s)
- ✅ Students vote with a simple nickname (Cookie-based deduplication, vote changes allowed)
- ✅ Open/close polls, delete polls

### Check-in
- ✅ Teachers create check-in sessions (customizable title)
- ✅ Students fill in **Name + N Number** on the check-in page
- ✅ Duplicate N Number updates the record instead of creating a duplicate
- ✅ Real-time attendee list on teacher dashboard (refreshes every 3s)
- ✅ One-click **CSV export** (with timestamps, Excel-friendly)
- ✅ Open/close check-in sessions, delete sessions

### General
- ✅ Multiple sessions: home page retains poll + check-in history
- ✅ Responsive design works on desktop and mobile
- ✅ Deployable on [Render](https://render.com) for public access

## Quick Start (Local)

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Run the app
python3 app.py

# 3. Open http://localhost:8080 in your browser
```

> Students on the same Wi-Fi can access `http://<teacher-IP>:8080` to vote.

### ⚠️ Port Note (macOS Users)

macOS 12+ occupies **port 5000** by default (AirPlay Receiver), so this tool uses **8080** by default.

If you see a port conflict, use a different port:

```bash
python3 app.py --port 8081
```

You can also disable AirPlay Receiver in **System Settings → General → AirDrop & Handoff**.

## How It Works

```
Teacher (computer/big screen)        Student (phone)
─────────────────────────────        ─────────────────
1. Create a poll on home page
   ↓ Generate QR code + 6-digit poll code
2. Project QR code           ──scan──>  Open poll page
                                    Enter nickname + select answer
3. Big screen shows results  <──auto──  Submit (refreshes every 2s)
   (bar chart updates)
4. Close / delete poll when done
```

## API Reference

### Polls

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/polls` | Create poll `{question, options}` |
| GET | `/api/polls/<id>` | Get poll and results |
| POST | `/api/polls/<id>/vote` | Vote `{nickname, option}` |
| POST | `/api/polls/<id>/close` | Toggle open/close |
| DELETE | `/api/polls/<id>` | Delete poll |
| GET | `/api/polls/<id>/qrcode.png` | QR code image |

### Check-in

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/checkins` | Create check-in `{title}` |
| GET | `/api/checkins/<id>` | Get check-in details and attendee list |
| POST | `/api/checkins/<id>/join` | Student check-in `{name, n_number}` |
| POST | `/api/checkins/<id>/close` | Toggle open/close |
| DELETE | `/api/checkins/<id>` | Delete check-in |
| GET | `/api/checkins/<id>/export.csv` | Export attendee list as CSV |
| GET | `/api/checkins/<id>/qrcode.png` | QR code image |

## Project Structure

```
├── app.py                 # Flask backend (polls + check-in + in-memory storage + QR codes)
├── requirements.txt       # Python dependencies
├── render.yaml            # Render deployment config
├── static/
│   ├── style.css          # Responsive styles + bar chart + attendee table
│   └── app.js             # Create/poll/check-in/polling/chart rendering logic
├── templates/
│   ├── base.html          # Base template
│   ├── index.html         # Home page (create poll + check-in + history)
│   ├── host.html          # Teacher results page
│   ├── vote.html          # Student poll page
│   ├── checkin_host.html  # Teacher check-in dashboard (English)
│   ├── checkin_join.html  # Student check-in page (English)
│   └── error.html         # Error page
└── README.md
```

## Deployment on Render

Local runs only work on the same Wi-Fi. Deploying to Render gives students a public URL (e.g. `https://classroom-vote.onrender.com`) accessible from **any network**.

### Steps

1. **Push to GitHub**
   ```bash
   git add .
   git commit -m "i18n: translate all Chinese text to English"
   git push origin main     # or master, depending on your default branch
   ```

   > New repo? Create one at https://github.com/new, **do not** check README/gitignore (this repo already has them).

2. **Create a service on Render**
   - Go to [dashboard.render.com](https://dashboard.render.com)
   - Click **New** → **Public & Private Web Services**
   - Connect your GitHub repo
   - Configure:
     - **Name**: `classroom-vote`
     - **Runtime**: `Python 3`
     - **Build Command**: `pip install -r requirements.txt`
     - **Start Command**: `gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4`
   - Click **Create Web Service**

3. **Classroom Use**
   - Teacher: Open the public URL → create polls/check-ins
   - Students: Scan the QR code (automatically points to the public URL), accessible from any network ✅

### Notes
- **Cold start**: Free tier sleeps after 15 minutes of inactivity. Open the page once before class (~30s wake-up).
- **In-memory storage**: Data is lost on redeploy/restart. Create new polls each class.
- **Rate limits**: Classroom usage is well within free tier limits.

## Known Issues & Workarounds

- **Port conflicts**: The app detects port usage and shows a clear error message. Just use a different port.
- **Single process**: Data is stored in memory. For production use with multiple workers, consider adding a database (SQLite/PostgreSQL).
