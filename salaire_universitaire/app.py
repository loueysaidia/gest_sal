from flask import Flask, render_template, request, redirect, url_for, flash, session
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
import sqlite3
from datetime import datetime, date
from dateutil.relativedelta import relativedelta

app = Flask(__name__)
app.config.from_object('config.Config')

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

def get_db():
    conn = sqlite3.connect('database.db')
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    db = get_db()
    db.executescript('''
        -- Tables principales
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY, username TEXT UNIQUE, 
            password TEXT, role TEXT, nom TEXT
        );
        
        CREATE TABLE IF NOT EXISTS grades (
            id INTEGER PRIMARY KEY, nom_grade TEXT, indice_base INTEGER, categorie TEXT
        );
        
        CREATE TABLE IF NOT EXISTS echelons (
            id INTEGER PRIMARY KEY, grade_id INTEGER, numero INTEGER, 
            gain_indice INTEGER, duree_mois INTEGER
        );
        
        CREATE TABLE IF NOT EXISTS employes (
            id INTEGER PRIMARY KEY, nom TEXT, prenom TEXT, grade_id INTEGER, 
            echelon_id INTEGER, date_recrutement TEXT, poste TEXT, 
            situation_familiale TEXT, nb_enfants INTEGER
        );
        
        CREATE TABLE IF NOT EXISTS fiches_paie (
            id INTEGER PRIMARY KEY, employe_id INTEGER, mois TEXT, annee TEXT,
            brut REAL, cnas REAL, irg REAL, net REAL, date_generation TEXT
        );
        
        CREATE TABLE IF NOT EXISTS irg_bareme (
            id INTEGER PRIMARY KEY, tranche_min REAL, tranche_max REAL, 
            taux REAL, deduction REAL
        );
    ''')
    
    # Données par défaut
    db.execute("INSERT OR IGNORE INTO users VALUES (1,'admin','admin123','Admin RH','Directeur RH')")
    db.execute("INSERT OR IGNORE INTO users VALUES (2,'paie','paie123','Gestionnaire','Ahmed Paie')")
    
    # Exemples de grades
    db.execute("INSERT OR IGNORE INTO grades (nom_grade, indice_base, categorie) VALUES ('Maître de Conférences A', 1200, 'MC')")
    db.execute("INSERT OR IGNORE INTO echelons (grade_id, numero, gain_indice, duree_mois) VALUES (1,1,0,24), (1,2,50,36), (1,3,85,48)")
    
    # Barème IRG
    bareme = [(0,20000,0,0),(20001,40000,20,4000),(40001,80000,30,8000),
              (80001,160000,33,10400),(160001,320000,36,15200),(320001,99999999,40,28000)]
    for b in bareme:
        db.execute("INSERT OR IGNORE INTO irg_bareme (tranche_min, tranche_max, taux, deduction) VALUES (?,?,?,?)", b)
    
    db.commit()

@login_manager.user_loader
def load_user(user_id):
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return User(user) if user else None

class User(UserMixin):
    def __init__(self, user):
        self.id = user['id']
        self.username = user['username']
        self.role = user['role']
        self.nom = user['nom']

# ====================== CALCUL SALAIRE ======================
def calculer_salaire(employe_id, mois=None, annee=None):
    db = get_db()
    emp = db.execute("SELECT * FROM employes WHERE id = ?", (employe_id,)).fetchone()
    if not emp: return None
    
    grade = db.execute("SELECT * FROM grades WHERE id = ?", (emp['grade_id'],)).fetchone()
    echelon = db.execute("SELECT * FROM echelons WHERE id = ?", (emp['echelon_id'],)).fetchone()
    
    valeur_point = 45.0  # Paramétrable plus tard
    
    indice_total = grade['indice_base'] + (echelon['gain_indice'] if echelon else 0)
    salaire_base = indice_total * valeur_point
    
    # Primes (exemple simplifié)
    prime_rendement = salaire_base * 0.40
    indemnite_doc = 3000
    anciennete_ans = (date.today() - datetime.strptime(emp['date_recrutement'], '%Y-%m-%d').date()).days / 365
    indemnite_anciennete = anciennete_ans * 0.01 * salaire_base
    
    brut = salaire_base + prime_rendement + indemnite_doc + indemnite_anciennete + 2000  # Zone + autres
    
    # CNAS
    cnas = brut * 0.09
    
    # IRG
    base_irg = brut - cnas
    irg = 0
    baremes = db.execute("SELECT * FROM irg_bareme ORDER BY tranche_min").fetchall()
    for b in baremes:
        if base_irg <= b['tranche_max']:
            irg = (base_irg * b['taux']/100) - b['deduction']
            break
    
    net = brut - cnas - max(irg, 0)
    
    return {
        'employe': emp, 'grade': grade, 'echelon': echelon,
        'indice_total': indice_total, 'salaire_base': round(salaire_base,2),
        'brut': round(brut,2), 'cnas': round(cnas,2), 'irg': round(irg,2),
        'net': round(net,2), 'anciennete_ans': round(anciennete_ans,1)
    }

# ====================== ROUTES ======================
@app.route('/')
def index():
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        db = get_db()
        user = db.execute("SELECT * FROM users WHERE username=? AND password=?", (username, password)).fetchone()
        if user:
            login_user(User(user))
            return redirect(url_for('dashboard'))
        flash('Identifiants incorrects')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    db = get_db()
    total_emp = db.execute("SELECT COUNT(*) FROM employes").fetchone()[0]
    return render_template('dashboard.html', total_emp=total_emp or 0)

@app.route('/employes')
@login_required
def employes():
    db = get_db()
    employes_list = db.execute("""
        SELECT e.*, g.nom_grade 
        FROM employes e 
        LEFT JOIN grades g ON e.grade_id = g.id
    """).fetchall()
    return render_template('employes.html', employes=employes_list)

@app.route('/employe/nouveau', methods=['GET', 'POST'])
@login_required
def nouvel_employe():
    if request.method == 'POST':
        db = get_db()
        try:
            db.execute("""INSERT INTO employes 
                (nom, prenom, grade_id, echelon_id, date_recrutement, poste, situation_familiale, nb_enfants)
                VALUES (?,?,?,?,?,?,?,?)""", (
                    request.form['nom'], 
                    request.form['prenom'], 
                    int(request.form['grade_id']), 
                    int(request.form['echelon_id']),
                    request.form['date_recrutement'], 
                    request.form['poste'],
                    "Célibataire",                    # Valeur par défaut temporaire
                    int(request.form.get('nb_enfants', 0))
                ))
            db.commit()
            flash('✅ Employé ajouté avec succès !', 'success')
            return redirect(url_for('employes'))
        except Exception as e:
            flash(f'Erreur : {str(e)}', 'danger')
            return redirect(url_for('nouvel_employe'))

    # GET request
    db = get_db()
    grades = db.execute("SELECT * FROM grades").fetchall()
    echelons = db.execute("SELECT * FROM echelons").fetchall()
    return render_template('employe_form.html', grades=grades, echelons=echelons)

@app.route('/calcul/<int:employe_id>')
@login_required
def calcul_salaire_page(employe_id):
    result = calculer_salaire(employe_id)
    return render_template('calcul_salaire.html', result=result, employe_id=employe_id)

@app.route('/fiche_paie/<int:employe_id>')
@login_required
def fiche_paie(employe_id):
    result = calculer_salaire(employe_id)
    return render_template('fiche_paie.html', result=result)

if __name__ == '__main__':
    init_db()
    app.run(debug=True)