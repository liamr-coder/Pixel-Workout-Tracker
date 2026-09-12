import streamlit as st
import sqlite3
import pandas as pd
import re
import os
import json
import plotly.express as px
import plotly.graph_objects as go

st.set_page_config(page_title="Academic Periodisation Tracker", layout="wide")

if 'undo_stack' not in st.session_state:
    st.session_state.undo_stack = []

# --- TIER 1: EXPANDED ALIAS THESAURUS ---
EXERCISE_THESAURUS = {
    "hammy curl": "leg curl", "hamstring curl": "leg curl", "nordic curl": "nordic",
    "preacher curl": "bicep curl", "spider curl": "bicep curl", "hammer curl": "hammer curl",
    "bicep curl": "bicep curl", "ez bar curl": "bicep curl", "barbell curl": "bicep curl",
    "chest press": "bench press", "db press": "dumbbell press", "military press": "overhead press",
    "shoulder press": "overhead press", "ohp": "overhead press", "push press": "overhead press",
    "strict press": "overhead press", "leg press": "leg press", "rdl": "romanian deadlift",
    "rdls": "romanian deadlift", "stiff leg": "romanian deadlift", "sldl": "romanian deadlift",
    "sumo deadlift": "sumo deadlift", "trap bar": "hex bar deadlift", "hex bar": "hex bar deadlift",
    "skullcrusher": "tricep extension", "skull crusher": "tricep extension",
    "french press": "tricep extension", "pushdown": "tricep pushdown", "push down": "tricep pushdown",
    "leg ext": "leg extension", "calf raise": "calf raise", "lateral raise": "lateral raise",
    "lat raise": "lateral raise", "front raise": "front raise", "delt raise": "lateral raise",
    "pec deck": "chest fly", "cable cross": "chest fly", "crossover": "chest fly",
    "rear delt fly": "reverse fly", "reverse pec deck": "reverse fly", "lat pulldown": "lat pulldown",
    "pull down": "lat pulldown", "chin up": "pull up", "squats": "squat", "deadlifts": "deadlift",
    "lunges": "lunge", "rows": "row", "curls": "curl", "extensions": "extension", "raises": "raise",
    "flies": "fly", "presses": "press"
}

# OPTIMISATION 2: PRE-COMPILED REGULAR EXPRESSIONS (O(1) Memory Lookup)
COMPILED_THESAURUS = {
    re.compile(rf'\b{alias}\b'): canonical 
    for alias, canonical in EXERCISE_THESAURUS.items()
}

# --- TIER 3: EXHAUSTIVE ANATOMICAL FALLBACK DICTIONARY ---
GENERIC_ANATOMY_FALLBACK = {
    "leg curl": {"Hamstrings": 1.0}, "nordic": {"Hamstrings": 1.0, "Glutes": 0.5},
    "leg extension": {"Quads": 1.0}, "leg press": {"Quads": 1.0, "Glutes": 0.5},
    "hack squat": {"Quads": 1.0, "Glutes": 0.5}, "front squat": {"Quads": 1.0, "Glutes": 0.5, "Erectors": 0.5},
    "split squat": {"Quads": 1.0, "Glutes": 0.5}, "bulgarian": {"Quads": 1.0, "Glutes": 0.5},
    "goblet squat": {"Quads": 1.0, "Glutes": 0.5}, "sumo deadlift": {"Glutes": 1.0, "Quads": 0.5, "Hamstrings": 0.5, "Adductors": 0.5},
    "romanian deadlift": {"Hamstrings": 1.0, "Glutes": 1.0, "Erectors": 0.5}, "good morning": {"Hamstrings": 1.0, "Glutes": 1.0, "Erectors": 0.5},
    "hip thrust": {"Glutes": 1.0, "Hamstrings": 0.5}, "glute bridge": {"Glutes": 1.0},
    "calf raise": {"Calves": 1.0}, "seated calf": {"Calves": 1.0}, "adductor": {"Adductors": 1.0},
    "abductor": {"Abductors": 1.0}, "lunge": {"Quads": 1.0, "Glutes": 0.5}, "squat": {"Quads": 1.0, "Glutes": 0.5}, 
    "deadlift": {"Hamstrings": 1.0, "Glutes": 1.0, "Erectors": 0.5, "Upper Back": 0.5}, 
    "bench press": {"Chest": 1.0, "Front Delt": 0.5, "Triceps": 0.5}, "incline press": {"Chest": 1.0, "Front Delt": 0.5, "Triceps": 0.5},
    "decline press": {"Chest": 1.0, "Triceps": 0.5}, "push up": {"Chest": 1.0, "Front Delt": 0.5, "Triceps": 0.5},
    "dip": {"Chest": 1.0, "Triceps": 0.5, "Front Delt": 0.5}, "chest fly": {"Chest": 1.0},
    "overhead press": {"Front Delt": 1.0, "Lateral Delt": 0.5, "Triceps": 0.5}, "arnold press": {"Front Delt": 1.0, "Lateral Delt": 0.5, "Triceps": 0.5},
    "lateral raise": {"Lateral Delt": 1.0}, "front raise": {"Front Delt": 1.0}, "tricep extension": {"Triceps": 1.0},
    "tricep pushdown": {"Triceps": 1.0}, "kickback": {"Triceps": 1.0}, "pull up": {"Lats": 1.0, "Biceps": 0.5, "Upper Back": 0.5},
    "lat pulldown": {"Lats": 1.0, "Biceps": 0.5, "Upper Back": 0.5}, "chin up": {"Lats": 1.0, "Biceps": 1.0},
    "barbell row": {"Upper Back": 1.0, "Lats": 0.5, "Biceps": 0.5}, "dumbbell row": {"Lats": 1.0, "Upper Back": 0.5, "Biceps": 0.5},
    "cable row": {"Upper Back": 1.0, "Lats": 0.5, "Biceps": 0.5}, "t bar row": {"Upper Back": 1.0, "Lats": 0.5, "Biceps": 0.5},
    "chest supported row": {"Upper Back": 1.0, "Biceps": 0.5}, "seal row": {"Upper Back": 1.0, "Biceps": 0.5},
    "face pull": {"Rear Delt": 1.0, "Upper Back": 0.5}, "reverse fly": {"Rear Delt": 1.0, "Upper Back": 0.5},
    "shrug": {"Upper Back": 1.0}, "bicep curl": {"Biceps": 1.0}, "hammer curl": {"Biceps": 1.0, "Forearms": 0.5},
    "crunch": {"Abdominals": 1.0}, "plank": {"Abdominals": 1.0}, "leg raise": {"Abdominals": 1.0},
    "sit up": {"Abdominals": 1.0}, "russian twist": {"Abdominals": 1.0}, "ab wheel": {"Abdominals": 1.0},
    "press": {"Chest": 1.0, "Front Delt": 0.5, "Triceps": 0.5}, "row": {"Upper Back": 1.0, "Lats": 0.5, "Biceps": 0.5},
    "curl": {"Biceps": 1.0}, "extension": {"Triceps": 1.0}, "fly": {"Chest": 1.0}, "raise": {"Lateral Delt": 1.0},
    "pulldown": {"Lats": 1.0, "Biceps": 0.5}
}

def standardise_exercise_name(name):
    name = str(name).lower().strip()
    for pattern, canonical in COMPILED_THESAURUS.items():
        name = pattern.sub(canonical, name)
    return name

@st.cache_data
def load_anatomy_database(file_path="anatomy.json"):
    if not os.path.exists(file_path):
        return {}
    try:
        with open(file_path, 'r') as f:
            return json.load(f)
    except Exception:
        return {}

ANATOMY_MAP = load_anatomy_database()

# OPTIMISATION 4: AGGRESSIVE PRAGMA MEMORY ALLOCATION
@st.cache_resource
def get_db_connection():
    conn = sqlite3.connect("workout_data.db", check_same_thread=False)
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;") 
    conn.execute("PRAGMA cache_size = -64000;")  
    conn.execute("PRAGMA temp_store = MEMORY;")  
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn

conn = get_db_connection()

def init_db():
    cursor = conn.cursor()
    cursor.execute("""CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE)""")
    
    # Defensive schema migration for anthropometrics
    try:
        cursor.execute("ALTER TABLE users ADD COLUMN age INTEGER DEFAULT 25")
        cursor.execute("ALTER TABLE users ADD COLUMN height REAL DEFAULT 175.26")
        cursor.execute("ALTER TABLE users ADD COLUMN gender TEXT DEFAULT 'Male'")
    except sqlite3.OperationalError:
        pass # Columns already exist

    cursor.execute("""CREATE TABLE IF NOT EXISTS mesocycles (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, name TEXT NOT NULL, total_weeks INTEGER DEFAULT 4, is_deleted INTEGER DEFAULT 0, FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE)""")
    cursor.execute("""CREATE TABLE IF NOT EXISTS workout_days (id INTEGER PRIMARY KEY AUTOINCREMENT, mesocycle_id INTEGER, day_name TEXT NOT NULL, is_deleted INTEGER DEFAULT 0, FOREIGN KEY(mesocycle_id) REFERENCES mesocycles(id) ON DELETE CASCADE)""")
    cursor.execute("""CREATE TABLE IF NOT EXISTS exercises (id INTEGER PRIMARY KEY AUTOINCREMENT, day_id INTEGER, name TEXT NOT NULL, target_sets INTEGER NOT NULL, target_reps TEXT NOT NULL, target_rir TEXT NOT NULL, is_deleted INTEGER DEFAULT 0, FOREIGN KEY(day_id) REFERENCES workout_days(id) ON DELETE CASCADE)""")
    cursor.execute("""CREATE TABLE IF NOT EXISTS set_logs (id INTEGER PRIMARY KEY AUTOINCREMENT, exercise_id INTEGER, week_num INTEGER NOT NULL, set_num INTEGER NOT NULL, actual_weight TEXT, actual_reps TEXT, FOREIGN KEY(exercise_id) REFERENCES exercises(id) ON DELETE CASCADE, UNIQUE(exercise_id, week_num, set_num))""")
    cursor.execute("""CREATE TABLE IF NOT EXISTS daily_metrics (id INTEGER PRIMARY KEY AUTOINCREMENT, mesocycle_id INTEGER NOT NULL, week_num INTEGER NOT NULL, day_id INTEGER NOT NULL, body_mass REAL, borg_rpe INTEGER, FOREIGN KEY(mesocycle_id) REFERENCES mesocycles(id) ON DELETE CASCADE, FOREIGN KEY(day_id) REFERENCES workout_days(id) ON DELETE CASCADE, UNIQUE(mesocycle_id, week_num, day_id))""")
    conn.commit()

init_db()

def anthropometric_norm_model(exercise_name, age, height, gender, body_mass):
    if not body_mass or body_mass <= 0: return None
    
    base_multipliers = {
        "deadlift": 1.5, "squat": 1.2, "bench press": 1.0, 
        "romanian deadlift": 1.1, "pull up": 0.9, "row": 0.8, 
        "overhead press": 0.65, "leg press": 2.0, "curl": 0.35, "extension": 0.35
    }
    
    ex_clean = standardise_exercise_name(exercise_name)
    multiplier = 0.5 
    for key, val in base_multipliers.items():
        if key in ex_clean:
            multiplier = val
            break
            
    gender_factor = 1.0 if gender == "Male" else 0.62
    
    age_factor = 1.0
    if age > 35:
        age_factor = 1.0 - ((age - 35) * 0.008) 
    elif age < 18:
        age_factor = 0.85
        
    height_factor = (175.0 / height) ** 0.5 if height > 0 else 1.0
    
    return body_mass * multiplier * gender_factor * age_factor * height_factor

def execute_soft_delete(table, item_id, item_name):
    conn.cursor().execute(f"UPDATE {table} SET is_deleted = 1 WHERE id = ?", (item_id,))
    conn.commit()
    st.session_state.undo_stack.append({"table": table, "id": item_id, "name": item_name})
    if len(st.session_state.undo_stack) > 5:
        st.session_state.undo_stack.pop(0)

# --- SIDEBAR: ATHLETE & UNDO MANAGEMENT ---
with st.sidebar:
    st.header("👤 Athlete Management")
    users_df = pd.read_sql_query("SELECT id, name, age, height, gender FROM users", conn)
    
    if users_df.empty:
        st.warning("No athletes exist. Create a profile.")
        active_user_id = None
    else:
        user_options = dict(zip(users_df['id'], users_df['name']))
        active_user_id = st.selectbox("Active Athlete Profile", options=list(user_options.keys()), format_func=lambda x: user_options[x])
        
        active_user_data = users_df[users_df['id'] == active_user_id].iloc[0]
        with st.expander("⚙️ Edit Athlete Profile & Biometrics"):
            with st.form("edit_biometrics"):
                edit_age = st.number_input("Age", value=int(active_user_data['age']) if pd.notna(active_user_data['age']) else 25, min_value=12, max_value=100)
                edit_height = st.number_input("Height (cm)", value=float(active_user_data['height']) if pd.notna(active_user_data['height']) else 175.26, step=0.1)
                edit_gender = st.selectbox("Gender", ["Male", "Female", "Other"], index=["Male", "Female", "Other"].index(active_user_data['gender']) if pd.notna(active_user_data['gender']) and active_user_data['gender'] in ["Male", "Female", "Other"] else 0)
                if st.form_submit_button("Save Demographics"):
                    conn.cursor().execute("UPDATE users SET age=?, height=?, gender=? WHERE id=?", (edit_age, edit_height, edit_gender, active_user_id))
                    conn.commit()
                    st.rerun()

    with st.expander("➕ Register New Athlete"):
        with st.form("new_user_form"):
            new_user_name = st.text_input("Athlete Name")
            new_age = st.number_input("Age", value=22, min_value=12, max_value=100)
            new_height = st.number_input("Height (cm)", value=175.26, step=0.1)
            new_gender = st.selectbox("Gender", ["Male", "Female", "Other"])
            if st.form_submit_button("Register"):
                if new_user_name:
                    try:
                        conn.cursor().execute("INSERT INTO users (name, age, height, gender) VALUES (?, ?, ?, ?)", (new_user_name, new_age, new_height, new_gender))
                        conn.commit()
                        st.rerun()
                    except sqlite3.IntegrityError:
                        st.error("User already exists.")
    
    if not ANATOMY_MAP:
        st.warning("⚠️ anatomy.json missing. Using Universal Fallback dictionary only.")

    st.divider()
    st.header("↩️ Action History")
    if not st.session_state.undo_stack:
        st.caption("No recent deletions.")
    else:
        last_action = st.session_state.undo_stack[-1]
        st.info(f"Deleted: **{last_action['name']}**")
        if st.button("Undo Last Deletion", type="primary", use_container_width=True):
            conn.cursor().execute(f"UPDATE {last_action['table']} SET is_deleted = 0 WHERE id = ?", (last_action['id'],))
            conn.commit()
            st.session_state.undo_stack.pop()
            st.rerun()

if not active_user_id:
    st.stop()

# --- MAIN UI: MESOCYCLE ROUTING ---
st.title("Periodisation Tracker")

mesos_df = pd.read_sql_query("SELECT id, name, total_weeks FROM mesocycles WHERE user_id = ? AND is_deleted = 0", conn, params=(active_user_id,))

if mesos_df.empty:
    st.info("Initialise a training block to begin.")
    with st.form("create_first_meso"):
        new_meso_name = st.text_input("Block Name (e.g., 6-Week Hypertrophy)")
        if st.form_submit_button("Initialise Block"):
            conn.cursor().execute("INSERT INTO mesocycles (user_id, name, total_weeks) VALUES (?, ?, 4)", (active_user_id, new_meso_name))
            conn.commit()
            st.rerun()
    st.stop()

col1, col2, col3 = st.columns([2, 1, 1])

with col1:
    meso_options = dict(zip(mesos_df['id'], mesos_df['name']))
    selected_meso_id = st.selectbox("Select Block", options=list(meso_options.keys()), format_func=lambda x: meso_options[x])
    raw_weeks = mesos_df[mesos_df['id'] == selected_meso_id]['total_weeks'].values[0]
    total_weeks = int.from_bytes(raw_weeks, byteorder='little') if isinstance(raw_weeks, bytes) else int(raw_weeks)

with col2:
    week_options = list(range(1, total_weeks + 1))
    selected_week = st.selectbox("Select Microcycle", options=week_options, format_func=lambda x: f"Microcycle {x}")

with col3:
    st.markdown("<br>", unsafe_allow_html=True)
    with st.popover("⚙️ Block Settings"):
        st.write("Adjust Block Length")
        c1, c2 = st.columns(2)
        if c1.button("➖ Week"):
            conn.cursor().execute("UPDATE mesocycles SET total_weeks = ? WHERE id = ?", (max(1, total_weeks - 1), selected_meso_id))
            conn.commit()
            st.rerun()
        if c2.button("➕ Week"):
            conn.cursor().execute("UPDATE mesocycles SET total_weeks = ? WHERE id = ?", (total_weeks + 1, selected_meso_id))
            conn.commit()
            st.rerun()
        with st.form("add_meso_form"):
            st.write("Initialise New Block")
            new_m_name = st.text_input("Name")
            if st.form_submit_button("Create"):
                conn.cursor().execute("INSERT INTO mesocycles (user_id, name, total_weeks) VALUES (?, ?, 4)", (active_user_id, new_m_name))
                conn.commit()
                st.rerun()
        st.divider()
        if st.button("🗑️ Delete Current Block", type="primary"):
            execute_soft_delete("mesocycles", selected_meso_id, f"Block: {meso_options[selected_meso_id]}")
            st.rerun()

st.divider()

days_df = pd.read_sql_query("SELECT id, day_name FROM workout_days WHERE mesocycle_id = ? AND is_deleted = 0", conn, params=(selected_meso_id,))

with st.expander("➕ Add/Remove Workout Days"):
    with st.form("add_day_form"):
        new_day_name = st.text_input("New Day Name (e.g., Lower A)")
        if st.form_submit_button("Add Day"):
            conn.cursor().execute("INSERT INTO workout_days (mesocycle_id, day_name) VALUES (?, ?)", (selected_meso_id, new_day_name))
            conn.commit()
            st.rerun()

tab_names = ["📊 Block Overview"] + days_df['day_name'].tolist()
tabs = st.tabs(tab_names)

# --- TAB 0: ADVANCED DASHBOARD ---
with tabs[0]:
    st.header(f"{meso_options[selected_meso_id]} - Progression Metrics")
    
    vol_query = """
        SELECT sl.week_num, sl.actual_weight, sl.actual_reps, e.name as exercise_name, e.target_rir, wd.day_name
        FROM set_logs sl
        JOIN exercises e ON sl.exercise_id = e.id
        JOIN workout_days wd ON e.day_id = wd.id
        WHERE wd.mesocycle_id = ? AND e.is_deleted = 0 AND wd.is_deleted = 0
    """
    vol_df = pd.read_sql_query(vol_query, conn, params=(selected_meso_id,))
    metrics_df = pd.read_sql_query("SELECT week_num, AVG(body_mass) as avg_mass, AVG(borg_rpe) as avg_rpe FROM daily_metrics WHERE mesocycle_id = ? GROUP BY week_num", conn, params=(selected_meso_id,))
    
    if vol_df.empty:
        st.info("No training data has been logged for this block yet. Complete your sessions to view progression analytics.")
    else:
        # OPTIMISATION 3: RAPID PANDAS VECTORISATION
        vol_df['weight_val'] = vol_df['actual_weight'].astype(str).str.extract(r'([-+]?\d*\.\d+|\d+)', expand=False).astype(float).fillna(0.0)
        vol_df['reps_val'] = vol_df['actual_reps'].astype(str).str.extract(r'([-+]?\d*\.\d+|\d+)', expand=False).astype(float).fillna(0.0)
        vol_df['rir_val'] = vol_df['target_rir'].astype(str).str.extract(r'([-+]?\d*\.\d+|\d+)', expand=False).astype(float).fillna(0.0)
        
        vol_df['volume_load'] = vol_df['weight_val'] * vol_df['reps_val']
        vol_df = vol_df[vol_df['volume_load'] > 0].copy()

        # Vectorised Epley Formula Execution
        theoretical_reps = vol_df['reps_val'] + vol_df['rir_val']
        vol_df['e1RM'] = vol_df['weight_val'] * (1 + 0.0333 * theoretical_reps)
        vol_df.loc[(vol_df['weight_val'] == 0) | (vol_df['reps_val'] == 0), 'e1RM'] = 0

        kpi1, kpi2, kpi3, kpi4 = st.columns(4)
        kpi1.metric("Total Volume Lifted", f"{vol_df['volume_load'].sum():,.0f} kg")
        kpi2.metric("Sets Completed", f"{len(vol_df)}")
        avg_overall_bm = metrics_df['avg_mass'].mean() if not metrics_df.empty and pd.notna(metrics_df['avg_mass'].mean()) else 0
        kpi3.metric("Avg Body Mass", f"{avg_overall_bm:.1f} kg" if avg_overall_bm > 0 else "---")
        kpi4.metric("Avg Borg Readiness", f"{metrics_df['avg_rpe'].mean():.1f} / 10" if not metrics_df.empty and pd.notna(metrics_df['avg_rpe'].mean()) else "---")
        st.divider()

        radar_col1, radar_col2 = st.columns(2)
        weekly_vol_df = vol_df[vol_df['week_num'] == selected_week]
        
        muscle_vols = {}
        for _, row in weekly_vol_df.iterrows():
            ex_name = standardise_exercise_name(row['exercise_name'])
            distribution = None
            
            if ex_name in ANATOMY_MAP:
                distribution = ANATOMY_MAP[ex_name]
            else:
                for db_name in sorted(ANATOMY_MAP.keys(), key=len, reverse=True):
                    if db_name in ex_name:
                        distribution = ANATOMY_MAP[db_name]
                        break
                        
            if not distribution:
                for gen_name in sorted(GENERIC_ANATOMY_FALLBACK.keys(), key=len, reverse=True):
                    if gen_name in ex_name:
                        distribution = GENERIC_ANATOMY_FALLBACK[gen_name]
                        break
                        
            if distribution:
                for muscle, fraction in distribution.items():
                    muscle_vols[muscle] = muscle_vols.get(muscle, 0) + (1 * fraction)
        
        upper_body_muscles = ['Chest', 'Front Delt', 'Lateral Delt', 'Rear Delt', 'Abdominals', 'Upper Back', 'Lats', 'Biceps', 'Triceps', 'Forearms', 'Erectors']
        lower_body_muscles = ['Quads', 'Hamstrings', 'Calves', 'Adductors', 'Abductors', 'Glutes']
        
        with radar_col1:
            st.subheader(f"Upper Body Allocation (Week {selected_week})")
            upper_vols = {m: muscle_vols.get(m, 0) for m in upper_body_muscles}
            if sum(upper_vols.values()) > 0:
                radar_df_u = pd.DataFrame(dict(r=list(upper_vols.values()), theta=list(upper_vols.keys())))
                fig_u = px.line_polar(radar_df_u, r='r', theta='theta', line_close=True, markers=True, color_discrete_sequence=['#4C78A8'])
                fig_u.update_traces(fill='toself', fillcolor='rgba(76, 120, 168, 0.4)')
                fig_u.update_layout(polar=dict(radialaxis=dict(visible=True)), showlegend=False, paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)')
                st.plotly_chart(fig_u, use_container_width=True)
            else:
                st.caption("No upper body volume logged in this microcycle.")

        with radar_col2:
            st.subheader(f"Lower Body Allocation (Week {selected_week})")
            lower_vols = {m: muscle_vols.get(m, 0) for m in lower_body_muscles}
            if sum(lower_vols.values()) > 0:
                radar_df_l = pd.DataFrame(dict(r=list(lower_vols.values()), theta=list(lower_vols.keys())))
                fig_l = px.line_polar(radar_df_l, r='r', theta='theta', line_close=True, markers=True, color_discrete_sequence=['#54A24B'])
                fig_l.update_traces(fill='toself', fillcolor='rgba(84, 162, 75, 0.4)')
                fig_l.update_layout(polar=dict(radialaxis=dict(visible=True)), showlegend=False, paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)')
                st.plotly_chart(fig_l, use_container_width=True)
            else:
                st.caption("No lower body volume logged in this microcycle.")

        st.divider()

        st.subheader("📈 Strength Adaptation: e1RM Progression")
        st.caption("Tracking true neuromuscular adaptation via Epley Formula (factoring Reps in Reserve) alongside absolute load.")
        
        unique_exercises = vol_df['exercise_name'].unique()
        if len(unique_exercises) > 0:
            c_select, c_metric = st.columns([1, 1])
            with c_select:
                sel_ex = st.selectbox("Select Movement to Analyze", unique_exercises)
            
            ex_trend = vol_df[vol_df['exercise_name'] == sel_ex].groupby('week_num').agg(
                Max_e1RM=('e1RM', 'max'),
                Max_Weight=('weight_val', 'max')
            ).reset_index()
            
            max_e1rm_achieved = ex_trend['Max_e1RM'].max()
            
            with c_metric:
                u_age = active_user_data['age']
                u_height = active_user_data['height']
                u_gender = active_user_data['gender']
                
                if avg_overall_bm > 0 and pd.notna(u_age) and pd.notna(u_height) and pd.notna(u_gender):
                    pop_norm = anthropometric_norm_model(sel_ex, int(u_age), float(u_height), str(u_gender), avg_overall_bm)
                    if pop_norm:
                        diff_pct = ((max_e1rm_achieved - pop_norm) / pop_norm) * 100
                        diff_str = f"+{diff_pct:.1f}%" if diff_pct > 0 else f"{diff_pct:.1f}%"
                        st.metric(label=f"Strength vs Population Baseline ({sel_ex.title()})", value=f"{max_e1rm_achieved:.1f} kg", delta=diff_str)
                        st.caption(f"*Expected baseline for {u_gender.lower()}, age {int(u_age)}: ~{pop_norm:.1f} kg*")
                    else:
                        st.caption("Normative demographic data unavailable for this specific isolation movement.")
                else:
                    st.info("Log your daily body mass in the microcycle tabs to generate anthropometric comparisons.")
            
            fig_e1rm = go.Figure()
            
            fig_e1rm.add_trace(go.Scatter(
                x=ex_trend['week_num'], 
                y=ex_trend['Max_e1RM'],
                mode='lines+markers', 
                name='Estimated 1RM (e1RM)',
                line=dict(color='#F58518', width=4),
                marker=dict(size=10, symbol='circle')
            ))
            
            fig_e1rm.add_trace(go.Scatter(
                x=ex_trend['week_num'], 
                y=ex_trend['Max_Weight'],
                mode='lines+markers', 
                name='Heaviest Working Load',
                line=dict(color='#888888', width=2, dash='dash'),
                marker=dict(size=8, symbol='square')
            ))
            
            fig_e1rm.update_layout(
                xaxis=dict(tickmode='linear', dtick=1, title="Microcycle (Week)", showgrid=False),
                yaxis=dict(title="Load (kg)", showgrid=True, gridcolor='rgba(255,255,255,0.1)'),
                paper_bgcolor='rgba(0,0,0,0)', 
                plot_bgcolor='rgba(0,0,0,0)',
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                margin=dict(l=0, r=0, t=40, b=0)
            )
            
            st.plotly_chart(fig_e1rm, use_container_width=True)

# --- ISOLATED FRAGMENT FOR DAILY LOGGING ---
@st.fragment
def render_daily_tracker(day_id, day_name, selected_week, selected_meso_id):
    st.write(f"### {day_name} - Microcycle {selected_week}")
    
    c_metrics1, c_metrics2, _ = st.columns([1, 1, 2])
    
    cursor = conn.cursor()
    cursor.execute("SELECT body_mass, borg_rpe FROM daily_metrics WHERE mesocycle_id = ? AND week_num = ? AND day_id = ?", (selected_meso_id, selected_week, day_id))
    metrics_res = cursor.fetchone()
    current_bm = float(metrics_res[0]) if metrics_res and metrics_res[0] else 0.0
    current_borg = int(metrics_res[1]) if metrics_res and metrics_res[1] else 0
    
    with c_metrics1:
        new_bm = st.number_input("Morning Body Mass (kg)", value=current_bm, step=0.1, key=f"bm_{day_id}_{selected_week}")
    with c_metrics2:
        new_borg = st.slider("Pre-Session Borg RPE (0-10)", min_value=0, max_value=10, value=current_borg, help="0 = Rested, 10 = Maximal Systemic Fatigue", key=f"borg_{day_id}_{selected_week}")

    if (new_bm != current_bm and new_bm > 0) or (new_borg != current_borg):
        conn.cursor().execute("""
            INSERT INTO daily_metrics (mesocycle_id, week_num, day_id, body_mass, borg_rpe)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(mesocycle_id, week_num, day_id) DO UPDATE SET body_mass = excluded.body_mass, borg_rpe = excluded.borg_rpe
        """, (selected_meso_id, selected_week, day_id, new_bm, new_borg))
        conn.commit()

    with st.expander(f"➕ Add Movement to {day_name}"):
        with st.form(f"add_ex_{day_id}"):
            c1, c2, c3, c4 = st.columns(4)
            ex_name = c1.text_input("Exercise Name")
            ex_sets = c2.number_input("Sets", min_value=1, value=3)
            ex_reps = c3.text_input("Target Reps", value="4-6")
            ex_rir = c4.text_input("Target RIR", value="1")
            
            if st.form_submit_button("Add Exercise"):
                conn.cursor().execute("INSERT INTO exercises (day_id, name, target_sets, target_reps, target_rir) VALUES (?, ?, ?, ?, ?)", (day_id, ex_name, ex_sets, ex_reps, ex_rir))
                conn.commit()
                st.rerun()
                
    if st.button(f"🗑️ Delete Day '{day_name}'", key=f"del_day_{day_id}"):
         execute_soft_delete("workout_days", day_id, f"Day: {day_name}")
         st.rerun()
    
    exercises_df = pd.read_sql_query("SELECT id, name, target_sets, target_reps, target_rir FROM exercises WHERE day_id = ? AND is_deleted = 0", conn, params=(day_id,))
    
    if exercises_df.empty:
        st.info("No exercises prescribed for this session.")
        return

    # OPTIMISATION 1: BULK SQL DATA FETCH (Resolving N+1 Query Loop)
    historical_logs_df = pd.read_sql_query("""
        SELECT exercise_id, week_num, set_num, actual_weight, actual_reps 
        FROM set_logs 
        WHERE exercise_id IN (SELECT id FROM exercises WHERE day_id = ?) 
        AND week_num IN (?, ?)
    """, conn, params=(day_id, selected_week, selected_week - 1))
    
    log_lookup = {}
    for _, l_row in historical_logs_df.iterrows():
        log_lookup[(l_row['exercise_id'], l_row['week_num'], l_row['set_num'])] = (l_row['actual_weight'], l_row['actual_reps'])

    grid_data = []
    for _, ex in exercises_df.iterrows():
        ex_id = ex['id']
        for set_num in range(1, ex['target_sets'] + 1):
            
            prev_log = log_lookup.get((ex_id, selected_week - 1, set_num), (None, None))
            curr_log = log_lookup.get((ex_id, selected_week, set_num), (None, None))
            
            prev_w = str(prev_log[0]).strip() if prev_log[0] is not None else "---"
            prev_r = str(prev_log[1]).strip() if prev_log[1] is not None else "---"
            curr_w = str(curr_log[0]).strip() if curr_log[0] is not None else ""
            curr_r = str(curr_log[1]).strip() if curr_log[1] is not None else ""
            
            if prev_w == "": prev_w = "---"
            if prev_r == "": prev_r = "---"

            grid_data.append({
                "ex_id": ex_id,
                "set_num": set_num,
                "Exercise": ex['name'] if set_num == 1 else "",
                "Set #": set_num,
                "Reps": ex['target_reps'],
                "RIR": ex['target_rir'],
                "Weight Input": curr_w,
                "Reps Input": curr_r,
                "Prev Weight": prev_w,
                "Prev Reps": prev_r,
            })

    edited_df = st.data_editor(pd.DataFrame(grid_data), use_container_width=True, hide_index=True, column_config={
        "ex_id": None, "set_num": None,
        "Exercise": st.column_config.TextColumn("Exercise", disabled=True),
        "Set #": st.column_config.NumberColumn("Set #", disabled=True),
        "Reps": st.column_config.TextColumn("Reps", disabled=True),
        "RIR": st.column_config.TextColumn("RIR", disabled=True),
        "Prev Weight": st.column_config.TextColumn("Prev Weight", disabled=True),
        "Prev Reps": st.column_config.TextColumn("Prev Reps", disabled=True),
        "Weight Input": st.column_config.TextColumn("Weight Input"),
        "Reps Input": st.column_config.TextColumn("Reps Input"),
    }, key=f"editor_{day_id}_wk_{selected_week}")

    for index, row in edited_df.iterrows():
        curr_ex_id, curr_set_num, w_val, r_val = row['ex_id'], row['set_num'], row['Weight Input'], row['Reps Input']
        if str(w_val).strip() != "" or str(r_val).strip() != "":
            conn.cursor().execute("""
                INSERT INTO set_logs (exercise_id, week_num, set_num, actual_weight, actual_reps) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(exercise_id, week_num, set_num) DO UPDATE SET actual_weight = excluded.actual_weight, actual_reps = excluded.actual_reps
            """, (curr_ex_id, selected_week, curr_set_num, w_val, r_val))
    conn.commit()

    with st.expander("🗑️ Delete Movements"):
        ex_to_delete = st.selectbox("Select Exercise", options=exercises_df['id'], format_func=lambda x: exercises_df[exercises_df['id'] == x]['name'].values[0], key=f"del_sel_{day_id}")
        if st.button("Delete Exercise", type="primary", key=f"del_btn_{day_id}"):
            execute_soft_delete("exercises", ex_to_delete, f"Exercise: {exercises_df[exercises_df['id'] == ex_to_delete]['name'].values[0]}")
            st.rerun()

# --- TABS 1+: RENDER FRAGMENTS ---
for index, row in days_df.iterrows():
    day_id = row['id']
    day_name = row['day_name']
    
    with tabs[index + 1]:
        render_daily_tracker(day_id, day_name, selected_week, selected_meso_id)