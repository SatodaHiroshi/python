import os
import json
import pandas as pd
import email
from email import policy
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional
import logging

# ロギング設定: INFOレベル以上のログをコンソールに出力
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)


def load_constants():
    """CONSTANTS.jsonから設定を読み込む"""
    current_dir = Path(__file__).parent
    with open(current_dir / "CONSTANTS.json", "r", encoding="utf-8") as f:
        return json.load(f)


def get_project_name(file_path: Path, projects: Dict[str, str]) -> Optional[str]:
    """ファイルパスからプロジェクト名を特定する"""
    for proj_name, proj_path in projects.items():
        # is_relative_to を使うことで、より安全にパスの包含関係をチェック
        if file_path.is_relative_to(Path(proj_path)):
            return proj_name
    return None


def parse_email_file(file_path: Path) -> Optional[Dict[str, Any]]:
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
        # シングルパートの場合もデコード
        body = msg.get_payload(decode=True).decode(
            msg.get_content_charset() or "utf-8", errors="replace"
        )

    # 日時をパース
    date_str = msg["Date"]
    # 日付文字列が存在する場合のみパースを試みる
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


def create_mail_db() -> None:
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

    # 保存
    emdb_path = emdb_data / "emdb.pqt"
    optimize_emdb(emdb, emdb_path)


def update_mail_db() -> None:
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
        logging.warning(
            f"既存のデータベースが見つかりません。空のDataFrameから開始します。"
        )
        emdb = pd.DataFrame()

    # 新規メールリストを読み込む
    if not new_ems_path.exists():
        logging.info(
            f"新規メールリスト '{new_ems_path}' が見つかりません。更新処理をスキップします。"
        )
        return

    with open(new_ems_path, "r", encoding="utf-8") as f:
        new_files = [line.strip() for line in f if line.strip()]

    if not new_files:
        logging.info(f"'{new_ems_path}' は空です。更新処理をスキップします。")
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
        logging.info(f"{len(records)} 件の新規レコードを追加します。")
        new_records = pd.DataFrame(records)
        emdb = pd.concat([emdb, new_records], ignore_index=True)

        # 処理済みのリストをクリア
        with open(new_ems_path, "w", encoding="utf-8") as f:
            f.write("")
        logging.info(f"'{new_ems_path}' をクリアしました。")

    # 変更があった場合のみ最適化と保存を実行
    optimize_emdb(emdb, emdb_path)


def optimize_emdb(emdb: pd.DataFrame, save_path: Path) -> None:
    """DataFrameを最適化して保存する"""
    if emdb.empty:
        logging.warning("DataFrameが空のため、保存処理をスキップします。")
        return

    # 重複を削除
    logging.info(f"最適化前: {len(emdb)} レコード")
    emdb = emdb.drop_duplicates(subset=["path_eml"])
    logging.info(f"重複削除後: {len(emdb)} レコード")

    # データ型を最適化してメモリ使用量を削減
    emdb["body"] = emdb["body"].astype("string[pyarrow]")

    # Parquet形式で保存
    logging.info(f"データベースを '{save_path}' に保存しています...")
    save_path.parent.mkdir(parents=True, exist_ok=True)
    emdb.to_parquet(save_path, engine="pyarrow", compression="snappy")
    logging.info("保存が完了しました。")


if __name__ == "__main__":
    # 新規データベース作成
    # emdb = create_mail_db()

    # 新規メール追加
    update_mail_db()
