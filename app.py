import sqlite3, os, json, base64, random, requests
from flask import Flask, render_template, request, redirect, url_for, session, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from functools import wraps
from datetime import datetime

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'cropsense-dev-2026')
DB   = 'cropsense.db'
UPLOAD_FOLDER = 'static/uploads'
ALLOWED_EXTENSIONS = {'png','jpg','jpeg','gif','webp'}
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB

ANTHROPIC_API_KEY = os.environ.get('ANTHROPIC_API_KEY', '')

# ═══════════════════════════════════════════
# DISEASE KNOWLEDGE BASE (rule-based fallback)
# ═══════════════════════════════════════════
DISEASE_KB = {
    'blight': {
        'name': 'Leaf Blight', 'name_fil': 'Tuyong Dahon',
        'crop': 'Rice / Corn / Tomato', 'severity': 'High',
        'symptoms': 'Brown or tan lesions with yellow halo on leaves. Lesions enlarge and merge causing leaf death.',
        'causes': 'Fungal infection (Helminthosporium). Spreads in warm, humid conditions.',
        'treatments_en': ['Apply fungicide (Mancozeb or Propiconazole)','Remove and burn infected leaves','Improve field drainage','Avoid overhead irrigation','Plant resistant varieties'],
        'treatments_fil': ['Mag-apply ng fungicide (Mancozeb o Propiconazole)','Alisin at sunugin ang mga infected na dahon','Pagandahin ang drainage ng bukid','Iwasan ang overhead na pagdilig','Magtanim ng resistant na varieties'],
        'prevention': 'Use certified disease-free seeds. Maintain proper plant spacing for air circulation.',
        'urgency': 'Act within 3–5 days',
        'color': '#ef4444'
    },
    'rust': {
        'name': 'Rust Disease', 'name_fil': 'Kalawang na Sakit',
        'crop': 'Wheat / Corn / Bean',  'severity': 'Medium',
        'symptoms': 'Orange-brown powdery pustules on leaf surface. Leaves turn yellow then die.',
        'causes': 'Fungal spores (Puccinia). Spreads by wind. Favors cool, moist weather.',
        'treatments_en': ['Apply triazole fungicide early','Remove heavily infected plants','Ensure crop rotation','Avoid planting in dense patches','Monitor weekly'],
        'treatments_fil': ['Mag-apply ng triazole fungicide nang maaga','Alisin ang matinding infected na halaman','Mag-crop rotation','Iwasan ang siksikang pagtatanim','Mag-monitor linggu-linggo'],
        'prevention': 'Plant rust-resistant varieties. Early morning irrigation to reduce leaf wetness duration.',
        'urgency': 'Act within 5–7 days',
        'color': '#f97316'
    },
    'mosaic': {
        'name': 'Mosaic Virus', 'name_fil': 'Mosaic na Virus',
        'crop': 'Tomato / Pepper / Squash', 'severity': 'High',
        'symptoms': 'Mottled yellow-green pattern on leaves. Stunted growth, distorted fruits.',
        'causes': 'Viral infection spread by aphids and whiteflies. No chemical cure.',
        'treatments_en': ['Remove and destroy infected plants immediately','Control aphid/whitefly populations with insecticide','Use reflective mulch to repel insects','Plant virus-resistant varieties','Disinfect tools between plants'],
        'treatments_fil': ['Agad na alisin at sirain ang infected na halaman','Kontrolin ang aphid/whitefly gamit ang insecticide','Gumamit ng reflective mulch','Magtanim ng virus-resistant na varieties','Disinfect ang mga kagamitan'],
        'prevention': 'Strict insect vector control. Use insect-proof nets in nurseries.',
        'urgency': 'Act immediately — no cure, prevent spread',
        'color': '#ef4444'
    },
    'wilt': {
        'name': 'Bacterial Wilt', 'name_fil': 'Bacterial Wilt',
        'crop': 'Tomato / Eggplant / Pepper', 'severity': 'High',
        'symptoms': 'Sudden wilting of entire plant without yellowing. Lower stem shows brown discoloration inside.',
        'causes': 'Bacteria (Ralstonia solanacearum). Spreads through soil and water.',
        'treatments_en': ['Remove and bag infected plants — do not compost','Apply copper-based bactericide to soil','Solarize soil between crops','Avoid waterlogging','Practice 3-year crop rotation'],
        'treatments_fil': ['Alisin at i-bag ang infected na halaman','Mag-apply ng copper-based bactericide sa lupa','Solarize ang lupa sa pagitan ng crops','Iwasan ang pagbaha ng lupa','3-taong crop rotation'],
        'prevention': 'Use grafted seedlings on resistant rootstock. Test soil before planting.',
        'urgency': 'Act immediately',
        'color': '#ef4444'
    },
    'spot': {
        'name': 'Leaf Spot', 'name_fil': 'Batik ng Dahon',
        'crop': 'Rice / Corn / Vegetable', 'severity': 'Medium',
        'symptoms': 'Small circular spots with dark border and lighter center on leaves.',
        'causes': 'Fungal or bacterial infection. Worsens in wet, humid conditions.',
        'treatments_en': ['Spray copper oxychloride or chlorothalonil','Remove affected leaves','Reduce leaf wetness by improving spacing','Avoid fertilizer excess','Water at base of plant'],
        'treatments_fil': ['Mag-spray ng copper oxychloride o chlorothalonil','Alisin ang apektadong dahon','Bawasan ang pagkabasa ng dahon','Iwasan ang labis na pataba','Diligan sa puno ng halaman'],
        'prevention': 'Avoid overhead watering. Ensure good air circulation.',
        'urgency': 'Act within 7 days',
        'color': '#f97316'
    },
    'yellow': {
        'name': 'Chlorosis / Yellowing', 'name_fil': 'Panilaw ng Dahon',
        'crop': 'General / Any crop', 'severity': 'Low-Medium',
        'symptoms': 'Leaves turn pale yellow or yellow-green. May start at leaf edges or between veins.',
        'causes': 'Nutrient deficiency (iron, nitrogen, or magnesium), overwatering, or root damage.',
        'treatments_en': ['Apply chelated iron or complete fertilizer','Check soil pH — adjust if needed','Reduce watering frequency','Ensure proper drainage','Soil test recommended'],
        'treatments_fil': ['Mag-apply ng chelated iron o complete fertilizer','I-check ang soil pH','Bawasan ang pagdilig','Siguraduhin ang drainage','Inirerekumenda ang soil test'],
        'prevention': 'Regular soil testing. Balanced fertilization program.',
        'urgency': 'Monitor for 2 weeks',
        'color': '#eab308'
    },
    'healthy': {
        'name': 'No Disease Detected', 'name_fil': 'Walang Sakit',
        'crop': 'General', 'severity': 'None',
        'symptoms': 'Crop appears healthy. Normal leaf color and structure observed.',
        'causes': 'No signs of disease, pest damage, or nutrient deficiency detected.',
        'treatments_en': ['Continue regular monitoring','Maintain current fertilization schedule','Ensure consistent irrigation','Scout fields weekly for early detection'],
        'treatments_fil': ['Ituloy ang regular na pagmomonitor','Panatilihin ang kasalukuyang schedule ng pataba','Siguraduhing consistent ang pagdilig','Weekly na inspeksyon ng bukid'],
        'prevention': 'Maintain good agricultural practices. Regular field scouting.',
        'urgency': 'No action needed',
        'color': '#22c55e'
    }
}

CROPS = ['Rice','Corn','Tomato','Eggplant','Pepper','Cabbage','Mongo','Banana','Pechay','Ampalaya','Kamote','Patatas','Upo','Sitaw','Kangkong']

# ═══════════════════════════════════════════
# DATABASE
# ═══════════════════════════════════════════
def get_db():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    return db

def init_db():
    db = get_db()
    db.executescript('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            farm_name TEXT DEFAULT '',
            location TEXT DEFAULT '',
            avatar_color TEXT DEFAULT '#84cc16',
            created_at TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS scans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            crop_type TEXT,
            image_path TEXT,
            disease_name TEXT,
            disease_name_fil TEXT,
            severity TEXT,
            confidence INTEGER DEFAULT 0,
            ai_method TEXT DEFAULT 'rule',
            raw_analysis TEXT,
            lang TEXT DEFAULT 'en',
            created_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        CREATE TABLE IF NOT EXISTS saved_locations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            lat REAL, lng REAL,
            type TEXT DEFAULT 'field',
            created_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
    ''')
    db.commit()
    count = db.execute('SELECT COUNT(*) FROM users').fetchone()[0]
    if count == 0:
        colors = ['#84cc16','#22c55e','#f97316','#eab308','#06b6d4']
        db.execute('INSERT INTO users (name,email,password,farm_name,location,avatar_color) VALUES (?,?,?,?,?,?)',
                   ('Demo Farmer','demo@cropsense.ph',generate_password_hash('demo123'),'Sta. Rosa Farm','Batangas',random.choice(colors)))
        db.commit()
    db.close()

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.',1)[1].lower() in ALLOWED_EXTENSIONS

# ═══════════════════════════════════════════
# AUTH
# ═══════════════════════════════════════════
def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

@app.route('/')
def index():
    return redirect(url_for('dashboard') if 'user_id' in session else url_for('login'))

@app.route('/login', methods=['GET','POST'])
def login():
    error = None
    if request.method == 'POST':
        email = request.form.get('email','').strip()
        password = request.form.get('password','')
        db = get_db()
        user = db.execute('SELECT * FROM users WHERE email=?',(email,)).fetchone()
        db.close()
        if user and check_password_hash(user['password'], password):
            session.update({'user_id':user['id'],'user_name':user['name'],
                           'avatar_color':user['avatar_color'],'farm_name':user['farm_name']})
            return redirect(url_for('dashboard'))
        error = 'Invalid email or password.'
    return render_template('login.html', error=error)

@app.route('/register', methods=['GET','POST'])
def register():
    error = None
    if request.method == 'POST':
        name      = request.form.get('name','').strip()
        email     = request.form.get('email','').strip()
        password  = request.form.get('password','')
        farm_name = request.form.get('farm_name','').strip()
        location  = request.form.get('location','').strip()
        color     = random.choice(['#84cc16','#22c55e','#f97316','#eab308','#06b6d4','#a78bfa'])
        if not name or not email or not password:
            error = 'All fields required.'
        else:
            try:
                db = get_db()
                db.execute('INSERT INTO users (name,email,password,farm_name,location,avatar_color) VALUES (?,?,?,?,?,?)',
                           (name,email,generate_password_hash(password),farm_name,location,color))
                db.commit()
                user = db.execute('SELECT * FROM users WHERE email=?',(email,)).fetchone()
                db.close()
                session.update({'user_id':user['id'],'user_name':name,
                               'avatar_color':color,'farm_name':farm_name})
                return redirect(url_for('dashboard'))
            except sqlite3.IntegrityError:
                error = 'Email already registered.'
    return render_template('register.html', error=error)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

# ═══════════════════════════════════════════
# DASHBOARD
# ═══════════════════════════════════════════
@app.route('/dashboard')
@login_required
def dashboard():
    db = get_db()
    recent = db.execute('SELECT * FROM scans WHERE user_id=? ORDER BY created_at DESC LIMIT 5',(session['user_id'],)).fetchall()
    total  = db.execute('SELECT COUNT(*) FROM scans WHERE user_id=?',(session['user_id'],)).fetchone()[0]
    alerts = db.execute("SELECT COUNT(*) FROM scans WHERE user_id=? AND severity IN ('High','Critical')",(session['user_id'],)).fetchone()[0]
    healthy= db.execute("SELECT COUNT(*) FROM scans WHERE user_id=? AND severity='None'",(session['user_id'],)).fetchone()[0]
    db.close()
    return render_template('dashboard.html', recent=recent, total=total, alerts=alerts, healthy=healthy, crops=CROPS)

# ═══════════════════════════════════════════
# SCAN — main feature
# ═══════════════════════════════════════════
@app.route('/scan', methods=['GET','POST'])
@login_required
def scan():
    return render_template('scan.html', crops=CROPS)

@app.route('/analyze', methods=['POST'])
@login_required
def analyze():
    crop_type = request.form.get('crop_type','Unknown')
    lang      = request.form.get('lang','en')
    image_path = None
    image_b64  = None

    # Handle image
    if 'image' in request.files and request.files['image'].filename:
        f = request.files['image']
        if allowed_file(f.filename):
            fname = f'{session["user_id"]}_{int(datetime.now().timestamp())}_{secure_filename(f.filename)}'
            save_path = os.path.join(UPLOAD_FOLDER, fname)
            f.save(save_path)
            image_path = save_path
            with open(save_path, 'rb') as img:
                image_b64 = base64.b64encode(img.read()).decode()

    # Try Claude Vision API first
    result = None
    ai_method = 'rule'
    if image_b64 and ANTHROPIC_API_KEY:
        result = analyze_with_claude(image_b64, crop_type, lang, f.content_type if f else 'image/jpeg')
        if result:
            ai_method = 'claude'

    # Fallback: rule-based
    if not result:
        result = analyze_rule_based(image_path or '', crop_type, lang)
        ai_method = 'rule'

    confidence = result.get('confidence', 75)

    db = get_db()
    db.execute('''INSERT INTO scans (user_id,crop_type,image_path,disease_name,disease_name_fil,
                  severity,confidence,ai_method,raw_analysis,lang)
                  VALUES (?,?,?,?,?,?,?,?,?,?)''',
               (session['user_id'], crop_type, image_path,
                result['name'], result.get('name_fil', result['name']),
                result['severity'], confidence, ai_method,
                json.dumps(result), lang))
    db.commit()
    scan_id = db.execute('SELECT last_insert_rowid()').fetchone()[0]
    db.close()

    return redirect(url_for('result', scan_id=scan_id))

def analyze_with_claude(image_b64, crop_type, lang, mime_type='image/jpeg'):
    try:
        lang_instruction = 'Respond in Filipino (Tagalog) language.' if lang == 'fil' else 'Respond in English.'
        prompt = f"""You are an expert agricultural plant pathologist analyzing a crop photo.
Crop type: {crop_type}
{lang_instruction}

Analyze this image and respond ONLY with a valid JSON object (no markdown, no extra text):
{{
  "name": "disease name in English",
  "name_fil": "disease name in Filipino",
  "crop": "affected crop",
  "severity": "None|Low|Medium|High|Critical",
  "confidence": <integer 0-100>,
  "symptoms": "what you observe in the image",
  "causes": "likely cause",
  "treatments_en": ["step 1", "step 2", "step 3", "step 4", "step 5"],
  "treatments_fil": ["hakbang 1", "hakbang 2", "hakbang 3", "hakbang 4", "hakbang 5"],
  "prevention": "prevention advice",
  "urgency": "timeframe to act",
  "color": "#hex color based on severity (green=healthy, yellow=low, orange=medium, red=high)"
}}

If the image is not a plant or is unclear, set severity to "Unknown" and explain in symptoms."""

        resp = requests.post(
            'https://api.anthropic.com/v1/messages',
            headers={'x-api-key': ANTHROPIC_API_KEY, 'anthropic-version': '2023-06-01', 'content-type': 'application/json'},
            json={
                'model': 'claude-opus-4-5',
                'max_tokens': 1024,
                'messages': [{
                    'role': 'user',
                    'content': [
                        {'type': 'image', 'source': {'type': 'base64', 'media_type': mime_type, 'data': image_b64}},
                        {'type': 'text', 'text': prompt}
                    ]
                }]
            },
            timeout=30
        )
        if resp.status_code == 200:
            text = resp.json()['content'][0]['text'].strip()
            # Strip markdown fences if present
            if text.startswith('```'):
                text = text.split('```')[1]
                if text.startswith('json'):
                    text = text[4:]
            return json.loads(text.strip())
    except Exception as e:
        print(f'Claude API error: {e}')
    return None

def analyze_rule_based(image_path, crop_type, lang):
    fname = os.path.basename(image_path).lower() if image_path else ''
    for keyword, data in DISEASE_KB.items():
        if keyword in fname:
            d = dict(data)
            d['confidence'] = random.randint(68, 85)
            return d
    # Default: show healthy with low confidence for demo
    d = dict(DISEASE_KB['healthy'])
    d['confidence'] = random.randint(55, 72)
    d['symptoms'] = f'No clear disease markers detected for {crop_type}. Manual inspection recommended.'
    return d

# ═══════════════════════════════════════════
# RESULT
# ═══════════════════════════════════════════
@app.route('/result/<int:scan_id>')
@login_required
def result(scan_id):
    db = get_db()
    scan = db.execute('SELECT * FROM scans WHERE id=? AND user_id=?',(scan_id,session['user_id'])).fetchone()
    db.close()
    if not scan:
        return redirect(url_for('dashboard'))
    data = json.loads(scan['raw_analysis']) if scan['raw_analysis'] else {}
    return render_template('result.html', scan=scan, data=data)

# ═══════════════════════════════════════════
# HISTORY
# ═══════════════════════════════════════════
@app.route('/history')
@login_required
def history():
    db = get_db()
    scans = db.execute('SELECT * FROM scans WHERE user_id=? ORDER BY created_at DESC',(session['user_id'],)).fetchall()
    db.close()
    return render_template('history.html', scans=scans)

@app.route('/delete-scan/<int:scan_id>', methods=['POST'])
@login_required
def delete_scan(scan_id):
    db = get_db()
    db.execute('DELETE FROM scans WHERE id=? AND user_id=?',(scan_id,session['user_id']))
    db.commit()
    db.close()
    return redirect(url_for('history'))

# ═══════════════════════════════════════════
# AGRI-STORE MAP
# ═══════════════════════════════════════════
@app.route('/map')
@login_required
def agri_map():
    return render_template('map.html')

# ═══════════════════════════════════════════
# PROFILE
# ═══════════════════════════════════════════
@app.route('/profile', methods=['GET','POST'])
@login_required
def profile():
    db = get_db()
    if request.method == 'POST':
        name      = request.form.get('name','').strip()
        farm_name = request.form.get('farm_name','').strip()
        location  = request.form.get('location','').strip()
        db.execute('UPDATE users SET name=?,farm_name=?,location=? WHERE id=?',
                   (name,farm_name,location,session['user_id']))
        db.commit()
        session['user_name'] = name
        session['farm_name'] = farm_name
    user = db.execute('SELECT * FROM users WHERE id=?',(session['user_id'],)).fetchone()
    stats = db.execute('''SELECT
        COUNT(*) as total,
        SUM(CASE WHEN severity="None" THEN 1 ELSE 0 END) as healthy,
        SUM(CASE WHEN severity IN ("High","Critical") THEN 1 ELSE 0 END) as critical
        FROM scans WHERE user_id=?''',(session['user_id'],)).fetchone()
    db.close()
    return render_template('profile.html', user=user, stats=stats)

# ═══════════════════════════════════════════
# API: offline disease KB
# ═══════════════════════════════════════════
@app.route('/api/diseases')
def api_diseases():
    return jsonify({k: {'name':v['name'],'name_fil':v['name_fil'],'severity':v['severity']} for k,v in DISEASE_KB.items()})

@app.route('/api/scan-stats')
@login_required
def api_scan_stats():
    db = get_db()
    rows = db.execute('''SELECT disease_name, COUNT(*) as cnt FROM scans
        WHERE user_id=? GROUP BY disease_name ORDER BY cnt DESC LIMIT 6''',(session['user_id'],)).fetchall()
    db.close()
    return jsonify([{'disease':r['disease_name'],'count':r['cnt']} for r in rows])

init_db()
if __name__ == '__main__':
    app.run(debug=True)
