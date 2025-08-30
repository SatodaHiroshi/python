import os
import json
import pandas as pd
import email
from email import policy
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional
import logging

# ロギング設定
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)


def load_constants():
    """CONSTANTS.jsonから設定を読み込む"""
    current_dir = Path(__file__).parent
    with open(current_dir / "CONSTANTS.json", "r", encoding="utf-8") as f:
        return json.load(f)


def get_project_name(file_path, projects):
    """ファイルパスからプロジェクト名を特定する"""
    path_obj = Path(file_path)
    for proj_name, proj_path in projects.items():
        if path_obj.is_relative_to(Path(proj_path)):
            return proj_name
    return None


def parse_email_file(file_path: Path) -> Optional[Dict[str, Any]]:
    """emlファイルを解析してメール情報を取得する"""
    with open(file_path, "rb") as f:
        msg = email.message_from_bytes(f.read(), policy=policy.default)

    body = ""
    if msg.is_multipart():
        # text/plain のパートを優先して取得
        plain_parts = [
            part.get_payload(decode=True).decode(
                part.get_content_charset() or "utf-8", errors="replace"
            )
            for part in msg.walk()
            if part.get_content_type() == "text/plain"
        ]
        if plain_parts:
            body = "\n".join(plain_parts)
    else:
        body = msg.get_payload(decode=True).decode(
            msg.get_content_charset() or "utf-8", errors="replace"
        )

    # 日時をパース
    date_str = msg["Date"]
    send_dt = email.utils.parsedate_to_datetime(date_str) if date_str else None

    return {
        "send_dt": send_dt,
        "path_eml": str(file_path),
        "sender": msg["From"],
        "tos": msg["To"],
        "ccs": msg["Cc"],
        "bccs": msg["Bcc"],
        "subject": msg["Subject"],
        "body": body,
        "save_dt": datetime.now(),
    }


def create_mail_db() -> pd.DataFrame:
    """機能1: 新規メールデータベースの作成"""
    constants = load_constants()
    doc_dir = Path(constants["DOC_DIR"])
    emdb_data = Path(constants["EMDB_DATA"])
    projects = constants["PROJECTS"]

    logging.info(f"'{doc_dir}' からemlファイルを検索しています...")
    eml_files = list(doc_dir.rglob("*.eml"))
    logging.info(f"{len(eml_files)} 件のemlファイルが見つかりました。")

    # メール情報を解析
    records = []
    for file_path in eml_files:
        try:
            logging.info(f"Processing: {file_path}")
            record = parse_email_file(file_path)
            if record:
                record["project"] = get_project_name(file_path, projects)
                records.append(record)
        except Exception as e:
            logging.error(
                f"'{file_path}' の処理中にエラーが発生しました: {e}", exc_info=True
            )

    # データフレームを作成
    if not records:
        logging.warning(
            "処理できるレコードがありませんでした。空のDataFrameを返します。"
        )
        return pd.DataFrame()

    emdb = pd.DataFrame(records)

    # 保存
    emdb_path = emdb_data / "emdb.pqt"
    return optimize_emdb(emdb, emdb_path)


def update_mail_db() -> pd.DataFrame:
    """機能2: 新規メールの追加"""
    constants = load_constants()
    emdb_data = Path(constants["EMDB_DATA"])
    projects = constants["PROJECTS"]
    emdb_path = emdb_data / "emdb.pqt"
    new_ems_path = emdb_data / "new_ems.txt"

    # 既存のデータベースを読み込む
    if emdb_path.exists():
        logging.info(f"既存のデータベース '{emdb_path}' を読み込みます。")
        emdb = pd.read_parquet(emdb_path)
    else:
        logging.warning(f"既存のデータベースが見つかりません。新規に作成します。")
        emdb = pd.DataFrame()

    # 新規メールリストを読み込む
    if not new_ems_path.exists():
        logging.info(
            "新規メールリスト 'new_ems.txt' が見つかりません。更新処理をスキップします。"
        )
        return emdb

    with open(new_ems_path, "r", encoding="utf-8") as f:
        new_files = [line.strip() for line in f if line.strip()]

    if not new_files:
        logging.info("'new_ems.txt' は空です。更新処理をスキップします。")
        return emdb

    # 新規メールを解析
    records = []
    for file_path_str in new_files:
        file_path = Path(file_path_str)
        if not file_path.exists():
            logging.warning(f"ファイルが見つかりません: {file_path}")
            continue
        try:
            logging.info(f"Processing new file: {file_path}")
            record = parse_email_file(file_path)
            if record:
                record["project"] = get_project_name(file_path, projects)
                records.append(record)
        except Exception as e:
            logging.error(
                f"'{file_path}' の処理中にエラーが発生しました: {e}", exc_info=True
            )

    # 新規レコードを追加
    if records:
        logging.info(f"{len(records)} 件の新規レコードを追加します。")
        new_records = pd.DataFrame(records)
        emdb = pd.concat([emdb, new_records], ignore_index=True)

        # 処理済みのリストをクリア
        with open(new_ems_path, "w", encoding="utf-8") as f:
            f.write("")
        logging.info(f"'{new_ems_path}' をクリアしました。")

    return optimize_emdb(emdb, emdb_path)


def optimize_emdb(emdb: pd.DataFrame, save_path: Path) -> pd.DataFrame:
    """DataFrameを最適化して保存する"""
    if emdb.empty:
        logging.warning("DataFrameが空のため、最適化と保存をスキップします。")
        return emdb

    # 重複を削除
    emdb = emdb.drop_duplicates(subset=["path_eml"])

    # データ型を最適化
    emdb["body"] = emdb["body"].astype("string")

    logging.info(f"データベースを最適化し、'{save_path}' に保存しています...")
    save_path.parent.mkdir(parents=True, exist_ok=True)
    emdb.to_parquet(save_path, engine="pyarrow", compression="snappy")
    logging.info("保存が完了しました。")

    return emdb


if __name__ == "__main__":
    # 新規データベース作成
    emdb = create_mail_db()

    # 新規メール追加
    # emdb = update_mail_db()
