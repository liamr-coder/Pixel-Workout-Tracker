import json
import os
import re
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from psycopg2.extras import execute_values
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

st.set_page_config(page_title="Academic Periodisation Tracker", layout="wide")

if "undo_stack" not in st.session_state:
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

COMPILED_THESAURUS = {
    re.compile(rf"\b{alias}\b"): canonical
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

ALLOWED_SOFT_DELETE_TABLES = {"mesocycles", "workout_days", "exercises"}
OVERVIEW_TAB_LABEL = "📊 Block Overview"


def standardise_exercise_name(name):
    name = str(name).lower().strip()
    for pattern, canonical in COMPILED_THESAURUS.items():
        name = pattern.sub(canonical, name)
    return name


def clean_cell(val) -> str:
    if val is None or pd.isna(val):
        return ""
    return str(val).strip()


def compute_text_column_width(
    values,
    header: str,
    char_px: float = 9.0,
    padding_px: int = 40,
    min_px: int = 130,
    max_px: int = 520,
) -> int:
    """Dynamically size a st.data_editor text column to prevent truncation."""
    lengths = [len(header)] + [len(str(v).strip()) for v in values if v is not None]
    return min(max(int(max(lengths) * char_px) + padding_px, min_px), max_px)


@st.cache_data
def load_anatomy_database(file_path="anatomy.json"):
    if not os.path.exists(file_path):
        return {}
    try:
        with open(file_path, "r") as f:
            return json.load(f)
    except Exception:
        return {}


ANATOMY_MAP = load_anatomy_database()


# --- DATABASE ENGINE, SCHEMA & POOLING ---
def _resolve_database_url() -> str:
    raw_url = None
    try:
        raw_url = st.secrets.get("DATABASE_URL")
    except Exception:
        pass
    raw_url = raw_url or os.environ.get("DATABASE_URL")

    if not raw_url:
        st.error("DATABASE_URL secret is not configured. Add it in Streamlit Cloud Secrets or .streamlit/secrets.toml.")
        st.stop()

    db_url = raw_url.strip()
    if db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql+psycopg2://", 1)
    elif db_url.startswith("postgresql://"):
        db_url = db_url.replace("postgresql://", "postgresql+psycopg2://", 1)
    return db_url


def init_db(engine):
    # Purely additive DDL: preserves all existing athlete profiles and training records
    ddl_statements = [
        """CREATE TABLE IF NOT EXISTS users (
            id SERIAL PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            age INTEGER DEFAULT 25,
            height DOUBLE PRECISION DEFAULT 175.26,
            gender TEXT DEFAULT 'Male'
        )""",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS age INTEGER DEFAULT 25",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS height DOUBLE PRECISION DEFAULT 175.26",
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS gender TEXT DEFAULT 'Male'",
        """CREATE TABLE IF NOT EXISTS mesocycles (
            id SERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            total_weeks INTEGER DEFAULT 4,
            is_deleted INTEGER DEFAULT 0
        )""",
        """CREATE TABLE IF NOT EXISTS workout_days (
            id SERIAL PRIMARY KEY,
            mesocycle_id INTEGER REFERENCES mesocycles(id) ON DELETE CASCADE,
            day_name TEXT NOT NULL,
            is_deleted INTEGER DEFAULT 0
        )""",
        """CREATE TABLE IF NOT EXISTS exercises (
            id SERIAL PRIMARY KEY,
            day_id INTEGER REFERENCES workout_days(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            target_sets INTEGER NOT NULL,
            target_reps TEXT NOT NULL,
            target_rir TEXT NOT NULL,
            is_deleted INTEGER DEFAULT 0
        )""",
        """CREATE TABLE IF NOT EXISTS set_logs (
            id SERIAL PRIMARY KEY,
            exercise_id INTEGER REFERENCES exercises(id) ON DELETE CASCADE,
            week_num INTEGER NOT NULL,
            set_num INTEGER NOT NULL,
            actual_weight TEXT,
            actual_reps TEXT,
            UNIQUE(exercise_id, week_num, set_num)
        )""",
        """CREATE TABLE IF NOT EXISTS daily_metrics (
            id SERIAL PRIMARY KEY,
            mesocycle_id INTEGER NOT NULL REFERENCES mesocycles(id) ON DELETE CASCADE,
            week_num INTEGER NOT NULL,
            day_id INTEGER NOT NULL REFERENCES workout_days(id) ON DELETE CASCADE,
            body_mass DOUBLE PRECISION,
            borg_rpe INTEGER,
            UNIQUE(mesocycle_id, week_num, day_id)
        )""",
        """CREATE TABLE IF NOT EXISTS app_state (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            last_user_id INTEGER,
            last_meso_id INTEGER,
            last_week_num INTEGER,
            last_day_id INTEGER,
            last_tab_name TEXT
        )""",
        "CREATE INDEX IF NOT EXISTS idx_mesocycles_user ON mesocycles(user_id) WHERE is_deleted = 0",
        "CREATE INDEX IF NOT EXISTS idx_workout_days_meso ON workout_days(mesocycle_id) WHERE is_deleted = 0",
        "CREATE INDEX IF NOT EXISTS idx_exercises_day ON exercises(day_id) WHERE is_deleted = 0",
        "CREATE INDEX IF NOT EXISTS idx_set_logs_lookup ON set_logs(exercise_id, week_num)",
        "CREATE INDEX IF NOT EXISTS idx_daily_metrics_lookup ON daily_metrics(mesocycle_id, week_num, day_id)",
    ]
    with engine.begin() as conn:
        for stmt in ddl_statements:
            conn.execute(text(stmt))


@st.cache_resource
def get_db_engine():
    engine = create_engine(
        _resolve_database_url(),
        pool_pre_ping=True,
        pool_recycle=280,
        pool_size=5,
        max_overflow=5,
        connect_args={"connect_timeout": 10},
    )
    init_db(engine)
    return engine


engine = get_db_engine()


@st.cache_data(ttl=60, show_spinner=False)
def fetch_df(query_sql: str, params: dict | None = None) -> pd.DataFrame:
    with engine.connect() as conn:
        return pd.read_sql_query(text(query_sql), conn, params=params or {})


def execute_write(query_sql: str, params: dict | None = None):
    with engine.begin() as conn:
        conn.execute(text(query_sql), params or {})
    fetch_df.clear()


def load_persisted_nav() -> dict:
    """Read last-visited navigation state once per cold session boot."""
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT last_user_id, last_meso_id, last_week_num, last_day_id, last_tab_name FROM app_state WHERE id = 1")
        ).mappings().first()
    if not row:
        return {
            "last_user_id": None,
            "last_meso_id": None,
            "last_week_num": None,
            "last_day_id": None,
            "last_tab_name": None,
        }
    return dict(row)


def persist_nav_if_changed(
    user_id: int | None,
    meso_id: int | None,
    week_num: int | None,
    day_id: int | None,
    tab_name: str | None,
):
    """Persist navigation state without invalidating data caches, only when mutated."""
    candidate = (user_id, meso_id, week_num, day_id, tab_name)
    if st.session_state.get("_last_persisted_nav") == candidate:
        return

    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO app_state (id, last_user_id, last_meso_id, last_week_num, last_day_id, last_tab_name)
                VALUES (1, :uid, :mid, :wk, :did, :tname)
                ON CONFLICT (id) DO UPDATE SET
                    last_user_id = EXCLUDED.last_user_id,
                    last_meso_id = EXCLUDED.last_meso_id,
                    last_week_num = EXCLUDED.last_week_num,
                    last_day_id = EXCLUDED.last_day_id,
                    last_tab_name = EXCLUDED.last_tab_name
                """
            ),
            {
                "uid": int(user_id) if user_id is not None else None,
                "mid": int(meso_id) if meso_id is not None else None,
                "wk": int(week_num) if week_num is not None else None,
                "did": int(day_id) if day_id is not None else None,
                "tname": str(tab_name) if tab_name is not None else None,
            },
        )
    st.session_state._last_persisted_nav = candidate
    st.session_state.saved_nav = {
        "last_user_id": user_id,
        "last_meso_id": meso_id,
        "last_week_num": week_num,
        "last_day_id": day_id,
        "last_tab_name": tab_name,
    }


def batch_upsert_set_logs(rows: list[tuple]):
    if not rows:
        return
    sql = """
        INSERT INTO set_logs (exercise_id, week_num, set_num, actual_weight, actual_reps)
        VALUES %s
        ON CONFLICT (exercise_id, week_num, set_num)
        DO UPDATE SET
            actual_weight = EXCLUDED.actual_weight,
            actual_reps = EXCLUDED.actual_reps
    """
    with engine.begin() as conn:
        raw_conn = conn.connection.dbapi_connection
        with raw_conn.cursor() as cur:
            execute_values(cur, sql, rows, page_size=100)
    fetch_df.clear()


def anthropometric_norm_model(exercise_name, age, height, gender, body_mass):
    if not body_mass or body_mass <= 0:
        return None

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


def execute_soft_delete(table: str, item_id: int, item_name: str):
    if table not in ALLOWED_SOFT_DELETE_TABLES:
        raise ValueError(f"Unsupported table for soft delete: {table}")
    execute_write(f"UPDATE {table} SET is_deleted = 1 WHERE id = :item_id", {"item_id": int(item_id)})
    st.session_state.undo_stack.append({"table": table, "id": int(item_id), "name": item_name})
    if len(st.session_state.undo_stack) > 5:
        st.session_state.undo_stack.pop(0)


# --- HYDRATE LAST SCREEN ON COLD BOOT ---
if "nav_initialised" not in st.session_state:
    saved = load_persisted_nav()
    st.session_state.saved_nav = saved
    st.session_state._last_persisted_nav = (
        saved["last_user_id"],
        saved["last_meso_id"],
        saved["last_week_num"],
        saved["last_day_id"],
        saved["last_tab_name"],
    )
    st.session_state.nav_initialised = True

saved_nav = st.session_state.saved_nav

# --- SIDEBAR: ATHLETE & UNDO MANAGEMENT ---
with st.sidebar:
    st.header("👤 Athlete Management")
    users_df = fetch_df("SELECT id, name, age, height, gender FROM users ORDER BY id ASC")

    if users_df.empty:
        st.warning("No athletes exist. Create a profile.")
        active_user_id = None
    else:
        user_options = {int(uid): name for uid, name in zip(users_df["id"], users_df["name"])}
        user_ids = list(user_options.keys())
        default_user_idx = (
            user_ids.index(saved_nav["last_user_id"])
            if saved_nav.get("last_user_id") in user_ids
            else 0
        )
        if "active_user_select" in st.session_state and st.session_state["active_user_select"] not in user_ids:
            st.session_state["active_user_select"] = user_ids[0]

        active_user_id = int(
            st.selectbox(
                "Active Athlete Profile",
                options=user_ids,
                index=default_user_idx,
                format_func=lambda x: user_options[x],
                key="active_user_select",
            )
        )

        active_user_data = users_df[users_df["id"] == active_user_id].iloc[0]
        with st.expander("⚙️ Edit Athlete Profile & Biometrics"):
            with st.form("edit_biometrics"):
                edit_age = st.number_input(
                    "Age",
                    value=int(active_user_data["age"]) if pd.notna(active_user_data["age"]) else 25,
                    min_value=12,
                    max_value=100,
                )
                edit_height = st.number_input(
                    "Height (cm)",
                    value=float(active_user_data["height"]) if pd.notna(active_user_data["height"]) else 175.26,
                    step=0.1,
                )
                gender_choices = ["Male", "Female", "Other"]
                curr_gender = active_user_data["gender"]
                gender_idx = gender_choices.index(curr_gender) if pd.notna(curr_gender) and curr_gender in gender_choices else 0
                edit_gender = st.selectbox("Gender", gender_choices, index=gender_idx)
                if st.form_submit_button("Save Demographics"):
                    execute_write(
                        "UPDATE users SET age = :age, height = :height, gender = :gender WHERE id = :uid",
                        {"age": int(edit_age), "height": float(edit_height), "gender": str(edit_gender), "uid": active_user_id},
                    )
                    st.rerun()

    with st.expander("➕ Register New Athlete"):
        with st.form("new_user_form"):
            new_user_name = st.text_input("Athlete Name")
            new_age = st.number_input("Age", value=22, min_value=12, max_value=100)
            new_height = st.number_input("Height (cm)", value=175.26, step=0.1)
            new_gender = st.selectbox("Gender", ["Male", "Female", "Other"])
            if st.form_submit_button("Register"):
                if new_user_name.strip():
                    try:
                        execute_write(
                            "INSERT INTO users (name, age, height, gender) VALUES (:name, :age, :height, :gender)",
                            {
                                "name": new_user_name.strip(),
                                "age": int(new_age),
                                "height": float(new_height),
                                "gender": str(new_gender),
                            },
                        )
                        st.rerun()
                    except IntegrityError:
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
            if last_action["table"] in ALLOWED_SOFT_DELETE_TABLES:
                execute_write(
                    f"UPDATE {last_action['table']} SET is_deleted = 0 WHERE id = :item_id",
                    {"item_id": int(last_action["id"])},
                )
            st.session_state.undo_stack.pop()
            st.rerun()

if not active_user_id:
    st.stop()

# --- MAIN UI: MESOCYCLE ROUTING ---
st.title("Periodisation Tracker")

mesos_df = fetch_df(
    "SELECT id, name, total_weeks FROM mesocycles WHERE user_id = :uid AND is_deleted = 0 ORDER BY id ASC",
    {"uid": active_user_id},
)

if mesos_df.empty:
    st.info("Initialise a training block to begin.")
    with st.form("create_first_meso"):
        new_meso_name = st.text_input("Block Name (e.g., 6-Week Hypertrophy)")
        if st.form_submit_button("Initialise Block"):
            if new_meso_name.strip():
                execute_write(
                    "INSERT INTO mesocycles (user_id, name, total_weeks) VALUES (:uid, :name, 4)",
                    {"uid": active_user_id, "name": new_meso_name.strip()},
                )
                st.rerun()
    st.stop()

col1, col2, col3 = st.columns([2, 1, 1])

with col1:
    meso_options = {int(mid): name for mid, name in zip(mesos_df["id"], mesos_df["name"])}
    meso_ids = list(meso_options.keys())
    meso_key = f"meso_select_{active_user_id}"
    default_meso_idx = (
        meso_ids.index(saved_nav["last_meso_id"])
        if saved_nav.get("last_meso_id") in meso_ids
        else 0
    )
    if meso_key in st.session_state and st.session_state[meso_key] not in meso_ids:
        st.session_state[meso_key] = meso_ids[0]

    selected_meso_id = int(
        st.selectbox(
            "Select Block",
            options=meso_ids,
            index=default_meso_idx,
            format_func=lambda x: meso_options[x],
            key=meso_key,
        )
    )
    total_weeks = int(mesos_df[mesos_df["id"] == selected_meso_id]["total_weeks"].values[0])

with col2:
    week_options = list(range(1, total_weeks + 1))
    week_key = f"week_select_{selected_meso_id}"
    default_week_idx = (
        week_options.index(saved_nav["last_week_num"])
        if (
            saved_nav.get("last_meso_id") == selected_meso_id
            and saved_nav.get("last_week_num") in week_options
        )
        else 0
    )
    if week_key in st.session_state and st.session_state[week_key] not in week_options:
        st.session_state[week_key] = week_options[-1]

    selected_week = int(
        st.selectbox(
            "Select Microcycle",
            options=week_options,
            index=default_week_idx,
            format_func=lambda x: f"Microcycle {x}",
            key=week_key,
        )
    )

with col3:
    st.markdown("<br>", unsafe_allow_html=True)
    with st.popover("⚙️ Block Settings"):
        st.write("Adjust Block Length")
        c1, c2 = st.columns(2)
        if c1.button("➖ Week"):
            execute_write(
                "UPDATE mesocycles SET total_weeks = :tw WHERE id = :mid",
                {"tw": max(1, total_weeks - 1), "mid": selected_meso_id},
            )
            st.rerun()
        if c2.button("➕ Week"):
            execute_write(
                "UPDATE mesocycles SET total_weeks = :tw WHERE id = :mid",
                {"tw": total_weeks + 1, "mid": selected_meso_id},
            )
            st.rerun()
        with st.form("add_meso_form"):
            st.write("Initialise New Block")
            new_m_name = st.text_input("Name")
            if st.form_submit_button("Create"):
                if new_m_name.strip():
                    execute_write(
                        "INSERT INTO mesocycles (user_id, name, total_weeks) VALUES (:uid, :name, 4)",
                        {"uid": active_user_id, "name": new_m_name.strip()},
                    )
                    st.rerun()
        st.divider()
        if st.button("🗑️ Delete Current Block", type="primary"):
            execute_soft_delete("mesocycles", selected_meso_id, f"Block: {meso_options[selected_meso_id]}")
            st.rerun()

st.divider()

days_df = fetch_df(
    "SELECT id, day_name FROM workout_days WHERE mesocycle_id = :mid AND is_deleted = 0 ORDER BY id ASC",
    {"mid": selected_meso_id},
)

with st.expander("➕ Add/Remove Workout Days"):
    with st.form("add_day_form"):
        new_day_name = st.text_input("New Day Name (e.g., Lower A)")
        if st.form_submit_button("Add Day"):
            if new_day_name.strip():
                execute_write(
                    "INSERT INTO workout_days (mesocycle_id, day_name) VALUES (:mid, :dname)",
                    {"mid": selected_meso_id, "dname": new_day_name.strip()},
                )
                st.rerun()

day_id_to_name = {int(row["id"]): str(row["day_name"]) for _, row in days_df.iterrows()}
day_name_to_id = {str(row["day_name"]): int(row["id"]) for _, row in days_df.iterrows()}
tab_names = [OVERVIEW_TAB_LABEL] + days_df["day_name"].tolist()

# Resolve default tab from persisted database state
default_tab = OVERVIEW_TAB_LABEL
if saved_nav.get("last_meso_id") == selected_meso_id:
    if saved_nav.get("last_day_id") in day_id_to_name:
        default_tab = day_id_to_name[saved_nav["last_day_id"]]
    elif saved_nav.get("last_tab_name") in tab_names:
        default_tab = saved_nav["last_tab_name"]

tab_key = f"active_tab_{selected_meso_id}"
if tab_key in st.session_state and st.session_state[tab_key] not in tab_names:
    st.session_state[tab_key] = OVERVIEW_TAB_LABEL

tabs = st.tabs(tab_names, default=default_tab, key=tab_key, on_change="rerun")

active_tab_name = st.session_state.get(tab_key, default_tab)
active_day_id = day_name_to_id.get(active_tab_name)
persist_nav_if_changed(
    user_id=active_user_id,
    meso_id=selected_meso_id,
    week_num=selected_week,
    day_id=active_day_id,
    tab_name=active_tab_name,
)

# --- TAB 0: ADVANCED DASHBOARD ---
with tabs[0]:
    if tabs[0].open is not False:
        st.header(f"{meso_options[selected_meso_id]} - Progression Metrics")

        vol_query = """
            SELECT sl.week_num, sl.actual_weight, sl.actual_reps, e.name AS exercise_name, e.target_rir, wd.day_name
            FROM set_logs sl
            JOIN exercises e ON sl.exercise_id = e.id
            JOIN workout_days wd ON e.day_id = wd.id
            WHERE wd.mesocycle_id = :mid AND e.is_deleted = 0 AND wd.is_deleted = 0
        """
        vol_df = fetch_df(vol_query, {"mid": selected_meso_id})
        metrics_df = fetch_df(
            """
            SELECT week_num, AVG(body_mass) AS avg_mass, AVG(borg_rpe) AS avg_rpe
            FROM daily_metrics
            WHERE mesocycle_id = :mid
            GROUP BY week_num
            """,
            {"mid": selected_meso_id},
        )

        if vol_df.empty:
            st.info("No training data has been logged for this block yet. Complete your sessions to view progression analytics.")
        else:
            vol_df = vol_df.copy()
            vol_df["weight_val"] = vol_df["actual_weight"].astype(str).str.extract(r"([-+]?\d*\.\d+|\d+)", expand=False).astype(float).fillna(0.0)
            vol_df["reps_val"] = vol_df["actual_reps"].astype(str).str.extract(r"([-+]?\d*\.\d+|\d+)", expand=False).astype(float).fillna(0.0)
            vol_df["rir_val"] = vol_df["target_rir"].astype(str).str.extract(r"([-+]?\d*\.\d+|\d+)", expand=False).astype(float).fillna(0.0)

            vol_df["volume_load"] = vol_df["weight_val"] * vol_df["reps_val"]
            vol_df = vol_df[vol_df["volume_load"] > 0].copy()

            theoretical_reps = vol_df["reps_val"] + vol_df["rir_val"]
            vol_df["e1RM"] = vol_df["weight_val"] * (1 + 0.0333 * theoretical_reps)
            vol_df.loc[(vol_df["weight_val"] == 0) | (vol_df["reps_val"] == 0), "e1RM"] = 0

            kpi1, kpi2, kpi3, kpi4 = st.columns(4)
            kpi1.metric("Total Volume Lifted", f"{vol_df['volume_load'].sum():,.0f} kg")
            kpi2.metric("Sets Completed", f"{len(vol_df)}")
            avg_overall_bm = metrics_df["avg_mass"].mean() if not metrics_df.empty and pd.notna(metrics_df["avg_mass"].mean()) else 0
            kpi3.metric("Avg Body Mass", f"{avg_overall_bm:.1f} kg" if avg_overall_bm > 0 else "---")
            kpi4.metric("Avg Borg Readiness", f"{metrics_df['avg_rpe'].mean():.1f} / 10" if not metrics_df.empty and pd.notna(metrics_df["avg_rpe"].mean()) else "---")
            st.divider()

            radar_col1, radar_col2 = st.columns(2)
            weekly_vol_df = vol_df[vol_df["week_num"] == selected_week]

            muscle_vols = {}
            for _, row in weekly_vol_df.iterrows():
                ex_name = standardise_exercise_name(row["exercise_name"])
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

            upper_body_muscles = ["Chest", "Front Delt", "Lateral Delt", "Rear Delt", "Abdominals", "Upper Back", "Lats", "Biceps", "Triceps", "Forearms", "Erectors"]
            lower_body_muscles = ["Quads", "Hamstrings", "Calves", "Adductors", "Abductors", "Glutes"]

            with radar_col1:
                st.subheader(f"Upper Body Allocation (Week {selected_week})")
                upper_vols = {m: muscle_vols.get(m, 0) for m in upper_body_muscles}
                if sum(upper_vols.values()) > 0:
                    radar_df_u = pd.DataFrame(dict(r=list(upper_vols.values()), theta=list(upper_vols.keys())))
                    fig_u = px.line_polar(radar_df_u, r="r", theta="theta", line_close=True, markers=True, color_discrete_sequence=["#4C78A8"])
                    fig_u.update_traces(fill="toself", fillcolor="rgba(76, 120, 168, 0.4)")
                    fig_u.update_layout(polar=dict(radialaxis=dict(visible=True)), showlegend=False, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                    st.plotly_chart(fig_u, use_container_width=True)
                else:
                    st.caption("No upper body volume logged in this microcycle.")

            with radar_col2:
                st.subheader(f"Lower Body Allocation (Week {selected_week})")
                lower_vols = {m: muscle_vols.get(m, 0) for m in lower_body_muscles}
                if sum(lower_vols.values()) > 0:
                    radar_df_l = pd.DataFrame(dict(r=list(lower_vols.values()), theta=list(lower_vols.keys())))
                    fig_l = px.line_polar(radar_df_l, r="r", theta="theta", line_close=True, markers=True, color_discrete_sequence=["#54A24B"])
                    fig_l.update_traces(fill="toself", fillcolor="rgba(84, 162, 75, 0.4)")
                    fig_l.update_layout(polar=dict(radialaxis=dict(visible=True)), showlegend=False, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
                    st.plotly_chart(fig_l, use_container_width=True)
                else:
                    st.caption("No lower body volume logged in this microcycle.")

            st.divider()

            st.subheader("📈 Strength Adaptation: e1RM Progression")
            st.caption("Tracking true neuromuscular adaptation via Epley Formula (factoring Reps in Reserve) alongside absolute load.")

            unique_exercises = vol_df["exercise_name"].unique()
            if len(unique_exercises) > 0:
                c_select, c_metric = st.columns([1, 1])
                with c_select:
                    sel_ex = st.selectbox("Select Movement to Analyse", unique_exercises)

                ex_trend = vol_df[vol_df["exercise_name"] == sel_ex].groupby("week_num").agg(
                    Max_e1RM=("e1RM", "max"),
                    Max_Weight=("weight_val", "max"),
                ).reset_index()

                max_e1rm_achieved = ex_trend["Max_e1RM"].max()

                with c_metric:
                    u_age = active_user_data["age"]
                    u_height = active_user_data["height"]
                    u_gender = active_user_data["gender"]

                    if avg_overall_bm > 0 and pd.notna(u_age) and pd.notna(u_height) and pd.notna(u_gender):
                        pop_norm = anthropometric_norm_model(sel_ex, int(u_age), float(u_height), str(u_gender), float(avg_overall_bm))
                        if pop_norm:
                            diff_pct = ((max_e1rm_achieved - pop_norm) / pop_norm) * 100
                            diff_str = f"+{diff_pct:.1f}%" if diff_pct > 0 else f"{diff_pct:.1f}%"
                            st.metric(label=f"Strength vs Population Baseline ({sel_ex.title()})", value=f"{max_e1rm_achieved:.1f} kg", delta=diff_str)
                            st.caption(f"*Expected baseline for {str(u_gender).lower()}, age {int(u_age)}: ~{pop_norm:.1f} kg*")
                        else:
                            st.caption("Normative demographic data unavailable for this specific isolation movement.")
                    else:
                        st.info("Log your daily body mass in the microcycle tabs to generate anthropometric comparisons.")

                fig_e1rm = go.Figure()
                fig_e1rm.add_trace(go.Scatter(
                    x=ex_trend["week_num"],
                    y=ex_trend["Max_e1RM"],
                    mode="lines+markers",
                    name="Estimated 1RM (e1RM)",
                    line=dict(color="#F58518", width=4),
                    marker=dict(size=10, symbol="circle"),
                ))
                fig_e1rm.add_trace(go.Scatter(
                    x=ex_trend["week_num"],
                    y=ex_trend["Max_Weight"],
                    mode="lines+markers",
                    name="Heaviest Working Load",
                    line=dict(color="#888888", width=2, dash="dash"),
                    marker=dict(size=8, symbol="square"),
                ))
                fig_e1rm.update_layout(
                    xaxis=dict(tickmode="linear", dtick=1, title="Microcycle (Week)", showgrid=False),
                    yaxis=dict(title="Load (kg)", showgrid=True, gridcolor="rgba(255,255,255,0.1)"),
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)",
                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                    margin=dict(l=0, r=0, t=40, b=0),
                )
                st.plotly_chart(fig_e1rm, use_container_width=True)


# --- ISOLATED FRAGMENT FOR DAILY LOGGING ---
@st.fragment
def render_daily_tracker(day_id: int, day_name: str, selected_week: int, selected_meso_id: int):
    st.write(f"### {day_name} - Microcycle {selected_week}")

    c_metrics1, c_metrics2, _ = st.columns([1, 1, 2])

    metrics_row_df = fetch_df(
        "SELECT body_mass, borg_rpe FROM daily_metrics WHERE mesocycle_id = :mid AND week_num = :wk AND day_id = :did",
        {"mid": int(selected_meso_id), "wk": int(selected_week), "did": int(day_id)},
    )
    current_bm = float(metrics_row_df.iloc[0]["body_mass"]) if not metrics_row_df.empty and pd.notna(metrics_row_df.iloc[0]["body_mass"]) else 0.0
    current_borg = int(metrics_row_df.iloc[0]["borg_rpe"]) if not metrics_row_df.empty and pd.notna(metrics_row_df.iloc[0]["borg_rpe"]) else 0

    with c_metrics1:
        new_bm = st.number_input("Morning Body Mass (kg)", value=current_bm, step=0.1, key=f"bm_{day_id}_{selected_week}")
    with c_metrics2:
        new_borg = st.slider(
            "Pre-Session Borg RPE (0-10)",
            min_value=0,
            max_value=10,
            value=current_borg,
            help="0 = Rested, 10 = Maximal Systemic Fatigue",
            key=f"borg_{day_id}_{selected_week}",
        )

    if (new_bm != current_bm and new_bm > 0) or (new_borg != current_borg):
        execute_write(
            """
            INSERT INTO daily_metrics (mesocycle_id, week_num, day_id, body_mass, borg_rpe)
            VALUES (:mid, :wk, :did, :bm, :rpe)
            ON CONFLICT (mesocycle_id, week_num, day_id)
            DO UPDATE SET body_mass = EXCLUDED.body_mass, borg_rpe = EXCLUDED.borg_rpe
            """,
            {
                "mid": int(selected_meso_id),
                "wk": int(selected_week),
                "did": int(day_id),
                "bm": float(new_bm),
                "rpe": int(new_borg),
            },
        )

    with st.expander(f"➕ Add Movement to {day_name}"):
        with st.form(f"add_ex_{day_id}"):
            c1, c2, c3, c4 = st.columns(4)
            ex_name = c1.text_input("Exercise Name")
            ex_sets = c2.number_input("Sets", min_value=1, value=3)
            ex_reps = c3.text_input("Target Reps", value="4-6")
            ex_rir = c4.text_input("Target RIR", value="1")

            if st.form_submit_button("Add Exercise"):
                if ex_name.strip():
                    execute_write(
                        """
                        INSERT INTO exercises (day_id, name, target_sets, target_reps, target_rir)
                        VALUES (:did, :name, :sets, :reps, :rir)
                        """,
                        {
                            "did": int(day_id),
                            "name": ex_name.strip(),
                            "sets": int(ex_sets),
                            "reps": str(ex_reps).strip(),
                            "rir": str(ex_rir).strip(),
                        },
                    )
                    st.rerun()

    if st.button(f"🗑️ Delete Day '{day_name}'", key=f"del_day_{day_id}"):
        execute_soft_delete("workout_days", day_id, f"Day: {day_name}")
        st.rerun()

    exercises_df = fetch_df(
        "SELECT id, name, target_sets, target_reps, target_rir FROM exercises WHERE day_id = :did AND is_deleted = 0 ORDER BY id ASC",
        {"did": int(day_id)},
    )

    if exercises_df.empty:
        st.info("No exercises prescribed for this session.")
        return

    historical_logs_df = fetch_df(
        """
        SELECT exercise_id, week_num, set_num, actual_weight, actual_reps
        FROM set_logs
        WHERE exercise_id IN (SELECT id FROM exercises WHERE day_id = :did)
          AND week_num IN (:wk_curr, :wk_prev)
        """,
        {"did": int(day_id), "wk_curr": int(selected_week), "wk_prev": int(selected_week - 1)},
    )

    log_lookup = {}
    for _, l_row in historical_logs_df.iterrows():
        log_lookup[(int(l_row["exercise_id"]), int(l_row["week_num"]), int(l_row["set_num"]))] = (
            l_row["actual_weight"],
            l_row["actual_reps"],
        )

    grid_data = []
    for _, ex in exercises_df.iterrows():
        ex_id = int(ex["id"])
        for set_num in range(1, int(ex["target_sets"]) + 1):
            prev_log = log_lookup.get((ex_id, selected_week - 1, set_num), (None, None))
            curr_log = log_lookup.get((ex_id, selected_week, set_num), (None, None))

            prev_w = clean_cell(prev_log[0]) or "---"
            prev_r = clean_cell(prev_log[1]) or "---"
            curr_w = clean_cell(curr_log[0])
            curr_r = clean_cell(curr_log[1])

            grid_data.append({
                "ex_id": ex_id,
                "set_num": set_num,
                "Exercise": ex["name"] if set_num == 1 else "",
                "Set #": set_num,
                "Reps": ex["target_reps"],
                "RIR": ex["target_rir"],
                "Weight Input": curr_w,
                "Reps Input": curr_r,
                "Prev Weight": prev_w,
                "Prev Reps": prev_r,
            })

    initial_df = pd.DataFrame(grid_data)
    exercise_col_width = compute_text_column_width(exercises_df["name"].tolist(), header="Exercise")

    edited_df = st.data_editor(
        initial_df,
        width="stretch",
        hide_index=True,
        column_config={
            "ex_id": None,
            "set_num": None,
            "Exercise": st.column_config.TextColumn("Exercise", disabled=True, width=exercise_col_width, pinned=False),
            "Set #": st.column_config.NumberColumn("Set #", disabled=True, width=60),
            "Reps": st.column_config.TextColumn("Reps", disabled=True, width=75),
            "RIR": st.column_config.TextColumn("RIR", disabled=True, width=60),
            "Weight Input": st.column_config.TextColumn("Weight Input", width=105),
            "Reps Input": st.column_config.TextColumn("Reps Input", width=95),
            "Prev Weight": st.column_config.TextColumn("Prev Weight", disabled=True, width=95),
            "Prev Reps": st.column_config.TextColumn("Prev Reps", disabled=True, width=85),
        },
        key=f"editor_{day_id}_wk_{selected_week}",
    )

    # Diff-check: transmit ONLY mutated rows in a single PostgreSQL packet
    changed_rows = []
    for idx in range(len(edited_df)):
        orig_w = clean_cell(initial_df.iloc[idx]["Weight Input"])
        orig_r = clean_cell(initial_df.iloc[idx]["Reps Input"])
        new_w = clean_cell(edited_df.iloc[idx]["Weight Input"])
        new_r = clean_cell(edited_df.iloc[idx]["Reps Input"])

        if new_w != orig_w or new_r != orig_r:
            changed_rows.append((
                int(edited_df.iloc[idx]["ex_id"]),
                int(selected_week),
                int(edited_df.iloc[idx]["set_num"]),
                new_w,
                new_r,
            ))

    if changed_rows:
        batch_upsert_set_logs(changed_rows)

    with st.expander("🗑️ Delete Movements"):
        ex_options = {int(eid): ename for eid, ename in zip(exercises_df["id"], exercises_df["name"])}
        ex_to_delete = int(
            st.selectbox(
                "Select Exercise",
                options=list(ex_options.keys()),
                format_func=lambda x: ex_options[x],
                key=f"del_sel_{day_id}",
            )
        )
        if st.button("Delete Exercise", type="primary", key=f"del_btn_{day_id}"):
            execute_soft_delete("exercises", ex_to_delete, f"Exercise: {ex_options[ex_to_delete]}")
            st.rerun()


# --- TABS 1+: RENDER ONLY THE ACTIVE TAB ---
for idx, row in days_df.iterrows():
    with tabs[idx + 1]:
        if tabs[idx + 1].open is not False:
            render_daily_tracker(int(row["id"]), str(row["day_name"]), selected_week, selected_meso_id)
