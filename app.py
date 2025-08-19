from flask import Flask, render_template, redirect, url_for, request, session, flash
import sqlite3, os, datetime
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = "auction_secret"

DB_NAME = "auction.db"
UPLOAD_FOLDER = "static/uploads"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER


# ---------- DB INIT ----------
def init_db():
    with sqlite3.connect(DB_NAME) as con:
        cur = con.cursor()
        # Users table
        cur.execute("""CREATE TABLE IF NOT EXISTS users (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        username TEXT UNIQUE,
                        email TEXT UNIQUE,
                        password TEXT,
                        role TEXT)""")
        # Auctions
        cur.execute("""CREATE TABLE IF NOT EXISTS auctions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        seller_id INTEGER,
                        title TEXT,
                        description TEXT,
                        min_price REAL,
                        image TEXT,
                        start_time TEXT,
                        end_time TEXT,
                        FOREIGN KEY(seller_id) REFERENCES users(id))""")
        # Bids
        cur.execute("""CREATE TABLE IF NOT EXISTS bids (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        auction_id INTEGER,
                        bidder_id INTEGER,
                        amount REAL,
                        FOREIGN KEY(auction_id) REFERENCES auctions(id),
                        FOREIGN KEY(bidder_id) REFERENCES users(id))""")
        # Messages
        cur.execute("""CREATE TABLE IF NOT EXISTS messages (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        sender_id INTEGER NOT NULL,
                        receiver_id INTEGER NOT NULL,
                        content TEXT NOT NULL,
                        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY(sender_id) REFERENCES users(id),
                        FOREIGN KEY(receiver_id) REFERENCES users(id))""")
        con.commit()

init_db()


# ---------- ROUTES ----------
@app.route("/")
def index():
    return render_template("index.html")


# ---------- AUTH ----------
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"].strip()
        email = request.form["email"].strip()
        password = request.form["password"]
        role = request.form["role"]

        hashed_pw = generate_password_hash(password)

        try:
            with sqlite3.connect(DB_NAME) as con:
                cur = con.cursor()
                cur.execute("INSERT INTO users (username, email, password, role) VALUES (?, ?, ?, ?)",
                            (username, email, hashed_pw, role))
                con.commit()
            flash("✅ Registration successful, please login!")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("⚠️ Username or Email already exists!")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        with sqlite3.connect(DB_NAME) as con:
            cur = con.cursor()
            cur.execute("SELECT * FROM users WHERE username=?", (username,))
            user = cur.fetchone()

        if user and check_password_hash(user[3], password):
            session["user_id"] = user[0]
            session["username"] = user[1]
            session["role"] = user[4]
            flash("✅ Logged in successfully!")

            if user[4] == "seller":
                return redirect(url_for("dashboard_seller"))
            elif user[4] == "bidder":
                return redirect(url_for("dashboard_bidder"))
            elif user[4] == "admin":
                return redirect(url_for("dashboard_admin"))
        else:
            flash("❌ Invalid credentials!")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("✅ Logged out successfully!")
    return redirect(url_for("index"))


# ---------- SELLER ----------
@app.route("/dashboard_seller")
def dashboard_seller():
    if session.get("role") != "seller": return redirect("/")
    with sqlite3.connect(DB_NAME) as con:
        cur = con.cursor()
        cur.execute("SELECT * FROM auctions WHERE seller_id=?", (session["user_id"],))
        auctions = cur.fetchall()
    return render_template("dashboard_seller.html", auctions=auctions)


@app.route("/create_auction", methods=["GET","POST"])
def create_auction():
    if session.get("role") != "seller": return redirect("/")
    if request.method == "POST":
        title = request.form["title"]
        desc = request.form["description"]
        min_price = request.form["min_price"]
        start = request.form["start_time"]
        end = request.form["end_time"]

        # Handle image upload
        image_file = request.files["image"]
        if image_file and image_file.filename != "":
            filename = secure_filename(image_file.filename)
            image_path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
            image_file.save(image_path)
        else:
            filename = "no_image.png"

        if start >= end:
            flash("⚠️ End time must be after start time!")
            return redirect(url_for("create_auction"))

        with sqlite3.connect(DB_NAME) as con:
            cur = con.cursor()
            cur.execute("""INSERT INTO auctions 
                           (seller_id, title, description, min_price, image, start_time, end_time) 
                           VALUES (?, ?, ?, ?, ?, ?, ?)""",
                        (session["user_id"], title, desc, min_price, filename, start, end))
            con.commit()
        flash("✅ Auction created successfully!")
        return redirect(url_for("dashboard_seller"))
    return render_template("create_auction.html")


# ---------- BIDDER ----------
@app.route("/dashboard_bidder")
def dashboard_bidder():
    if session.get("role") != "bidder": return redirect("/")
    with sqlite3.connect(DB_NAME) as con:
        cur = con.cursor()
        cur.execute("""SELECT a.*, u.username, u.email FROM auctions a 
                       JOIN users u ON a.seller_id=u.id""")
        auctions = cur.fetchall()
    return render_template("dashboard_bidder.html", auctions=auctions)


@app.route("/auction/<int:auction_id>", methods=["GET","POST"])
def auction_detail(auction_id):
    if session.get("role") != "bidder": return redirect("/")
    with sqlite3.connect(DB_NAME) as con:
        cur = con.cursor()
        cur.execute("""SELECT a.*, u.username, u.id FROM auctions a 
                       JOIN users u ON a.seller_id=u.id 
                       WHERE a.id=?""", (auction_id,))
        auction = cur.fetchone()

        if not auction:
            flash("⚠️ Auction not found!")
            return redirect(url_for("dashboard_bidder"))

        cur.execute("SELECT amount FROM bids WHERE auction_id=? ORDER BY amount DESC LIMIT 1", (auction_id,))
        highest_bid = cur.fetchone()
        if not highest_bid: highest_bid = [auction[4]]

        if request.method == "POST":
            amount = float(request.form["amount"])
            if amount > highest_bid[0]:
                cur.execute("INSERT INTO bids (auction_id, bidder_id, amount) VALUES (?, ?, ?)",
                            (auction_id, session["user_id"], amount))
                con.commit()
                flash("✅ Bid placed successfully!")
            else:
                flash("⚠️ Bid must be higher than current highest bid!")
            return redirect(url_for("auction_detail", auction_id=auction_id))

    return render_template("auction_detail.html", auction=auction, highest=highest_bid[0])


# ---------- MESSAGING ----------
@app.route("/messages/<username>", methods=["GET","POST"])
def messages(username):
    if not session.get("user_id"): return redirect("/")

    with sqlite3.connect(DB_NAME) as con:
        cur = con.cursor()
        # Get receiver details
        cur.execute("SELECT id FROM users WHERE username=?", (username,))
        receiver = cur.fetchone()
        if not receiver:
            flash("⚠️ User not found!")
            return redirect("/")

        receiver_id = receiver[0]

        if request.method == "POST":
            content = request.form["content"].strip()
            if content:
                cur.execute("INSERT INTO messages (sender_id, receiver_id, content) VALUES (?, ?, ?)",
                            (session["user_id"], receiver_id, content))
                con.commit()

        # Fetch conversation
        cur.execute("""SELECT u1.username, m.content, m.timestamp 
                       FROM messages m
                       JOIN users u1 ON m.sender_id=u1.id
                       WHERE (m.sender_id=? AND m.receiver_id=?) 
                          OR (m.sender_id=? AND m.receiver_id=?)
                       ORDER BY m.timestamp ASC""",
                    (session["user_id"], receiver_id, receiver_id, session["user_id"]))
        msgs = cur.fetchall()

    return render_template("messages.html", msgs=msgs, receiver=username)


# ---------- ADMIN ----------
@app.route("/dashboard_admin")
def dashboard_admin():
    if session.get("role") != "admin": return redirect("/")
    with sqlite3.connect(DB_NAME) as con:
        cur = con.cursor()
        cur.execute("SELECT * FROM users")
        users = cur.fetchall()
        cur.execute("SELECT * FROM auctions")
        auctions = cur.fetchall()
        cur.execute("SELECT * FROM bids")
        bids = cur.fetchall()
    return render_template("dashboard_admin.html", users=users, auctions=auctions, bids=bids)


if __name__ == "__main__":
    app.run(debug=True)
