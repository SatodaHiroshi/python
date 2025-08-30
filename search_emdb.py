import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime
import pandas as pd
import pyarrow.parquet as pq
import json
from pathlib import Path
import re
from typing import Dict, Any, List
import threading


def load_constants():
    """CONSTANTS.jsonから設定を読み込む"""
    current_dir = Path(__file__).parent
    with open(current_dir / "CONSTANTS.json", "r", encoding="utf-8") as f:
        return json.load(f)


class SearchGUI:
    def __init__(self, root):
        self.root = root
        self.df = None
        self.root.title("メールデータベース検索")
        self.constants = load_constants()

        # メインフレーム
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame = ttk.Frame(root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))

        # 検索条件フレーム
        search_frame = ttk.LabelFrame(main_frame, text="検索条件", padding="5")
        search_frame.grid(row=0, column=0, sticky=(tk.W, tk.E), pady=5)

        # 1. 送信日時
        self.date_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            search_frame, text="送信日時で絞り込み", variable=self.date_var
        ).grid(row=0, column=0, sticky=tk.W)

        date_frame = ttk.Frame(search_frame)
        date_frame.grid(row=1, column=0, sticky=tk.W, padx=20)

        self.date_from_entry = ttk.Entry(date_frame, width=12)
        self.date_from_entry.grid(row=0, column=0, padx=5)
        ttk.Label(date_frame, text="から").grid(row=0, column=1, padx=5)

        self.date_to_entry = ttk.Entry(date_frame, width=12)
        self.date_to_entry.grid(row=0, column=2, padx=5)
        ttk.Label(date_frame, text="まで").grid(row=0, column=3, padx=5)
        ttk.Label(date_frame, text="(YYYY-MM-DD形式)").grid(row=0, column=4, padx=5)

        # 2. 発信者
        self.sender_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            search_frame, text="発信者で絞り込み", variable=self.sender_var
        ).grid(row=2, column=0, sticky=tk.W)

        sender_frame = ttk.Frame(search_frame)
        sender_frame.grid(row=3, column=0, sticky=tk.W, padx=20)

        self.sender_entry = ttk.Entry(sender_frame, width=40)
        self.sender_entry.grid(row=0, column=0, sticky=tk.W)

        # 3. プロジェクト
        self.project_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            search_frame, text="プロジェクトで絞り込み", variable=self.project_var
        ).grid(row=4, column=0, sticky=tk.W)

        project_frame = ttk.Frame(search_frame)
        project_frame.grid(row=5, column=0, sticky=tk.W, padx=20)

        self.project_combo = ttk.Combobox(
            project_frame,
            values=list(self.constants["PROJECTS"].keys()),
            state="readonly",
        )
        self.project_combo.grid(row=0, column=0, sticky=tk.W)

        # 本文検索
        body_frame = ttk.Frame(search_frame)
        body_frame.grid(row=6, column=0, sticky=tk.W, pady=10)

        ttk.Label(body_frame, text="本文検索（正規表現可）:").grid(
            row=0, column=0, sticky=tk.W
        )
        self.body_entry = ttk.Entry(body_frame, width=40)
        self.body_entry.grid(row=0, column=1, padx=5)

        # 検索ボタン
        button_frame = ttk.Frame(main_frame)
        button_frame.grid(row=1, column=0, pady=10, sticky=tk.W)
        self.search_button = ttk.Button(
            button_frame, text="検索", command=self.start_search_thread
        )
        self.search_button.grid(row=0, column=0, padx=5)
        ttk.Button(button_frame, text="DB再読み込み", command=self.load_database).grid(
            row=0, column=1, padx=5
        )

        # 結果表示エリア
        result_frame = ttk.LabelFrame(main_frame, text="検索結果", padding="5")
        result_frame.grid(row=2, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        main_frame.columnconfigure(0, weight=1)
        main_frame.rowconfigure(2, weight=1)

        result_frame.columnconfigure(0, weight=1)
        result_frame.rowconfigure(0, weight=1)

        self.result_text = tk.Text(result_frame, wrap=tk.WORD, width=80, height=20)
        self.result_text.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))

        scrollbar = ttk.Scrollbar(
            result_frame, orient=tk.VERTICAL, command=self.result_text.yview
        )
        scrollbar.grid(row=0, column=1, sticky=(tk.N, tk.S))
        self.result_text["yscrollcommand"] = scrollbar.set

        # ステータスバー
        self.status_var = tk.StringVar()
        status_bar = ttk.Label(
            root, textvariable=self.status_var, anchor=tk.W, padding="2 5"
        )
        status_bar.grid(row=1, column=0, sticky=(tk.W, tk.E))

        # 初期データベース読み込み
        self.load_database()

    def load_database(self):
        """データベースをメモリに読み込む"""
        emdb_path = Path(self.constants["EMDB_DATA"]) / "emdb.pqt"
        self.status_var.set(f"データベース '{emdb_path.name}' を読み込み中...")
        self.root.update_idletasks()
        try:
            table = pq.read_table(str(emdb_path))
            self.df = table.to_pandas()
            # タイムゾーン情報がない場合はUTCとみなし、その後東京時間に変換
            if self.df["send_dt"].dt.tz is None:
                self.df["send_dt"] = self.df["send_dt"].dt.tz_localize("UTC")
            self.df["send_dt"] = self.df["send_dt"].dt.tz_convert("Asia/Tokyo")
            self.status_var.set(
                f"データベースの読み込み完了。{len(self.df)}件のレコード。"
            )
        except FileNotFoundError:
            self.df = None
            self.status_var.set("エラー: データベースファイルが見つかりません。")
            messagebox.showerror(
                "エラー", f"データベースファイルが見つかりません:\n{emdb_path}"
            )
        except Exception as e:
            self.df = None
            self.status_var.set(f"エラー: データベースの読み込みに失敗しました。")
            messagebox.showerror(
                "エラー", f"データベースの読み込みに失敗しました:\n{e}"
            )

    def start_search_thread(self):
        """検索処理を別スレッドで開始する"""
        if self.df is None:
            messagebox.showwarning("警告", "データベースが読み込まれていません。")
            return

        self.search_button.config(state=tk.DISABLED)
        self.status_var.set("検索中...")
        self.result_text.delete("1.0", tk.END)

        # 検索処理をスレッドで実行
        thread = threading.Thread(target=self.search, daemon=True)
        thread.start()

    def search(self):
        """検索処理の本体"""
        try:
            filtered_df = self.df.copy()

            # 1. 日付での絞り込み
            if self.date_var.get():
                date_from_str = self.date_from_entry.get()
                date_to_str = self.date_to_entry.get()
                if not date_from_str or not date_to_str:
                    self.root.after(
                        0,
                        lambda: messagebox.showerror(
                            "入力エラー", "開始日と終了日を入力してください。"
                        ),
                    )
                    return
                try:
                    date_from = pd.Timestamp(date_from_str, tz="Asia/Tokyo")
                    date_to = pd.Timestamp(date_to_str, tz="Asia/Tokyo") + pd.Timedelta(
                        days=1
                    )
                except ValueError:
                    self.root.after(
                        0,
                        lambda: messagebox.showerror(
                            "入力エラー",
                            "日付の形式が正しくありません。\nYYYY-MM-DD形式で入力してください。",
                        ),
                    )
                    return

                filtered_df = filtered_df[
                    (filtered_df["send_dt"] >= date_from)
                    & (filtered_df["send_dt"] < date_to)
                ]

            # 2. 発信者での絞り込み
            if self.sender_var.get() and self.sender_entry.get():
                sender_pattern = self.sender_entry.get()
                filtered_df = filtered_df[
                    filtered_df["sender"].str.contains(
                        sender_pattern, na=False, case=False, regex=True
                    )
                ]

            # 3. プロジェクトでの絞り込み
            if self.project_var.get() and self.project_combo.get():
                filtered_df = filtered_df[
                    filtered_df["project"] == self.project_combo.get()
                ]

            # 4. 本文検索
            target_string = self.body_entry.get()
            if target_string:
                # まず正規表現にマッチする行を高速に絞り込む
                matched_rows = filtered_df["body"].str.contains(
                    target_string, na=False, regex=True
                )
                filtered_df = filtered_df[matched_rows]

            # 結果の整形
            results_for_display, results_for_file = self._format_results(
                filtered_df, target_string
            )

            # ファイル出力
            if results_for_display:
                self._save_results_to_file(results_for_file, target_string)

            # GUIの更新 (メインスレッドで実行)
            self.root.after(0, self.update_gui_with_results, results_for_display)

        except Exception as e:
            self.root.after(
                0,
                lambda: messagebox.showerror(
                    "検索エラー", f"検索中にエラーが発生しました:\n{e}"
                ),
            )
        finally:
            # ボタンの状態を元に戻す
            self.root.after(0, lambda: self.search_button.config(state=tk.NORMAL))

    def _format_results(self, df: pd.DataFrame, pattern: str) -> (List[str], List[str]):
        """検索結果を整形する"""
        display_results = []
        file_results = []

        for _, row in df.iterrows():
            context_snippets = []
            if pattern and pd.notna(row["body"]):
                for match in re.finditer(pattern, row["body"], re.IGNORECASE):
                    start = max(0, match.start() - 30)
                    end = min(len(row["body"]), match.end() + 30)
                    context_snippets.append(f"...{row['body'][start:end]}...")

            context_str = (
                "\n".join(context_snippets)
                if context_snippets
                else "(本文にマッチなし)"
            )

            # 画面表示用
            display_result = (
                f"日時: {row['send_dt']:%Y-%m-%d %H:%M}\n発信者: {row['sender']}\nプロジェクト: {row['project']}\n本文抜粋:\n{context_str}\n"
                + "-" * 80
                + "\n"
            )
            display_results.append(display_result)

            # ファイル保存用 (全文)
            file_result = (
                f"日時: {row['send_dt']:%Y-%m-%d %H:%M}\n発信者: {row['sender']}\nプロジェクト: {row['project']}\nパス: {row['path_eml']}\n\n--- 本文 ---\n{row['body']}\n"
                + "=" * 80
                + "\n"
            )
            file_results.append(file_result)

        return display_results, file_results

    def _save_results_to_file(self, results: List[str], search_term: str):
        """検索結果をファイルに保存する"""
        now = datetime.now()
        output_filename = now.strftime("%y%m%d_%H%M_emdb.txt")
        output_path = Path(self.constants["EMDB_OUT"]) / output_filename
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with open(output_path, "w", encoding="utf-8") as f:
            f.write("■検索条件\n")
            if self.date_var.get():
                f.write(
                    f"  日付: {self.date_from_entry.get()} から {self.date_to_entry.get()}\n"
                )
            if self.sender_var.get():
                f.write(f"  発信者: {self.sender_entry.get()}\n")
            if self.project_var.get():
                f.write(f"  プロジェクト: {self.project_combo.get()}\n")
            f.write(f"  検索文字列: {search_term}\n")
            f.write("-" * 80 + "\n\n")
            f.writelines(results)
        self.status_var.set(
            f"検索完了: {len(results)}件ヒット。'{output_path.name}' に保存しました。"
        )

    def update_gui_with_results(self, results: List[str]):
        """GUIの表示を検索結果で更新する"""
        if results:
            for result in results:
                self.result_text.insert(tk.END, result)
            if not self.status_var.get().startswith("検索完了"):
                self.status_var.set(f"検索完了: {len(results)}件ヒットしました。")
        else:
            self.result_text.insert(tk.END, "検索結果が見つかりませんでした。")
            self.status_var.set("検索完了: 該当するメールはありませんでした。")


def main():
    root = tk.Tk()
    app = SearchGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
