import os
import sqlite3
from flask import Flask, render_template, request, redirect, url_for, flash, session
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = "supersecretkey"  # Needed for session login

# Config
app.config['UPLOAD_FOLDER'] = os.path.join('static', 'uploads')
app.config['ALLOWED_EXTENSIONS'] = {'png', 'jpg', 'jpeg', 'webp'}
app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024  # 5MB

# Ensure upload folder exists
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)


# ------------------ Helpers ------------------
def allowed_file(filename: str) -> bool:
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']


def init_db():
    """Create DB and tables if not exists."""
    with sqlite3.connect('app.db') as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS images (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                filename TEXT NOT NULL,
                caption TEXT,
                approved INTEGER DEFAULT 1
            );
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password TEXT NOT NULL,
                role TEXT CHECK(role IN ('Student', 'Govt Employee', 'Owner', 'User')) NOT NULL
            );
        """)


# ------------------ Routes ------------------
@app.route('/')
def main():
    """Main page - show approved images."""
    with sqlite3.connect('app.db') as con:
        rows = con.execute(
            "SELECT filename, caption FROM images WHERE approved=1 ORDER BY id DESC"
        ).fetchall()
    images = [{'filename': r[0], 'caption': r[1]} for r in rows]
    return render_template('main.html', images=images)


@app.route('/owner')
def owner_dashboard():
    """Owner dashboard - only for owners."""
    if "user_id" not in session or session.get("role") != "Owner":
        flash("Access denied! owner only.")
        return redirect(url_for('main'))

    with sqlite3.connect('app.db') as con:
        rows = con.execute(
            "SELECT id, filename, caption, approved FROM images ORDER BY id DESC"
        ).fetchall()
    return render_template('owner.html', rows=rows)


# ------------------ User Registration ------------------
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password'].strip()
        role = request.form['role'].strip()

        # Validate empty fields
        if not username or not password or not role:
            flash("Username, password, and role are required")
            return redirect(url_for('register'))

        # ✅ Allowed roles
        valid_roles = ["Student", "Govt Employee", "Owner", "User"]
        if role not in valid_roles:
            flash("Invalid role selected")
            return redirect(url_for('register'))

        # Hash password
        hashed_pw = generate_password_hash(password)

        # Save user
        with sqlite3.connect('app.db') as con:
            try:
                con.execute(
                    "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
                    (username, hashed_pw, role)
                )
                con.commit()
            except sqlite3.IntegrityError:
                flash("Username already exists")
                return redirect(url_for('register'))

        flash("Registered successfully! Please login.")
        return redirect(url_for('login'))

    # GET request → show registration form
    return render_template('register.html')



# ------------------ User Login ------------------
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password'].strip()

        with sqlite3.connect('app.db') as con:
            user = con.execute(
                "SELECT id, password, role FROM users WHERE username=?",
                (username,)
            ).fetchone()

        if user and check_password_hash(user[1], password):
            session['user_id'] = user[0]
            session['role'] = user[2]
            session['username'] = username
            flash("Login successful!")

            return redirect(url_for('profile'))  # 👈 redirect to profile
        else:
            flash("Invalid credentials")
            return redirect(url_for('login'))

    return render_template('login.html')


# ------------------ Profile ------------------
@app.route('/profile')
def profile():
    if "user_id" not in session:
        flash("Please login first.")
        return redirect(url_for('login'))

    with sqlite3.connect('app.db') as con:
        user = con.execute(
            "SELECT id, username, role FROM users WHERE id=?",
            (session['user_id'],)
        ).fetchone()

    return render_template('profile.html', user=user)


# ------------------ Logout ------------------
@app.route('/logout')
def logout():
    session.clear()
    flash("Logged out successfully.")
    return redirect(url_for('main'))


# ------------------ Book Now ------------------
@app.route('/book-now')
def book_now():
    return render_template('book-now.html')


# ------------------ Image Upload ------------------
@app.route('/upload', methods=['POST'])
def upload():
    if "user_id" not in session or session.get("role") != "Owner":
        flash("Only owners can upload.")
        return redirect(url_for('main'))

    file = request.files.get('room_image')
    caption = request.form.get('caption', '').strip()

    if not file or file.filename == '' or not allowed_file(file.filename):
        flash("Invalid file upload")
        return redirect(url_for('owner_dashboard'))

    fname = secure_filename(file.filename)
    base, ext = os.path.splitext(fname)
    final = fname
    i = 1
    while os.path.exists(os.path.join(app.config['UPLOAD_FOLDER'], final)):
        final = f"{base}_{i}{ext}"
        i += 1

    file.save(os.path.join(app.config['UPLOAD_FOLDER'], final))

    with sqlite3.connect('app.db') as con:
        con.execute(
            "INSERT INTO images(filename, caption, approved) VALUES (?, ?, 1)",
            (final, caption)
        )

    flash("Image uploaded successfully")
    return redirect(url_for('owner_dashboard'))


@app.route('/approve/<int:image_id>', methods=['POST'])
def approve(image_id: int):
    if "user_id" not in session or session.get("role") != "owner":
        flash("Access denied!")
        return redirect(url_for('main'))

    value = 1 if request.form.get('approved') == '1' else 0
    with sqlite3.connect('app.db') as con:
        con.execute("UPDATE images SET approved=? WHERE id=?", (value, image_id))
    flash("Update successful")
    return redirect(url_for('owner_dashboard'))

priority_map = {
    "Student": 1,
    "Govt Employee": 2,
    "Owner": 3,
    "User": 4
}

room_bookings = []

@app.route('/book_room', methods=['POST'])
def book_room():
    username = session.get("username")
    role = session.get("role")

    booking = {"user": username, "role": role, "priority": priority_map[role]}
    room_bookings.append(booking)

    # Always keep list sorted by priority
    room_bookings.sort(key=lambda x: x["priority"])

    return f"Room booked for {username} ({role}) with priority {priority_map[role]}"



# ------------------ Main ------------------
if __name__ == '__main__':
    init_db()
    app.run(debug=True)
