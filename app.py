from flask import Flask, render_template, request, jsonify, redirect, url_for, session, send_file
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from functools import wraps
import os, json, shutil, io, zipfile
import tempfile
from datetime import datetime
from pathlib import Path

from organizer import FileOrganizer
from duplicate_finder import find_duplicates
from recycle_bin import send_to_trash, list_trash, restore_file, delete_permanently, empty_trash
from utils import load_categories
from file_watcher import FolderWatcher

try:
    from dotenv import load_dotenv
    load_dotenv()
except:
    pass

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "filevault-secret-2024")

# ─── MONGO (optional) ──────────────────────────────────────────
mongo_enabled = False
try:
    from pymongo import MongoClient
    MONGO_URI = os.environ.get("MONGO_URI", "")
    if MONGO_URI:
        client    = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        client.admin.command('ping')
        db           = client["filevault"]
        users_col    = db["users"]
        activity_col = db["activity"]
        history_col  = db["history"]
        files_col    = db["files"]
        mongo_enabled = True
        print("✅ MongoDB connected!")
    else:
        raise Exception("No MONGO_URI")
except Exception as e:
    print(f"⚠ MongoDB not connected ({e}) — using local JSON files")

# ─── LOCAL JSON FALLBACK ───────────────────────────────────────
BASE_DIR      = os.path.dirname(os.path.abspath(__file__))
USERS_FILE    = os.path.join(BASE_DIR, "users.json")
ACTIVITY_FILE = os.path.join(BASE_DIR, "activity_log.json")
HISTORY_FILE  = os.path.join(BASE_DIR, "organize_history.json")

def _load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except:
        return default

def _save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

# ─── USER FUNCTIONS ────────────────────────────────────────────
def get_user(username):
    if mongo_enabled:
        u = users_col.find_one({"username": username}, {"_id": 0})
        return u
    users = _load_json(USERS_FILE, {})
    return users.get(username)

def save_user(username, data):
    if mongo_enabled:
        users_col.update_one({"username": username}, {"$set": data}, upsert=True)
    else:
        users = _load_json(USERS_FILE, {})
        users[username] = data
        _save_json(USERS_FILE, users)

def all_users():
    if mongo_enabled:
        return list(users_col.find({}, {"_id": 0, "password": 0}))
    users = _load_json(USERS_FILE, {})
    return [{"username": k, **{kk:vv for kk,vv in v.items() if kk != "password"}} for k,v in users.items()]

def delete_user_db(username):
    if mongo_enabled:
        users_col.delete_one({"username": username})
    else:
        users = _load_json(USERS_FILE, {})
        users.pop(username, None)
        _save_json(USERS_FILE, users)

def init_admin():
    if not get_user("filevaulter"):
        save_user("filevaulter", {
            "username": "filevaulter",
            "password": generate_password_hash("filevaulter33"),
            "role": "admin",
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        })

init_admin()

# ─── ACTIVITY LOG ──────────────────────────────────────────────
def log_activity(username, action, details=""):
    entry = {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "username": username, "action": action, "details": details
    }
    if mongo_enabled:
        activity_col.insert_one(entry)
    else:
        logs = _load_json(ACTIVITY_FILE, [])
        logs.append(entry)
        _save_json(ACTIVITY_FILE, logs[-500:])

def get_logs(limit=500):
    if mongo_enabled:
        return list(activity_col.find({}, {"_id": 0}).sort("timestamp", -1).limit(limit))
    logs = _load_json(ACTIVITY_FILE, [])
    return list(reversed(logs[-limit:]))

# ─── HISTORY ───────────────────────────────────────────────────
def save_history(username, folder, stats):
    entry = {
        "username": username,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "folder": folder, "stats": stats, "total": sum(stats.values())
    }
    if mongo_enabled:
        history_col.insert_one(entry)
    else:
        records = _load_json(HISTORY_FILE, [])
        records.append(entry)
        _save_json(HISTORY_FILE, records[-100:])

def get_history(username):
    if mongo_enabled:
        return list(history_col.find({"username": username}, {"_id": 0}).sort("timestamp", -1).limit(20))
    records = _load_json(HISTORY_FILE, [])
    user_records = [r for r in records if r.get("username") == username]
    return list(reversed(user_records[-20:]))

# ─── MISC ──────────────────────────────────────────────────────
ext_map, icon_map = load_categories(os.path.join(BASE_DIR, "categories.csv"))
organizer    = FileOrganizer()
watchers     = {}
watcher_logs = {}

# ─── AUTH ──────────────────────────────────────────────────────
def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "username" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "username" not in session:
            return redirect(url_for("login"))
        if session.get("role") != "admin":
            return jsonify({"error": "Admin only"}), 403
        return f(*args, **kwargs)
    return decorated

@app.route("/")
def index():
    if "username" in session:
        return redirect(url_for("admin_dashboard") if session.get("role") == "admin" else url_for("user_dashboard"))
    return redirect(url_for("login"))

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        data = request.get_json()
        username = data.get("username", "").strip()
        password = data.get("password", "")
        user = get_user(username)
        if user and check_password_hash(user["password"], password):
            session["username"] = username
            session["role"] = user["role"]
            log_activity(username, "LOGIN", "Logged in")
            return jsonify({"success": True, "role": user["role"]})
        return jsonify({"success": False, "error": "Invalid username or password"})
    return render_template("login.html")

@app.route("/logout")
def logout():
    log_activity(session.get("username", "?"), "LOGOUT", "Logged out")
    session.clear()
    return redirect(url_for("login"))

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        data     = request.get_json()
        username = data.get("username", "").strip()
        password = data.get("password", "")
        confirm  = data.get("confirm", "")
        if not username or not password:
            return jsonify({"success": False, "error": "All fields required"})
        if len(username) < 3:
            return jsonify({"success": False, "error": "Username min 3 characters"})
        if len(password) < 6:
            return jsonify({"success": False, "error": "Password min 6 characters"})
        if password != confirm:
            return jsonify({"success": False, "error": "Passwords do not match"})
        if username == "admin":
            return jsonify({"success": False, "error": "Username reserved"})
        if get_user(username):
            return jsonify({"success": False, "error": "Username already taken"})
        save_user(username, {
            "username": username,
            "password": generate_password_hash(password),
            "role": "user",
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        })
        log_activity(username, "REGISTER", "Registered")
        return jsonify({"success": True})
    return render_template("register.html")

@app.route("/dashboard")
@login_required
def user_dashboard():
    if session.get("role") == "admin":
        return redirect(url_for("admin_dashboard"))
    return render_template("user_dashboard.html", username=session["username"])

@app.route("/admin")
@login_required
def admin_dashboard():
    if session.get("role") != "admin":
        return redirect(url_for("user_dashboard"))
    return render_template("admin_dashboard.html", username=session["username"])

# ─── CORE: ORGANIZE FOLDER ─────────────────────────────────────
@app.route("/api/organize_folder", methods=["POST"])
@login_required
def organize_folder():
    data   = request.get_json()
    folder = data.get("folder", "").strip()

    if not folder:
        return jsonify({"success": False, "error": "Please enter a folder path"})
    if not os.path.exists(folder):
        return jsonify({"success": False, "error": f"Folder not found: {folder}"})
    if not os.path.isdir(folder):
        return jsonify({"success": False, "error": "Path is not a folder"})

    # Get only root-level files (not already in subfolders)
    root_files = [f for f in Path(folder).iterdir() if f.is_file()]
    if not root_files:
        return jsonify({"success": False, "error": "No files found in this folder (or already organized)"})

    try:
        stats = organizer.organize(folder, ext_map)
        save_history(session["username"], folder, stats)
        log_activity(session["username"], "ORGANIZE", f"{folder} → {sum(stats.values())} files: {stats}")
        return jsonify({"success": True, "stats": stats, "total": sum(stats.values()), "folder": folder})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

@app.route("/api/organize/undo", methods=["POST"])
@login_required
def undo_organize():
    ok = organizer.undo()
    if ok:
        log_activity(session["username"], "UNDO", "Undid last organize")
    return jsonify({"success": ok})

# ─── MULTI FOLDER ──────────────────────────────────────────────
@app.route("/api/multi_organize", methods=["POST"])
@login_required
def multi_organize():
    data    = request.get_json()
    folders = [f.strip() for f in data.get("folders", []) if f.strip()]
    if not folders:
        return jsonify({"error": "No folders provided"}), 400

    results     = []
    grand_total = 0

    for folder_path in folders:
        if not os.path.isdir(folder_path):
            results.append({"folder": folder_path, "error": "Folder not found", "success": False})
            continue
        try:
            root_files = [f for f in Path(folder_path).iterdir() if f.is_file()]
            if not root_files:
                results.append({"folder": folder_path, "stats": {}, "total": 0, "success": True, "empty": True})
                continue
            stats = organizer.organize(folder_path, ext_map)
            count = sum(stats.values())
            grand_total += count
            save_history(session["username"], folder_path, stats)
            log_activity(session["username"], "MULTI_ORGANIZE", f"{folder_path}: {count} files")
            results.append({"folder": folder_path, "stats": stats, "total": count, "success": True})
        except Exception as e:
            results.append({"folder": folder_path, "error": str(e), "success": False})

    return jsonify({"results": results, "grand_total": grand_total})

# ─── WATCHER ───────────────────────────────────────────────────
@app.route("/api/watcher/start", methods=["POST"])
@login_required
def watcher_start():
    data     = request.get_json()
    folder   = data.get("folder", "").strip()
    username = session["username"]

    if not folder or not os.path.isdir(folder):
        return jsonify({"success": False, "error": "Invalid folder path"})

    if username in watchers:
        watchers[username].stop()
    watcher_logs[username] = []

    def on_new_file(path):
        try:
            ext = Path(path).suffix.lower()
            cat = ext_map.get(ext, "Others")
            dest_dir = Path(folder) / cat
            dest_dir.mkdir(exist_ok=True)
            dest = dest_dir / Path(path).name
            if dest.exists():
                stamp = datetime.now().strftime("%H%M%S")
                dest  = dest_dir / f"{Path(path).stem}_{stamp}{Path(path).suffix}"
            shutil.move(path, str(dest))
            watcher_logs.setdefault(username, []).append({
                "file": os.path.basename(path),
                "time": datetime.now().strftime("%H:%M:%S"),
                "organized_to": cat
            })
            log_activity(username, "WATCHER_FILE", f"Auto-organized: {os.path.basename(path)} → {cat}")
        except Exception as e:
            watcher_logs.setdefault(username, []).append({
                "file": os.path.basename(path),
                "time": datetime.now().strftime("%H:%M:%S"),
                "error": str(e)
            })

    w = FolderWatcher()
    w.start(folder, on_new_file)
    watchers[username] = w
    log_activity(username, "WATCHER_START", f"Watching: {folder}")
    return jsonify({"success": True, "folder": folder})

@app.route("/api/watcher/stop", methods=["POST"])
@login_required
def watcher_stop():
    username = session["username"]
    if username in watchers:
        watchers[username].stop()
        del watchers[username]
    log_activity(username, "WATCHER_STOP", "Stopped watcher")
    return jsonify({"success": True})

@app.route("/api/watcher/status")
@login_required
def watcher_status():
    username = session["username"]
    active   = username in watchers and watchers[username].is_watching
    return jsonify({"active": active, "logs": watcher_logs.get(username, [])[-20:]})

@app.route("/api/watcher/clear", methods=["POST"])
@login_required
def watcher_clear():
    watcher_logs[session["username"]] = []
    return jsonify({"success": True})

# ─── DUPLICATES ────────────────────────────────────────────────
@app.route("/api/duplicates", methods=["POST"])
@login_required
def scan_duplicates():
    data   = request.get_json()
    folder = data.get("folder", "").strip()
    if not folder or not os.path.isdir(folder):
        return jsonify({"error": "Invalid folder path"}), 400
    dupes  = find_duplicates(folder)
    result = [{"hash": h, "files": [{"name": p.name, "path": str(p), "size": p.stat().st_size} for p in paths]}
              for h, paths in dupes.items()]
    log_activity(session["username"], "SCAN_DUPLICATES", f"{folder}: {len(result)} groups")
    return jsonify({"groups": result, "count": len(result)})

@app.route("/api/duplicates/trash", methods=["POST"])
@login_required
def trash_duplicate():
    data = request.get_json()
    path = data.get("path")
    ok   = send_to_trash(path)
    if ok:
        log_activity(session["username"], "TRASH_DUPLICATE", f"Trashed: {os.path.basename(path)}")
    return jsonify({"success": ok})

# ─── TRASH ─────────────────────────────────────────────────────
@app.route("/api/trash")
@login_required
def get_trash():
    return jsonify({"items": list_trash()})

@app.route("/api/trash/restore", methods=["POST"])
@login_required
def restore_trash():
    data = request.get_json()
    ok   = restore_file(data.get("trash_name"))
    if ok: log_activity(session["username"], "RESTORE", data.get("trash_name"))
    return jsonify({"success": ok})

@app.route("/api/trash/delete", methods=["POST"])
@login_required
def delete_from_trash():
    data = request.get_json()
    ok   = delete_permanently(data.get("trash_name"))
    if ok: log_activity(session["username"], "PERM_DELETE", data.get("trash_name"))
    return jsonify({"success": ok})

@app.route("/api/trash/empty", methods=["POST"])
@login_required
def empty_trash_route():
    empty_trash()
    log_activity(session["username"], "EMPTY_TRASH", "Emptied trash")
    return jsonify({"success": True})

# ─── HISTORY ───────────────────────────────────────────────────
@app.route("/api/history")
@login_required
def api_history():
    return jsonify({"history": get_history(session["username"])})

# ─── BROWSE FOLDER (show contents) ────────────────────────────
@app.route("/api/browse", methods=["POST"])
@login_required
def browse_folder():
    data   = request.get_json()
    folder = data.get("folder", "").strip()
    if not folder or not os.path.isdir(folder):
        return jsonify({"error": "Invalid folder"}), 400
    files = []
    for f in Path(folder).rglob("*"):
        if f.is_file():
            ext = f.suffix.lower()
            cat = ext_map.get(ext, "Others")
            files.append({
                "name": f.name,
                "path": str(f),
                "size": f.stat().st_size,
                "category": cat,
                "icon": icon_map.get(cat, "📄"),
                "organized": f.parent.name != Path(folder).name,
                "folder": f.parent.name if f.parent.name != Path(folder).name else None
            })
    return jsonify({"files": files, "total": len(files)})

# ─── ADMIN ─────────────────────────────────────────────────────
@app.route("/api/admin/activities")
@admin_required
def admin_activities():
    return jsonify({"logs": get_logs(500)})

@app.route("/api/admin/users")
@admin_required
def admin_users():
    return jsonify({"users": all_users()})

@app.route("/api/admin/stats")
@admin_required
def admin_stats():
    logs = get_logs(500)
    action_counts = {}
    for l in logs:
        action_counts[l["action"]] = action_counts.get(l["action"], 0) + 1
    return jsonify({
        "total_users": len(all_users()),
        "total_activities": len(logs),
        "total_files": 0,
        "action_counts": action_counts,
        "recent_logs": logs[:5]
    })

@app.route("/api/admin/create_user", methods=["POST"])
@admin_required
def create_user():
    data = request.get_json()
    username = data.get("username", "").strip()
    password = data.get("password", "")
    role     = data.get("role", "user")
    if not username or not password:
        return jsonify({"error": "All fields required"}), 400
    if get_user(username):
        return jsonify({"error": "User already exists"}), 400
    save_user(username, {
        "username": username,
        "password": generate_password_hash(password),
        "role": role,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    })
    log_activity(session["username"], "CREATE_USER", f"Created: {username}")
    return jsonify({"success": True})

@app.route("/api/admin/delete_user", methods=["POST"])
@admin_required
def delete_user():
    data = request.get_json()
    username = data.get("username")
    if username in (session["username"], "admin"):
        return jsonify({"error": "Cannot delete this user"}), 400
    delete_user_db(username)
    log_activity(session["username"], "DELETE_USER", f"Deleted: {username}")
    return jsonify({"success": True})

# ─── ANALYTICS ─────────────────────────────────────────────────
@app.route("/api/analytics", methods=["POST"])
@login_required
def analytics():
    data   = request.get_json()
    folder = data.get("folder", "").strip()

    if not folder or not os.path.isdir(folder):
        return jsonify({"error": "Invalid folder path"}), 400

    # Scan all files recursively
    category_counts = {}
    category_sizes  = {}
    ext_counts      = {}
    total_files     = 0
    total_size      = 0
    largest_files   = []

    for f in Path(folder).rglob("*"):
        if not f.is_file():
            continue
        try:
            size = f.stat().st_size
            ext  = f.suffix.lower()
            cat  = ext_map.get(ext, "Others")

            category_counts[cat]  = category_counts.get(cat, 0) + 1
            category_sizes[cat]   = category_sizes.get(cat, 0) + size
            ext_counts[ext or "no-ext"] = ext_counts.get(ext or "no-ext", 0) + 1
            total_files += 1
            total_size  += size
            largest_files.append({"name": f.name, "size": size, "category": cat})
        except:
            pass

    largest_files = sorted(largest_files, key=lambda x: x["size"], reverse=True)[:5]

    # History stats
    history = get_history(session["username"])
    history_chart = [{"date": h["timestamp"][:10], "total": h["total"]} for h in history[:10]]

    return jsonify({
        "category_counts": category_counts,
        "category_sizes":  category_sizes,
        "ext_counts":      dict(sorted(ext_counts.items(), key=lambda x: x[1], reverse=True)[:8]),
        "total_files":     total_files,
        "total_size":      total_size,
        "largest_files":   largest_files,
        "history_chart":   history_chart,
        "folder":          folder
    })

# ─── DOWNLOAD AS ZIP ───────────────────────────────────────────
@app.route("/api/download_zip", methods=["POST"])
@login_required
def download_zip():
    data   = request.get_json()
    folder = data.get("folder", "").strip()

    if not folder or not os.path.isdir(folder):
        return jsonify({"error": "Invalid folder path"}), 400

    folder_path = Path(folder)
    files_to_zip = [f for f in folder_path.rglob("*") if f.is_file()]

    if not files_to_zip:
        return jsonify({"error": "No files found in this folder"}), 400

    # Build zip in memory
    mem_zip = io.BytesIO()
    with zipfile.ZipFile(mem_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in files_to_zip:
            try:
                # Keep relative folder structure (e.g. PDF/report.pdf)
                arcname = f.relative_to(folder_path)
                zf.write(f, arcname=str(arcname))
            except Exception as e:
                print("Zip error:", f, e)

    mem_zip.seek(0)
    zip_name = f"{folder_path.name}_organized.zip"
    log_activity(session["username"], "DOWNLOAD_ZIP", f"Downloaded {folder} as {zip_name}")

    return send_file(
        mem_zip,
        mimetype="application/zip",
        as_attachment=True,
        download_name=zip_name
    )

if __name__ == "__main__":
    app.run(debug=True, port=5000)
