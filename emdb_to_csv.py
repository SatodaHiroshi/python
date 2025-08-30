import os
import json
import pandas as pd
import email
from email import policy
from datetime import datetime
from pathlib import Path
import logging
import argparse
from typing import Dict, Any, Optional, List

# ロギング設定
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)


def load_constants() -> Dict[str, Any]:
    """CONSTANTS.jsonから設定を読み込む"""
    current_dir = Path(__file__).parent
    with open(current_dir / "CONSTANTS.json", "r", encoding="utf-8") as f:
        return json.load(f)


def get_project_name(file_path: Path, projects: Dict[str, str]) -> Optional[str]:
    """ファイルパスからプロジェクト名を特定する"""
    for proj_name, proj_path in projects.items():
        if file_path.is_relative_to(Path(proj_path)):
            return proj_name
    return None


def parse_email_file(file_path):
    """emlファイルを解析してメール情報を取得する"""
    with open(file_path, "rb") as f:
        msg = email.message_from_bytes(f.read(), policy=policy.default)

    body = ""
    if msg.is_multipart():
        # text/plain パートを優先して結合
        plain_parts = [
            part.get_payload(decode=True).decode(
                part.get_content_charset() or "utf-8", errors="replace"
            )
            for part in msg.walk()
            if part.get_content_type() == "text/plain"
        ]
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
        "path_eml": file_path.as_posix(),  # OS非依存のパス形式で保存
        "sender": msg["From"],
        "tos": msg["To"],
        "ccs": msg["Cc"],
        "bccs": msg["Bcc"],
        "subject": msg["Subject"],
        "body": body,
        "save_dt": datetime.now(),
    }


def _load_db(db_path: Path) -> pd.DataFrame:
    """データベースを読み込むヘルパー関数"""
    if db_path.exists():
        logging.info(f"既存のデータベース '{db_path}' を読み込みます。")
        return pd.read_parquet(db_path)
    else:
        logging.warning(
            f"データベース '{db_path}' が見つかりません。空のDataFrameを作成します。"
        )
        return pd.DataFrame()


def create_mail_db() -> None:
    """機能1: 新規メールデータベースの作成"""
    constants = load_constants()
    doc_dir = Path(constants["DOC_DIR"])
    emdb_data = Path(constants["EMDB_DATA"])
    projects = constants["PROJECTS"]

    # emlファイルを検索
    logging.info(f"'{doc_dir}' からemlファイルを検索しています...")
    eml_files = list(doc_dir.rglob("*.eml"))
    logging.info(f"{len(eml_files)} 件のemlファイルが見つかりました。")

    # メール情報を解析
    records = []
    for file_path in eml_files:
        try:
            logging.info(f"処理中: {file_path}")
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
            "処理できるレコードがありませんでした。データベースは作成されません。"
        )
        return

    emdb = pd.DataFrame(records)
    emdb = emdb.drop_duplicates(subset=["path_eml"])

    # 保存
    emdb_path = emdb_data / "emdb.pqt"
    logging.info(f"データベースを '{emdb_path}' に保存しています...")
    emdb_path.parent.mkdir(parents=True, exist_ok=True)
    emdb.to_parquet(emdb_path, engine="pyarrow", compression="snappy")
    logging.info("保存が完了しました。")


def update_mail_db() -> None:
    """機能2: 新規メールの追加"""
    constants = load_constants()
    emdb_data = Path(constants["EMDB_DATA"])
    projects = constants["PROJECTS"]
    emdb_path = emdb_data / "emdb.pqt"
    new_ems_path = emdb_data / "new_ems.txt"

    # 既存のデータベースを読み込む
    emdb = _load_db(emdb_path)

    # 新規メールリストを読み込む
    if not new_ems_path.exists():
        logging.info(
            f"新規メールリスト '{new_ems_path}' が見つかりません。更新をスキップします。"
        )
        return

    with open(new_ems_path, "r", encoding="utf-8") as f:
        new_files = [line.strip() for line in f if line.strip()]

    if not new_files:
        logging.info(f"'{new_ems_path}' は空です。更新をスキップします。")
        return

    # 新規メールを解析
    records = []
    for file_path_str in new_files:
        file_path = Path(file_path_str)
        if not file_path.exists():
            logging.warning(f"ファイルが見つかりません: {file_path}")
            continue
        try:
            logging.info(f"新規ファイルを処理中: {file_path}")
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
        new_records = pd.DataFrame(records)
        emdb = pd.concat([emdb, new_records], ignore_index=True)
        emdb = emdb.drop_duplicates(subset=["path_eml"], keep="last")

        logging.info(f"データベースを '{emdb_path}' に保存しています...")
        emdb.to_parquet(emdb_path, engine="pyarrow", compression="snappy")

        # 処理済みのリストをクリア
        logging.info(f"'{new_ems_path}' をクリアします。")
        new_ems_path.write_text("")
        logging.info("更新が完了しました。")


def mail_db_to_csv() -> None:
    """機能3: メールデータベースをCSVに変換"""
    constants = load_constants()
    emdb_data = Path(constants["EMDB_DATA"])

    # 既存のデータベースを読み込む
    emdb_path = emdb_data / "emdb.pqt"
    emdb = _load_db(emdb_path)

    if emdb.empty:
        logging.warning("データベースが空のため、CSVへの変換をスキップします。")
        return

    # 保存
    csv_path = emdb_data / "emdb.csv"
    logging.info(f"データベースをCSV形式で '{csv_path}' に保存しています...")
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    emdb.to_csv(csv_path, index=False)
    logging.info("CSVへの変換が完了しました。")


def main():
    """コマンドライン引数を解析して対応する関数を実行する"""
    parser = argparse.ArgumentParser(
        description="メールデータベース管理ツール。emlファイルを解析し、Parquet形式のデータベースを管理します。"
    )
    parser.add_argument(
        "action",
        choices=["create", "update", "to_csv"],
        help=(
            "'create': データベースを新規作成します。 "
            "'update': new_ems.txt に基づいてデータベースを更新します。 "
            "'to_csv': データベースをCSVファイルにエクスポートします。"
        ),
    )
    args = parser.parse_args()

    if args.action == "create":
        create_mail_db()
    elif args.action == "update":
        update_mail_db()
    elif args.action == "to_csv":
        mail_db_to_csv()


if __name__ == "__main__":
    main()
