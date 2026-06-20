# FileVault — Smart File Manager (Full Stack)

## Tech Stack
- **Backend:** Flask (Python)
- **Database:** MongoDB Atlas (with local JSON fallback if not connected)
- **Charts:** Chart.js

## Local Setup
```bash
pip install -r requirements.txt
python app.py
# Open: http://localhost:5000
```

## Environment Variables (.env file)
```
MONGO_URI=mongodb+srv://user:pass@cluster.mongodb.net/filevault
SECRET_KEY=any-random-string
```

## Default Login
- Admin: `admin` / `admin123`
- Users register themselves at `/register`

## Features

### Organizer
- ⚡ Organize any folder by file type (PDF, Photos, Word, etc.)
- 📥 Download organized files as ZIP (keeps folder structure)
- ↩ Undo last organize — restores files AND removes empty category folders
- 👁 Preview files before organizing

### Multi Folder
- 📦 Organize multiple folders in one go
- 📥 Download each organized folder as ZIP

### Watcher
- 👁 Live folder watching — auto-organizes new files as they're dropped in

### Duplicates
- 🔍 Find duplicate files by content hash
- 🗑 Trash duplicates with one click

### Analytics
- 📊 Pie chart — file type breakdown
- 📊 Bar chart — storage usage by category
- 🏆 Largest files list

### Recycle Bin
- 🗑 Restore or permanently delete trashed files

### History
- 📋 Log of all past organize sessions

### Admin Dashboard
- View all user activity logs
- Manage users (create/delete)
- System stats overview
