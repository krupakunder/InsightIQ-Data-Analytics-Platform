from pathlib import Path
import uuid
import pandas as pd
import re

def read_dataset(path):
    suffix = Path(path).suffix.lower()
    if suffix == ".csv":
        return pd.read_csv(path)
    if suffix in {".xls", ".xlsx"}:
        return pd.read_excel(path)
    raise ValueError("Unsupported dataset format")

def secure_name(filename):
    name = re.sub(r"[^A-Za-z0-9._-]", "_", filename)
    return name or "dataset.csv"


def working_copy_paths(export_folder, dataset_id, user_id):
    base = Path(export_folder) / f"working_{dataset_id}_{user_id}.csv"
    return base, base.with_suffix(base.suffix + ".bak")


def read_user_dataset(original_path, export_folder, dataset_id, user_id):
    working_path, _ = working_copy_paths(export_folder, dataset_id, user_id)
    return read_dataset(working_path if working_path.exists() else original_path)


def write_working_dataset(df, export_folder, dataset_id, user_id, backup_df=None):
    working_path, backup_path = working_copy_paths(export_folder, dataset_id, user_id)
    token = uuid.uuid4().hex
    working_temp = working_path.with_name(f".{working_path.stem}.{token}.tmp.csv")
    backup_temp = backup_path.with_name(f".{backup_path.name}.{token}.tmp")
    try:
        (backup_df if backup_df is not None else df).to_csv(backup_temp, index=False)
        backup_temp.replace(backup_path)
        df.to_csv(working_temp, index=False)
        working_temp.replace(working_path)
    finally:
        working_temp.unlink(missing_ok=True)
        backup_temp.unlink(missing_ok=True)
    return working_path


def undo_working_dataset(export_folder, dataset_id, user_id):
    working_path, backup_path = working_copy_paths(export_folder, dataset_id, user_id)
    if not backup_path.is_file():
        return False
    backup_path.replace(working_path)
    return True