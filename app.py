from flask import Flask, render_template, request, redirect, session, flash, url_for, send_file, jsonify
from flask_bcrypt import Bcrypt
from flask_pymongo import PyMongo
from cryptography.fernet import Fernet
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import os
from werkzeug.utils import secure_filename
from datetime import datetime
import random
import string
import zipfile
from bson import ObjectId
from bson.errors import InvalidId
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from PyPDF2 import PdfReader, PdfWriter
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives import serialization
from fpdf import FPDF
import logging
import hmac
from bson import ObjectId
import schedule
import time
import threading
from datetime import datetime, timedelta
from threading import Thread
from apscheduler.schedulers.background import BackgroundScheduler
import shutil
import base64
from io import BytesIO
# Configure logging
logging.basicConfig(level=logging.DEBUG)

scheduler = BackgroundScheduler()


app = Flask(__name__)
app.secret_key = 'your_secret_key'
app.secret_key = 'your_secret_key'
app.debug = True
UPLOAD_FOLDER = './uploads'
ALLOWED_EXTENSIONS = {'txt', 'pdf', 'png', 'jpg', 'jpeg', 'gif', 'zip', 'mp4'}
MAX_CONTENT_LENGTH = 200 * 1024 * 1024  # 200 MB limit

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = MAX_CONTENT_LENGTH

# Ensure upload folder exists
def clean_upload_folder():
    upload_path = os.path.join(os.getcwd(), 'uploads')
    for root, dirs, files in os.walk(upload_path):
        for file in files:
            file_path = os.path.join(root, file)
            if datetime.now() - datetime.fromtimestamp(os.path.getmtime(file_path)) > timedelta(days=7):
                os.remove(file_path)

scheduler.add_job(clean_upload_folder, 'interval', days=1)
scheduler.start()

if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

def allowed_file(filename):
    allowed_extensions = {'txt', 'pdf', 'png', 'jpg', 'jpeg', 'gif', 'zip', 'mp4'}
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in allowed_extensions

def save_file(file):
    try:
        upload_folder = 'uploads/'  # Change to your upload directory
        if not os.path.exists(upload_folder):
            os.makedirs(upload_folder)

        file_path = os.path.join(upload_folder, secure_filename(file.filename))
        file.save(file_path)
        return file_path
    except Exception as e:
        logging.error(f"Error saving file: {e}")
        raise

def delete_expired_capsules():
    try:
        # Calculate the expiration threshold
        expiration_date = datetime.utcnow() - timedelta(days=60)

        # Delete capsules with unlock_date older than 2 months and unlocked
        result = mongo.db.capsules.delete_many({
            "unlock_date": {"$lte": expiration_date},
            "is_locked": False
        })

        print(f"Deleted {result.deleted_count} expired capsules.")
    except Exception as e:
        print(f"Error while deleting expired capsules: {str(e)}")

# Scheduler function to run periodically
def run_scheduler():
    schedule.every().day.at("00:00").do(delete_expired_capsules)  
    while True:
        schedule.run_pending()
        time.sleep(1)

# RSA Encryption Utilities
def generate_rsa_keys():
    """Generate RSA key pair."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()
    return private_key, public_key

def encrypt_with_public_key(data, public_key):
    """Encrypt data using the public key."""
    encrypted = public_key.encrypt(
        data.encode(),
        padding.OAEP(
            mgf=padding.MGF1(algorithm=hashes.SHA256()),
            algorithm=hashes.SHA256(),
            label=None
        )
    )
    return encrypted

def decrypt_with_private_key(encrypted_data, private_key):
    """Decrypt data using the private key."""
    decrypted = private_key.decrypt(
        encrypted_data,
        padding.OAEP(
            mgf=padding.MGF1(algorithm=hashes.SHA256()),
            algorithm=hashes.SHA256(),
            label=None
        )
    )
    return decrypted.decode()

def validate_unlock_date(unlock_date):
    try:
        unlock_date = datetime.strptime(unlock_date, '%Y-%m-%d %H:%M:%S')
        if unlock_date <= datetime.now():
            return False, "Unlock date must be in the future."
        return True, None
    except ValueError:
        return False, "Invalid date format. Use 'YYYY-MM-DD HH:MM:SS'."

# Initialize the app and configurations
app = Flask(__name__)
app.secret_key = "your_secret_key"
app.config["MONGO_URI"] = "mongodb://localhost:27017/time_capsule"
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['ALLOWED_EXTENSIONS'] = {'png', 'jpg', 'jpeg', 'gif', 'mp4', 'mov', 'pdf'}
mongo = PyMongo(app)
bcrypt = Bcrypt(app)

# Function to generate a random OTP (6 digits)
def generate_otp():
    return ''.join(random.choices(string.digits, k=6))
# save otp into a file 
def save_otp_to_file(otp, capsule_id):
    file_path = "otp_storage.txt"
    with open(file_path, "a") as file:
        file.write(f"Capsule ID: {capsule_id}, OTP: {otp}\n")
    
# Function to create a password-protected ZIP file
def create_protected_zip(file_paths, password):
    zip_filename = "capsule.zip"
    with zipfile.ZipFile(zip_filename, 'w') as zipf:
        for file_path in file_paths:
            zipf.write(file_path, os.path.basename(file_path))
    return zip_filename

# Generate a password-protected PDF
def generate_protected_pdf(data, otp):
    # Step 1: Create a PDF with the data
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Add the data to the PDF
    pdf.set_font("Arial", size=12)
    pdf.multi_cell(190, 10, txt=data, border=0, align="L")

    # Save the PDF to a file
    pdf_output_path = "temp_pdf.pdf"
    pdf.output(pdf_output_path)

    # Step 2: Apply password protection to the generated PDF
    protected_pdf_path = "protected_" + pdf_output_path
    apply_password_protection(pdf_output_path, protected_pdf_path, otp)

    # Remove the original unprotected PDF after applying password protection
    os.remove(pdf_output_path)

    return protected_pdf_path

# Function to apply password protection to the PDF
def apply_password_protection(input_pdf, output_pdf, password):
    # Read the PDF
    pdf_reader = PdfReader(input_pdf)
    pdf_writer = PdfWriter()

    # Add pages to the writer
    for page in range(len(pdf_reader.pages)):
        pdf_writer.add_page(pdf_reader.pages[page])

    # Apply the password
    pdf_writer.encrypt(password)

    # Write the protected PDF to the output file
    with open(output_pdf, "wb") as output_file:
        pdf_writer.write(output_file)

def send_email_with_attachments(to_email, recipient_name, zip_path, pdf_path, otp):
    """Send an email with both the ZIP file and PDF as attachments."""
    sender_email = "capsuledmoments@gmail.com"  
    sender_password = "wyud oqec ehtg oann"   # Use environment variables in production for security

    subject = "🎁 A Special Gift for You!"
    body = f"""
Dear {recipient_name},

Someone special has sent you a time capsule filled with cherished memories. 🕰️

Here are the details of your gift:
----------------------------------
Your OTP for unlocking the files: {otp}

Use the OTP to unlock the ZIP file and the PDF containing the special message.

Warm regards,  
Time Capsule Team
"""

    msg = MIMEMultipart()
    msg['From'] = sender_email
    msg['To'] = to_email
    msg['Subject'] = subject
    msg.attach(MIMEText(body, 'plain'))

    # Attach the ZIP file
    with open(zip_path, 'rb') as zip_attachment:
        zip_part = MIMEText(zip_attachment.read(), 'base64', 'utf-8')
        zip_part.add_header('Content-Disposition', 'attachment', filename='protected_capsule.zip')
        msg.attach(zip_part)

    # Attach the PDF file
    with open(pdf_path, 'rb') as pdf_attachment:
        pdf_part = MIMEText(pdf_attachment.read(), 'base64', 'utf-8')
        pdf_part.add_header('Content-Disposition', 'attachment', filename='protected_message.pdf')
        msg.attach(pdf_part)

    try:
        with smtplib.SMTP('smtp.gmail.com', 587) as server:
            server.starttls()
            server.login(sender_email, sender_password)
            server.sendmail(sender_email, to_email, msg.as_string())
            print("Email sent successfully.")
    except Exception as e:
        print(f"Error sending email: {str(e)}")
        raise

# Routes
@app.route('/')
def index():
    """Redirect to login page."""
    return redirect('/login')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        user = mongo.db.users.find_one({"username": email})

        if user and bcrypt.check_password_hash(user['password'], password):
            session['username'] = email
            flash('Logged in successfully!', 'success')
            return redirect('/dashboard')
        else:
            flash('Invalid email or password. Please try again.', 'error')
            return redirect('/login')

    return render_template('login1.html')

# Sign-Up Route
@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form.get('username')
        email = request.form.get('email')
        password = bcrypt.generate_password_hash(request.form.get('password')).decode('utf-8')

        # Check if email is already registered
        if mongo.db.users.find_one({"username": email}):
            flash("Email already registered! Please log in.", "error")
            return redirect('/login')

        mongo.db.users.insert_one({"username": email, "password": password})
        flash("Sign-up successful! Please log in.", "success")
        return redirect('/login')

    return render_template('login1.html')

# Dashboard Route
@app.route('/dashboard')
def dashboard():
    """Handles the dashboard view for logged-in users."""
    if 'username' not in session:
        flash("You must be logged in!", "error")
        return redirect('/login')

    # Fetch capsules owned by the logged-in user
    capsules = list(mongo.db.capsules.find({'owner': session['username']}))

    # Ensure ObjectId is converted to a string for passing to the frontend
    for capsule in capsules:
        capsule['_id'] = str(capsule['_id'])

    # Extract the username (part before @ in email)
    email = session['username']
    username = email.split('@')[0]

    return render_template('Page2.html', capsules=capsules, username=username)

@app.route('/create_public_capsule', methods=['GET', 'POST'])
def public_capsule():
    """Handles public capsule creation."""
    if 'username' not in session:
        flash("You must be logged in to create a capsule!", "error")
        return redirect('/login')

    if request.method == 'POST':
        try:
            # Retrieve form data
            description = request.form.get('data', '').strip()
            unlock_date = request.form.get('unlock_date', '').strip()
            file = request.files.get('file')

            # Validate description
            if not description:
                flash("Description is required for a public capsule!", 'error')
                return redirect('/create_public_capsule')

            # Validate unlock_date
            if not unlock_date:
                flash("Unlock date is required for a public capsule!", 'error')
                return redirect('/create_public_capsule')

            # Check if unlock_date is valid
            try:
                unlock_date_obj = datetime.strptime(unlock_date, "%Y-%m-%d")
                if unlock_date_obj < datetime.utcnow():
                    flash("Unlock date must be a future date!", 'error')
                    return redirect('/create_public_capsule')
            except ValueError:
                flash("Invalid unlock date format. Please use YYYY-MM-DD.", 'error')
                return redirect('/create_public_capsule')

            # Validate and save the file
            file_path = None
            if file:
                if not allowed_file(file.filename):
                    flash("Invalid file type. Allowed types: txt, pdf, png, jpg, jpeg, gif, zip, mp4", 'error')
                    return redirect('/create_public_capsule')

                # Check file size
                file.seek(0, os.SEEK_END)
                file_size = file.tell()
                if file_size > 200 * 1024 * 1024:  # 200 MB limit
                    flash("File size exceeds the 200 MB limit.", 'error')
                    return redirect('/create_public_capsule')
                file.seek(0)

                try:
                    file_path = save_file(file)
                except Exception as e:
                    flash(f"File upload failed: {str(e)}", 'error')
                    return redirect('/create_public_capsule')

            # Insert capsule into the database
            try:
                capsule = {
                    'type': 'public',
                    'data': description,
                    'file_path': file_path,
                    'unlock_date': unlock_date_obj.strftime("%Y-%m-%d"),  # Store date as YYYY-MM-DD
                    'owner': session['username'],
                    'is_locked': False,
                    'created_at': datetime.utcnow()
                }
                mongo.db.capsules.insert_one(capsule)
                flash("Public capsule created successfully!", 'success')
                return redirect('/dashboard')
            except Exception as e:
                flash(f"An error occurred while saving the public capsule: {str(e)}", 'error')
                return redirect('/create_public_capsule')

        except Exception as e:
            flash("An unexpected error occurred. Please try again.", 'error')
            return redirect('/create_public_capsule')

    return render_template('create_public_capsule.html')

@app.route('/create_private_capsule', methods=['GET', 'POST'])
def private_capsule():
    """Handles private capsule creation."""
    if 'username' not in session:
        flash("You must be logged in to create a capsule!", "error")
        return redirect('/login1')

    if request.method == 'POST':
        # Process form inputs
        recipient_name = request.form.get('recipient_name', '').strip()
        recipient_email = request.form.get('recipient_email', '').strip()
        additional_info = request.form.get('additional_info', '').strip()
        unlock_date = request.form.get('unlock_date', '').strip()
        files = request.files.getlist('file')  # Use getlist to handle multiple files

        # Validate required inputs
        if not recipient_name or not recipient_email or not unlock_date:
            flash("All fields (name, email, unlock date) are required for a private capsule!", 'error')
            return redirect('/create_private_capsule')

        # Validate unlock date
        try:
            unlock_date = datetime.strptime(unlock_date, "%Y-%m-%d")
        except ValueError:
            flash("Invalid unlock date format! Please use YYYY-MM-DD.", 'error')
            return redirect('/create_private_capsule')

        # Validate uploaded files
        if not files or any(file.filename == '' for file in files):
            flash("Please upload at least one valid file.", 'error')
            return redirect('/create_private_capsule')

        total_size = 0
        file_paths = []
        for file in files:
            if allowed_file(file.filename):
                file_size = len(file.read())
                total_size += file_size
                file.seek(0)  # Reset file pointer after reading
                if total_size > 25 * 1024 * 1024:  # 25 MB limit
                    flash("The total size of uploaded files exceeds the 25 MB limit.", 'error')
                    return redirect('/create_private_capsule')
                try:
                    file_path = save_file(file)
                    file_paths.append(file_path)
                except Exception as e:
                    flash(f"Error saving the uploaded file: {str(e)}", 'error')
                    return redirect('/create_private_capsule')
            else:
                flash(f"Invalid file type: {file.filename}", 'error')
                return redirect('/create_private_capsule')

        # Generate RSA Keys and Encrypt the Data
        try:
            private_key, public_key = generate_rsa_keys()
            encrypted_data = encrypt_with_public_key(additional_info, public_key)
            encrypted_data_base64 = base64.b64encode(encrypted_data).decode()

        except Exception as e:
            flash(f"Encryption error: {str(e)}", 'error')
            return redirect('/create_private_capsule')

        # Generate OTP
        try:
            otp = generate_otp()

            # Create password-protected ZIP file
            zip_file_path = create_protected_zip(file_paths, otp)

            # Create password-protected PDF containing the message
            pdf_path = generate_protected_pdf(additional_info, otp)
        except Exception as e:
            flash(f"Error creating files: {str(e)}", 'error')
            return redirect('/create_private_capsule')

        # Store OTP in an external file
        try:
            otp_file_path = 'otp.txt'
            with open(otp_file_path, 'a') as otp_file:
                otp_file.write(f"Recipient: {recipient_email}, OTP: {otp}\n")
        except Exception as e:
            flash(f"Error saving OTP to file: {str(e)}", 'error')
            return redirect('/create_private_capsule')
    try:
        # Generate RSA Keys **but do NOT store the private key**
        private_key, public_key = generate_rsa_keys()

        # Encrypt Data
        encrypted_data = encrypt_with_public_key(additional_info, public_key)
        encrypted_data_base64 = base64.b64encode(encrypted_data).decode()

        # Generate OTP
        otp = generate_otp()

        # Create password-protected ZIP and PDF
        zip_file_path = create_protected_zip(file_paths, otp)
        pdf_path = generate_protected_pdf(additional_info, otp)

        # Save OTP in a file
        save_otp_to_file(otp, recipient_email)

        # Insert into MongoDB **without storing private key**
        mongo.db.capsules.insert_one({
            'type': 'private',
            'data': encrypted_data_base64,
            'recipient_email': recipient_email,
            'recipient_name': recipient_name,
            'file_paths': file_paths,
            'unlock_date': unlock_date,
            'owner': session['username'],
            'is_locked': True,
            'created_at': datetime.utcnow()
        })

        flash("Private capsule created successfully!", 'success')

        # Send Email in a new thread
        threading.Thread(target=send_email_with_attachments, args=(recipient_email, recipient_name, zip_file_path, pdf_path, otp)).start()

        # Cleanup temp files
        os.remove(zip_file_path)
        os.remove(pdf_path)

        return redirect('/dashboard')

    except Exception as e:
        flash(f"Error: {str(e)}", 'error')
        return render_template('create_private_capsule.html')

@app.route('/view_public_capsules', methods=['GET'])
def view_public_capsules():
    """Displays all public capsules."""
    if 'username' not in session:
        flash("You must be logged in to view public capsules!", "error")
        return redirect('/login')

    try:
        # Fetch all public capsules
        public_capsules = list(mongo.db.capsules.find({'type': 'public'}))

        # Convert ObjectId to string for passing to the frontend
        for capsule in public_capsules:
            capsule['_id'] = str(capsule['_id'])

        return render_template('view_public_capsules.html', capsules=public_capsules)

    except Exception as e:
        logging.error(f"Error fetching public capsules: {str(e)}")
        flash("An error occurred while fetching public capsules.", "error")
        return redirect('/dashboard')

@app.route('/view_public_capsule_data/<capsule_id>', methods=['GET'])
def view_public_capsule_data(capsule_id):
    """Displays the decrypted data of a specific public capsule."""
    if 'username' not in session:
        flash("You must be logged in to view public capsule data!", "error")
        return redirect('/login')

    try:
        # Retrieve the capsule from the database using its ID
        capsule = mongo.db.capsules.find_one({"_id": ObjectId(capsule_id)})
        if not capsule:
            flash("Capsule not found!", "error")
            return redirect('/view_public_capsules')

        # Ensure the capsule is public
        if capsule['type'] != 'public':
            flash("Unauthorized access! This is not a public capsule.", "error")
            return redirect('/view_public_capsules')

        # Check if the unlock date has been reached
        unlock_date = capsule.get('unlock_date')
        if unlock_date:
            unlock_date_obj = datetime.strptime(unlock_date, "%Y-%m-%d")
            if unlock_date_obj > datetime.utcnow():
                flash(f"This capsule cannot be unlocked until {unlock_date_obj.strftime('%Y-%m-%d')}!", "error")
                return redirect('/view_public_capsules')

        # Decrypt the data if required (for public capsules, it's plain text)
        decrypted_data = capsule.get('data', "No data available")
        file_path = capsule.get('file_path')

        return render_template(
            'view_public_capsule_data.html',
            description=decrypted_data,
            unlock_date=unlock_date,
            created_by=capsule.get('owner', 'Unknown'),
            file_path=file_path,
            capsule_id=str(capsule['_id'])
        )

    except InvalidId:
        flash("Invalid capsule ID provided!", "error")
        return redirect('/view_public_capsules')
    except Exception as e:
        logging.error(f"Unexpected Error: {str(e)}")
        flash("An unexpected error occurred while trying to view the capsule data.", "error")
        return redirect('/view_public_capsules')

@app.route('/download_file/<capsule_id>', methods=['GET'])
def download_file(capsule_id):
    """Handles file download for a specific capsule."""
    if 'username' not in session:
        flash("You must be logged in to download files!", "error")
        return redirect('/login')

    try:
        capsule = mongo.db.capsules.find_one({"_id": ObjectId(capsule_id)})
        if not capsule:
            flash("Capsule not found!", "error")
            return redirect('/view_public_capsules')

        # Fetch file path
        file_path = capsule.get('file_path')

        if not file_path:
            flash("No file associated with this capsule.", "error")
            return redirect('/view_public_capsules')

        # Fix Windows-style path issue by converting to a valid path
        file_path = file_path.replace("\\", "/") 

        # Ensure the file actually exists
        absolute_path = os.path.join(os.getcwd(), file_path)
        if not os.path.exists(absolute_path):
            flash(f"File not found on server! ({absolute_path})", "error")
            return redirect('/view_public_capsules')

        print(f"DEBUG: Serving file from {absolute_path}")  # Debugging log

        # Serve the file
        return send_file(absolute_path, as_attachment=True)

    except Exception as e:
        print(f"DEBUG: Error during file download: {str(e)}")  # Debugging log
        flash("An error occurred while downloading the file.", "error")
        return redirect('/view_public_capsules')

@app.route('/logout')
def logout():
    # Clear the session to log the user out
    session.clear()
    flash('You have been logged out successfully!', 'success')
    return redirect('/login')  # Redirect to the login page after logout

@app.route('/delete_expired_capsules')
def delete_expired_capsules():
    # Check if the user is logged in and is an admin
    if 'username' not in session or session['username'] != "admin":  
        flash("Unauthorized access! Only admins can perform this action.", "error")
        return redirect(url_for('dashboard'))

    try:
        # Calculate the date 2 months ago from the current UTC time
        expiration_date = datetime.utcnow() - timedelta(days=60)

        # Delete capsules whose unlock_date is older than the expiration_date
        delete_result = mongo.db.capsules.delete_many({"unlock_date": {"$lt": expiration_date}})
        
        # Flash the result of the deletion
        flash(f"Deleted {delete_result.deleted_count} expired capsules!", "success")
    except Exception as e:
        # Handle any errors during the deletion process
        flash(f"An error occurred while deleting expired capsules: {str(e)}", "error")

    # Redirect back to the dashboard after the operation
    return redirect(url_for('dashboard'))

@app.route('/delete_capsule/<capsule_id>', methods=['GET'])
def delete_capsule(capsule_id):
    if 'username' not in session:
        flash("You must be logged in!", "error")
        return redirect('/login')

    capsule = mongo.db.capsules.find_one({"_id": ObjectId(capsule_id)})

    if not capsule:
        flash("Capsule not found!", "error")
        return redirect('/dashboard')

    # Check if the logged-in user owns this capsule
    if capsule.get('owner') != session['username']:
        flash("Unauthorized to delete this capsule!", "error")
        return redirect('/dashboard')

    mongo.db.capsules.delete_one({"_id": ObjectId(capsule_id)})
    flash("Capsule deleted successfully!", "success")
    return redirect('/dashboard')

if __name__ == '__main__':
    app.run(debug=True)