from flask import (
    Flask, render_template, request, send_from_directory,
    jsonify, redirect, url_for, session
)
import os
import requests
import sys

app = Flask(__name__)
app.secret_key = "p2p_secret_key"

# ------------------------------
# PEER-SPECIFIC STORAGE (CRITICAL)
# ------------------------------
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
BASE_SHARED_FOLDER = f"shared_files_peer_{PORT}"
os.makedirs(BASE_SHARED_FOLDER, exist_ok=True)


# Simple user database (roll_no: {name, password, peer_url})
# In production, use a real database
USERS_DB = {}

# =================================================
# LOGIN
# =================================================
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        rollno = request.form.get("rollno")
        name = request.form.get("name")
        password = request.form.get("password")

        if rollno and name and password:
            # Store user info (in production, validate password properly)
            peer_url = request.host_url.rstrip("/")
            USERS_DB[rollno] = {
                "name": name,
                "password": password,
                "peer_url": peer_url
            }
            
            session["rollno"] = rollno
            session["name"] = name
            return redirect(url_for("index"))
        else:
            return render_template("login.html", error="All fields are required")

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.pop("rollno", None)
    session.pop("name", None)
    return redirect(url_for("login"))


# =================================================
# MAIN PAGE
# =================================================
@app.route("/")
def index():
    if "rollno" not in session:
        return redirect(url_for("login"))
    return render_template("index.html")


# =================================================
# PEER INFO
# =================================================
@app.route("/peer-info")
def peer_info():
    rollno = session.get("rollno")
    name = session.get("name")
    
    if not rollno:
        return jsonify({"error": "Not logged in"}), 401
    
    return jsonify({
        "rollno": rollno,
        "name": name,
        "peer_url": request.host_url.rstrip("/")
    })


# =================================================
# UPLOAD FILE (USER-OWNED BY ROLL NUMBER)
# =================================================
@app.route("/upload", methods=["POST"])
def upload_file():
    if "rollno" not in session:
        return "Unauthorized", 401

    file = request.files.get("file")
    if not file:
        return "No file selected", 400

    rollno = session["rollno"]
    user_dir = os.path.join(BASE_SHARED_FOLDER, rollno)
    os.makedirs(user_dir, exist_ok=True)

    file.save(os.path.join(user_dir, file.filename))
    return "File uploaded successfully"


@app.route("/architecture.html")
def architecture():
    return render_template("architecture.html")



# =================================================
# LIST LOCAL FILES (CURRENT USER)
# =================================================
@app.route("/local-files")
def local_files():
    rollno = session.get("rollno")
    if not rollno:
        return jsonify([])

    user_dir = os.path.join(BASE_SHARED_FOLDER, rollno)
    if not os.path.exists(user_dir):
        return jsonify([])

    return jsonify(os.listdir(user_dir))


# =================================================
# LIST FILES FOR A SPECIFIC ROLL NUMBER (PEER SIDE)
# =================================================
@app.route("/files/<rollno>")
def list_user_files(rollno):
    user_dir = os.path.join(BASE_SHARED_FOLDER, rollno)

    if not os.path.exists(user_dir):
        return jsonify({"error": "User not found"}), 404

    return jsonify(os.listdir(user_dir))


# =================================================
# DOWNLOAD FILE (ROLL NUMBER SCOPED)
# =================================================
@app.route("/download/<filename>")
def download_file_local(filename):
    """Download from current user's folder"""
    rollno = session.get("rollno")
    if not rollno:
        return "Unauthorized", 401
    
    user_dir = os.path.join(BASE_SHARED_FOLDER, rollno)
    return send_from_directory(user_dir, filename, as_attachment=True)


@app.route("/download/<rollno>/<filename>")
def download_file(rollno, filename):
    """Download from any user's folder (for peer access)"""
    user_dir = os.path.join(BASE_SHARED_FOLDER, rollno)
    return send_from_directory(user_dir, filename, as_attachment=True)


# =================================================
# CONNECT BY ROLL NUMBER (LOOKUP PEER)
# =================================================
@app.route("/connect-by-rollno", methods=["POST"])
def connect_by_rollno():
    target_rollno = request.form.get("rollno")
    
    if not target_rollno:
        return jsonify({"error": "Roll number required"}), 400
    
    # Check if we have this user in our local database
    if target_rollno in USERS_DB:
        user_info = USERS_DB[target_rollno]
        return jsonify({
            "rollno": target_rollno,
            "name": user_info["name"],
            "peer_url": user_info["peer_url"]
        })
    
    # In a real P2P system, you'd query a central registry or DHT
    # For now, return error if not found locally
    return jsonify({"error": "Peer not found. Please use direct URL connection."}), 404


# =================================================
# FETCH FILES FROM PEER (ROLL NUMBER-BASED)
# =================================================
@app.route("/fetch-peer-files", methods=["POST"])
def fetch_peer_files():
    peer_url = request.form.get("peer_url")

    if not peer_url:
        return jsonify({"error": "Peer URL required"}), 400

    # Extract roll number from the request or try to discover files
    # For simplicity, we'll try to get the peer's current user files
    # In a real system, you'd need to know the target roll number
    
    # Try to extract rollno if provided
    target_rollno = request.form.get("rollno")
    
    if target_rollno:
        # If we know the roll number, fetch their specific files
        try:
            r = requests.get(f"{peer_url}/files/{target_rollno}", timeout=5)
            if r.status_code == 200:
                return jsonify(r.json())
            else:
                return jsonify({"error": "User not found on peer"}), 404
        except:
            return jsonify({"error": "Peer unreachable"}), 500
    else:
        # If no rollno provided, we need to get it from somewhere
        # This is a limitation - in a real system you'd handle this better
        return jsonify({"error": "Roll number required for peer connection"}), 400


# =================================================
# REGISTER PEER (FOR DISCOVERY)
# =================================================
@app.route("/register-peer", methods=["POST"])
def register_peer():
    """Allow peers to register themselves for discovery"""
    rollno = request.form.get("rollno")
    name = request.form.get("name")
    peer_url = request.form.get("peer_url")
    
    if not all([rollno, name, peer_url]):
        return jsonify({"error": "All fields required"}), 400
    
    USERS_DB[rollno] = {
        "name": name,
        "peer_url": peer_url
    }
    
    return jsonify({"status": "registered"})


# =================================================
# GET ALL REGISTERED PEERS (FOR DISCOVERY)
# =================================================
@app.route("/peers")
def list_peers():
    """Return list of all registered peers"""
    peers = []
    for rollno, info in USERS_DB.items():
        peers.append({
            "rollno": rollno,
            "name": info["name"],
            "peer_url": info["peer_url"]
        })
    return jsonify(peers)


# =================================================
# RUN MULTIPLE PEERS
# =================================================
if __name__ == "__main__":
    port = 5000
    if len(sys.argv) > 1:
        port = int(sys.argv[1])

    print(f"Starting P2P File Sharing Server on port {port}")
    print(f"Access at: http://localhost:{port}")
    app.run(host="0.0.0.0", port=port, debug=True)