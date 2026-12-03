from datetime import datetime
import os
import sqlite3

import numpy as np
import pandas as pd

# Configuration
DB_NAME = "euromillions_history.db"
EXPORT_CSV = "weekly_euromillions_predictions.csv"
# En local usa tu ruta de siempre; en GitHub Actions se define EUROMILLIONS_ODS (ruta relativa del repo)
LOCAL_ODS_PATH = os.environ.get(
    "EUROMILLIONS_ODS",
    r"C:\Users\rafae\PycharmProjects\PythonProject\euromillions_2004-2026_odf.ods",
)
EMAIL_BODY_FILE = "combinacion.txt"

RNG = np.random.default_rng()


def init_db() -> None:
  """Initializes the SQLite database for storing EuroMillions draw history (5/50 + 2 Stars/12)."""
  conn = sqlite3.connect(DB_NAME)
  cursor = conn.cursor()
  cursor.execute("""
        CREATE TABLE IF NOT EXISTS draws (
            draw_id INTEGER PRIMARY KEY AUTOINCREMENT,
            draw_date TEXT UNIQUE,
            ball_1 INTEGER,
            ball_2 INTEGER,
            ball_3 INTEGER,
            ball_4 INTEGER,
            ball_5 INTEGER,
            star_1 INTEGER,
            star_2 INTEGER
        )
    """)
  conn.commit()
  conn.close()


def ingest_local_ods_file() -> None:
  """Reads historical EuroMillions data from your local .ods file using date, N1-N5, E1-E2."""
  if not os.path.exists(LOCAL_ODS_PATH):
    print(f"[WARNING] Local ODS file not found at: {LOCAL_ODS_PATH}")
    return

  print("[INFO] Reading historical EuroMillions data from local ODS file...")
  try:
    df_ods = pd.read_excel(LOCAL_ODS_PATH, engine="odf")

    # Normalize columns: strip whitespace and convert to lowercase for robust matching
    df_ods.columns = [str(col).strip().lower() for col in df_ods.columns]
    print(f"[DEBUG] Normalized columns found in ODS: {df_ods.columns.tolist()}")

    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    added_count = 0
    for _, row in df_ods.iterrows():
      draw_date = row.get("date")

      b1 = row.get("n1")
      b2 = row.get("n2")
      b3 = row.get("n3")
      b4 = row.get("n4")
      b5 = row.get("n5")

      s1 = row.get("e1")
      s2 = row.get("e2")

      if pd.notna(draw_date) and pd.notna(b1):
        cursor.execute(
            """
                    INSERT OR IGNORE INTO draws 
                    (draw_date, ball_1, ball_2, ball_3, ball_4, ball_5, star_1, star_2)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
            (
                str(draw_date),
                int(b1),
                int(b2),
                int(b3),
                int(b4),
                int(b5),
                int(s1) if pd.notna(s1) else None,
                int(s2) if pd.notna(s2) else None,
            ),
        )

        if cursor.rowcount > 0:
          added_count += 1

    conn.commit()
    conn.close()
    print(
        f"[INFO] Successfully ingested {added_count} EuroMillions records from"
        " the local ODS file."
    )
  except Exception as e:
    print(f"[ERROR] Failed to process local ODS file: {e}")


def weighted_unique_pick(max_number: int, k: int, values: np.ndarray) -> list[int]:
  """Picks k distinct numbers in 1..max_number, weighted by historical frequency of `values`."""
  counts = pd.Series(values).value_counts()
  freq = pd.Series(0.0, index=range(1, max_number + 1)).add(
      counts, fill_value=0.0
  )
  weights = (freq / freq.sum()).to_numpy(dtype=float)
  population = np.arange(1, max_number + 1)
  picked = RNG.choice(population, size=k, replace=False, p=weights)
  return sorted(int(n) for n in picked)


def uniform_unique_pick(max_number: int, k: int) -> list[int]:
  """Picks k distinct numbers in 1..max_number with uniform probability."""
  picked = RNG.choice(np.arange(1, max_number + 1), size=k, replace=False)
  return sorted(int(n) for n in picked)


def analyze_and_generate_combination() -> tuple[list[int], list[int]]:
  """Performs historical frequency weighting across main balls (1-50) and lucky stars (1-12)."""
  conn = sqlite3.connect(DB_NAME)
  try:
    df_main = pd.read_sql(
        "SELECT ball_1, ball_2, ball_3, ball_4, ball_5 FROM draws", conn
    )
    df_stars = pd.read_sql("SELECT star_1, star_2 FROM draws", conn)
  except Exception as e:
    print(f"[ERROR] Database query failed: {e}")
    df_main = pd.DataFrame()
    df_stars = pd.DataFrame()
  finally:
    conn.close()

  if df_main.empty or df_stars.empty:
    print("[WARNING] Insufficient data in database. Using uniform random baseline.")
    return uniform_unique_pick(50, 5), uniform_unique_pick(12, 2)

  selected_mains = weighted_unique_pick(50, 5, df_main.to_numpy().flatten())
  selected_stars = weighted_unique_pick(12, 2, df_stars.to_numpy().flatten())
  return selected_mains, selected_stars


def export_prediction_to_csv(
    main_numbers: list[int], star_numbers: list[int]
) -> None:
  """Appends the newly generated weekly EuroMillions combination to a persistent audit log."""
  timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
  week_number = datetime.now().strftime("%Y-W%U")

  record = {
      "Timestamp": timestamp,
      "Week": week_number,
      "Main_1": f"{main_numbers[0]:02d}",
      "Main_2": f"{main_numbers[1]:02d}",
      "Main_3": f"{main_numbers[2]:02d}",
      "Main_4": f"{main_numbers[3]:02d}",
      "Main_5": f"{main_numbers[4]:02d}",
      "Lucky_Star_1": f"{star_numbers[0]:02d}",
      "Lucky_Star_2": f"{star_numbers[1]:02d}",
  }

  df_new = pd.DataFrame([record])

  if os.path.exists(EXPORT_CSV):
    df_new.to_csv(EXPORT_CSV, mode="a", header=False, index=False)
  else:
    df_new.to_csv(EXPORT_CSV, mode="w", header=True, index=False)

  print(f"[INFO] Weekly EuroMillions prediction logged to '{EXPORT_CSV}'.")


def main() -> None:
  print("==========================================")
  print(" EURO MILLIONS ODS + CSV ENGINE           ")
  print("==========================================")

  init_db()
  ingest_local_ods_file()

  main_numbers, star_numbers = analyze_and_generate_combination()

  print("\n[RECOMMENDATION] Optimized EuroMillions Combination:")
  print(" * Main Numbers : " + " - ".join(f"{num:02d}" for num in main_numbers))
  print(" * Lucky Stars  : " + " - ".join(f"{num:02d}" for num in star_numbers))
  print("------------------------------------------")

  export_prediction_to_csv(main_numbers, star_numbers)

  # Texto para el email (lo lee el workflow de GitHub Actions)
  with open(EMAIL_BODY_FILE, "w", encoding="utf-8") as f:
    f.write("Tu combinación de Euromillones de hoy:\n\n")
    f.write("Números : " + " - ".join(f"{n:02d}" for n in main_numbers) + "\n")
    f.write("Estrellas: " + " - ".join(f"{n:02d}" for n in star_numbers) + "\n")


if __name__ == "__main__":
  main()