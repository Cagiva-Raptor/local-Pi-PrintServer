import os, datetime, socket, subprocess
from flask import Flask, request, jsonify, render_template, send_from_directory
from pypdf import PdfReader

app = Flask(__name__)
UPLOAD_FOLDER = '/tmp'
LOG_FILE = '/home/pi/PrintApp/print_history.log'
os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)

def get_client_info():
    if request.headers.get('X-Forwarded-For'):
        client_ip = request.headers.get('X-Forwarded-For').split(',')[0].strip()
    else:
        client_ip = request.remote_addr
    try:
        # socket.gethostbyaddr retourneert een tuple, waarbij de eerste waarde [0] de hostname is
        full_name = socket.gethostbyaddr(client_ip)[0]
        
        # Strip bekende domeinextensies eraf zodat enkel de pure computernaam overblijft
        device_name = full_name.replace('.localdomain', '').replace('.local', '')
    except Exception:
        device_name = client_ip  
    return client_ip, device_name

def write_print_log(client_ip, device_name, filename, size_bytes, pages, status):
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    size_kb = round(size_bytes / 1024, 2)
    log_line = f"[{timestamp}] IP: {client_ip} ({device_name}) | File: {filename} ({size_kb} KB) | Pagina's: {pages} | Status: {status}\n"
    with open(LOG_FILE, "a") as f:
        f.write(log_line)

@app.route('/')
def index():
    _, client_device = get_client_info()
    try:
        result = subprocess.run(['lpstat', '-d'], capture_output=True, text=True, check=True)
        output = result.stdout.strip()
        printer_name = output.split(":")[-1].strip() if ":" in output else "Geen standaardprinter gevonden"
    except Exception:
        printer_name = "Xerox (Standaard via CUPS)"
    return render_template('index.html', default_printer=printer_name, client_device=client_device)

@app.route('/logs')
def get_logs():
    if os.path.exists(LOG_FILE):
        with open(LOG_FILE, "r") as f: return f.read()
    return "Nog geen logs aanwezig."

@app.route('/convert', methods=['POST'])
def convert_file():
    if 'file' not in request.files: return jsonify(success=False, message="Geen bestand ontvangen.")
    file = request.files['file']
    if file.filename == '': return jsonify(success=False, message="Geen bestand geselecteerd.")
    ext = file.filename.split('.')[-1].lower() if '.' in file.filename else ''
    if ext not in ['docx', 'doc']: return jsonify(success=False, message="Dit bestand is al een PDF of afbeelding.")
    original_filename = file.filename
    filepath = os.path.join(UPLOAD_FOLDER, original_filename)
    file.save(filepath)
    try:
        subprocess.run(['libreoffice', '--headless', '--convert-to', 'pdf', '--outdir', UPLOAD_FOLDER, filepath], check=True, capture_output=True)
        base_name = os.path.splitext(original_filename)[0]
        pdf_filename = f"{base_name}.pdf"
        if os.path.exists(filepath): os.remove(filepath)
        return jsonify(success=True, pdf_filename=pdf_filename)
    except subprocess.CalledProcessError as e:
        if os.path.exists(filepath): os.remove(filepath)
        return jsonify(success=False, message=f"Conversie mislukt: {e.stderr.decode().strip()}")

@app.route('/preview/<path:filename>')
def preview_file(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)

@app.route('/upload', methods=['POST'])
def upload_file():
    client_ip, device_name = get_client_info()
    converted_filename = request.form.get('converted_filename')
    if converted_filename:
        print_target = os.path.join(UPLOAD_FOLDER, converted_filename)
        original_filename = converted_filename
        if not os.path.exists(print_target): return jsonify(success=False, message="Bestand niet gevonden.")
        file_size = os.path.getsize(print_target)
    else:
        if 'file' not in request.files: return jsonify(success=False, message="Geen bestand ontvangen.")
        file = request.files['file']
        original_filename = file.filename
        print_target = os.path.join(UPLOAD_FOLDER, original_filename)
        file.save(print_target)
        file_size = os.path.getsize(print_target)
    pages = 1
    if print_target.lower().endswith('.pdf'):
        try:
            reader = PdfReader(print_target)
            pages = len(reader.pages)
        except Exception: pages = "Onbekend"
    try:
        result = subprocess.run(['lp', print_target], capture_output=True, text=True, check=True)
        cups_id = result.stdout.strip()
        write_print_log(client_ip, device_name, original_filename, file_size, pages, f"Succes (CUPS ID: {cups_id})")
        if os.path.exists(print_target): os.remove(print_target)
        return jsonify(success=True, message=f"Succesvol afgedrukt! (Pagina's: {pages})")
    except subprocess.CalledProcessError as e:
        write_print_log(client_ip, device_name, original_filename, file_size, pages, f"FOUT: {e.stderr.strip()}")
        if os.path.exists(print_target): os.remove(print_target)
        return jsonify(success=False, message=f"CUPS Fout: {e.stderr}")

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False)

