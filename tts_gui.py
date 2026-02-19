"""
医師・患者スクリプト → MP3 音声合成 GUI アプリケーション

Google Cloud Text-to-Speech を使い、
テキスト欄に貼り付けた会話スクリプトから1つのMP3を生成します。
"""

import io
import os
import re
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from pathlib import Path

from pydub import AudioSegment


# ──────────────────────────────────────────────
# スクリプト解析
# ──────────────────────────────────────────────

def parse_script_text(text: str) -> list[dict]:
    """テキストから話者とセリフのリストを返す"""
    lines: list[dict] = []
    pattern = re.compile(r"^(医師|患者)[：:]\s*(.+)$")

    for raw_line in text.splitlines():
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        match = pattern.match(raw_line)
        if match:
            speaker = match.group(1)
            text_content = match.group(2)
            lines.append({"speaker": speaker, "text": text_content})
        else:
            if lines:
                lines[-1]["text"] += raw_line

    return lines


# ──────────────────────────────────────────────
# Google Cloud TTS
# ──────────────────────────────────────────────

VOICE_CONFIG = {
    "医師": {
        "language_code": "ja-JP",
        "name": "ja-JP-Neural2-C",
    },
    "患者": {
        "language_code": "ja-JP",
        "name": "ja-JP-Neural2-B",
    },
}


def synthesize(text: str, voice_config: dict) -> AudioSegment:
    """Google Cloud TTS で音声合成"""
    from google.cloud import texttospeech

    client = texttospeech.TextToSpeechClient()

    synthesis_input = texttospeech.SynthesisInput(text=text)
    voice = texttospeech.VoiceSelectionParams(
        language_code=voice_config["language_code"],
        name=voice_config["name"],
    )
    audio_config = texttospeech.AudioConfig(
        audio_encoding=texttospeech.AudioEncoding.MP3,
        speaking_rate=0.95,
    )

    response = client.synthesize_speech(
        input=synthesis_input,
        voice=voice,
        audio_config=audio_config,
    )

    return AudioSegment.from_file(
        io.BytesIO(response.audio_content), format="mp3"
    )


def generate_audio(dialogue: list[dict], pause_ms: int,
                    progress_callback=None) -> AudioSegment:
    """全セリフを合成・結合する"""
    combined = AudioSegment.empty()
    silence = AudioSegment.silent(duration=pause_ms)
    total = len(dialogue)

    for i, line in enumerate(dialogue, 1):
        speaker = line["speaker"]
        text = line["text"]
        voice_cfg = VOICE_CONFIG.get(speaker, VOICE_CONFIG["医師"])

        if progress_callback:
            progress_callback(i, total, f"{speaker}: {text[:30]}...")

        segment = synthesize(text, voice_cfg)

        if len(combined) > 0:
            combined += silence
        combined += segment

    return combined


# ──────────────────────────────────────────────
# GUI
# ──────────────────────────────────────────────

class TTSApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("音声合成 - 医師・患者スクリプト")
        self.root.geometry("720x680")
        self.root.configure(bg="#1e1e2e")
        self.root.resizable(True, True)

        self.generating = False

        style = ttk.Style()
        style.theme_use("clam")

        # カラー設定
        bg = "#1e1e2e"
        fg = "#cdd6f4"
        accent = "#89b4fa"
        surface = "#313244"
        green = "#a6e3a1"
        red = "#f38ba8"

        style.configure("TFrame", background=bg)
        style.configure("TLabel", background=bg, foreground=fg,
                        font=("Yu Gothic UI", 10))
        style.configure("Header.TLabel", background=bg, foreground=accent,
                        font=("Yu Gothic UI", 14, "bold"))
        style.configure("Status.TLabel", background=bg, foreground="#a6adc8",
                        font=("Yu Gothic UI", 9))
        style.configure("TButton", font=("Yu Gothic UI", 10))
        style.configure("Generate.TButton", font=("Yu Gothic UI", 12, "bold"))

        # メインフレーム
        main_frame = ttk.Frame(root, padding=16)
        main_frame.pack(fill=tk.BOTH, expand=True)

        # ── ヘッダー ──
        ttk.Label(main_frame, text="🎙️ 音声合成ツール",
                  style="Header.TLabel").pack(anchor=tk.W, pady=(0, 12))

        # ── key.json 選択 ──
        key_frame = ttk.Frame(main_frame)
        key_frame.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(key_frame, text="認証キー (key.json):").pack(
            side=tk.LEFT, padx=(0, 8))

        self.key_path_var = tk.StringVar()
        self.key_entry = tk.Entry(
            key_frame, textvariable=self.key_path_var,
            font=("Consolas", 9), bg=surface, fg=fg,
            insertbackground=fg, relief=tk.FLAT, bd=4
        )
        self.key_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))

        browse_btn = tk.Button(
            key_frame, text="参照...", command=self.browse_key,
            bg=accent, fg="#1e1e2e", font=("Yu Gothic UI", 9, "bold"),
            relief=tk.FLAT, padx=12, pady=2, cursor="hand2"
        )
        browse_btn.pack(side=tk.RIGHT)

        # ── スクリプト入力エリア ──
        ttk.Label(main_frame, text="会話スクリプト:").pack(
            anchor=tk.W, pady=(8, 4))

        text_frame = tk.Frame(main_frame, bg=surface, bd=0)
        text_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

        self.text_area = tk.Text(
            text_frame, wrap=tk.WORD,
            font=("Yu Gothic UI", 10), bg=surface, fg=fg,
            insertbackground=fg, relief=tk.FLAT, bd=8,
            selectbackground=accent, selectforeground="#1e1e2e",
        )
        scrollbar = ttk.Scrollbar(text_frame, command=self.text_area.yview)
        self.text_area.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.text_area.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # デフォルトスクリプトを読み込む
        self._load_default_script()

        # ── 設定行 ──
        settings_frame = ttk.Frame(main_frame)
        settings_frame.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(settings_frame, text="セリフ間の無音 (ms):").pack(
            side=tk.LEFT, padx=(0, 4))

        self.pause_var = tk.StringVar(value="700")
        pause_entry = tk.Entry(
            settings_frame, textvariable=self.pause_var, width=6,
            font=("Consolas", 10), bg=surface, fg=fg,
            insertbackground=fg, relief=tk.FLAT, bd=4, justify=tk.CENTER
        )
        pause_entry.pack(side=tk.LEFT, padx=(0, 16))

        # 医師ボイス
        ttk.Label(settings_frame, text="医師:").pack(side=tk.LEFT, padx=(0, 4))
        self.doctor_voice_var = tk.StringVar(value="ja-JP-Neural2-C")
        doctor_combo = ttk.Combobox(
            settings_frame, textvariable=self.doctor_voice_var, width=18,
            values=[
                "ja-JP-Neural2-C", "ja-JP-Neural2-D",
                "ja-JP-Wavenet-C", "ja-JP-Wavenet-D",
                "ja-JP-Standard-C", "ja-JP-Standard-D",
            ],
            state="readonly"
        )
        doctor_combo.pack(side=tk.LEFT, padx=(0, 12))

        # 患者ボイス
        ttk.Label(settings_frame, text="患者:").pack(side=tk.LEFT, padx=(0, 4))
        self.patient_voice_var = tk.StringVar(value="ja-JP-Neural2-B")
        patient_combo = ttk.Combobox(
            settings_frame, textvariable=self.patient_voice_var, width=18,
            values=[
                "ja-JP-Neural2-B", "ja-JP-Neural2-C", "ja-JP-Neural2-D",
                "ja-JP-Wavenet-A", "ja-JP-Wavenet-B",
                "ja-JP-Standard-A", "ja-JP-Standard-B",
            ],
            state="readonly"
        )
        patient_combo.pack(side=tk.LEFT)

        # ── プログレスバー ──
        self.progress_var = tk.DoubleVar(value=0)
        self.progress_bar = ttk.Progressbar(
            main_frame, variable=self.progress_var,
            maximum=100, mode="determinate"
        )
        self.progress_bar.pack(fill=tk.X, pady=(0, 4))

        # ── ステータス ──
        self.status_var = tk.StringVar(value="準備完了")
        self.status_label = ttk.Label(
            main_frame, textvariable=self.status_var, style="Status.TLabel"
        )
        self.status_label.pack(anchor=tk.W, pady=(0, 8))

        # ── 生成ボタン ──
        self.generate_btn = tk.Button(
            main_frame, text="🔊 音声生成",
            command=self.start_generation,
            bg=green, fg="#1e1e2e",
            font=("Yu Gothic UI", 13, "bold"),
            relief=tk.FLAT, padx=24, pady=8,
            cursor="hand2", activebackground="#94e2d5",
        )
        self.generate_btn.pack(pady=(0, 4))

    def _load_default_script(self):
        """同じディレクトリの script.txt があれば読み込む"""
        script_path = Path(__file__).parent / "script.txt"
        if script_path.exists():
            with open(script_path, "r", encoding="utf-8") as f:
                self.text_area.insert(tk.END, f.read())

    def browse_key(self):
        """key.json ファイルを選択"""
        path = filedialog.askopenfilename(
            title="Google Cloud 認証キーを選択",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
        )
        if path:
            self.key_path_var.set(path)

    def start_generation(self):
        """音声生成を開始（別スレッドで実行）"""
        if self.generating:
            return

        # バリデーション
        key_path = self.key_path_var.get().strip()
        if not key_path:
            messagebox.showwarning("認証キー未指定",
                                   "key.json ファイルを選択してください。")
            return

        if not Path(key_path).exists():
            messagebox.showerror("ファイルが見つかりません",
                                 f"指定された認証キーが見つかりません:\n{key_path}")
            return

        script_text = self.text_area.get("1.0", tk.END).strip()
        if not script_text:
            messagebox.showwarning("スクリプト未入力",
                                   "会話スクリプトを入力してください。")
            return

        dialogue = parse_script_text(script_text)
        if not dialogue:
            messagebox.showwarning("解析エラー",
                                   "セリフが見つかりませんでした。\n"
                                   "「医師：」「患者：」で始まる行を入力してください。")
            return

        # 保存先を選択
        output_path = filedialog.asksaveasfilename(
            title="保存先を選択",
            defaultextension=".mp3",
            initialfile="dialogue_output.mp3",
            filetypes=[("MP3 files", "*.mp3"), ("All files", "*.*")]
        )
        if not output_path:
            return

        # 無音時間
        try:
            pause_ms = int(self.pause_var.get())
        except ValueError:
            pause_ms = 700

        # ボイス設定を更新
        VOICE_CONFIG["医師"]["name"] = self.doctor_voice_var.get()
        VOICE_CONFIG["患者"]["name"] = self.patient_voice_var.get()

        # 認証キーを環境変数にセット
        os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = key_path

        # UI 更新
        self.generating = True
        self.generate_btn.configure(state=tk.DISABLED, bg="#585b70")
        self.progress_var.set(0)
        self.status_var.set("音声生成中...")

        # 別スレッドで実行
        thread = threading.Thread(
            target=self._run_generation,
            args=(dialogue, pause_ms, output_path),
            daemon=True
        )
        thread.start()

    def _run_generation(self, dialogue, pause_ms, output_path):
        """バックグラウンドで音声を生成する"""
        try:
            def on_progress(current, total, msg):
                pct = (current / total) * 100
                self.root.after(0, lambda: self.progress_var.set(pct))
                self.root.after(0, lambda: self.status_var.set(
                    f"[{current}/{total}] {msg}"
                ))

            combined = generate_audio(dialogue, pause_ms, on_progress)

            # 保存
            combined.export(output_path, format="mp3", bitrate="192k")

            duration_sec = len(combined) / 1000
            minutes = int(duration_sec // 60)
            seconds = int(duration_sec % 60)
            size_kb = Path(output_path).stat().st_size / 1024

            self.root.after(0, lambda: self._on_complete(
                output_path, minutes, seconds, size_kb
            ))

        except Exception as e:
            self.root.after(0, lambda: self._on_error(str(e)))

    def _on_complete(self, output_path, minutes, seconds, size_kb):
        """生成完了"""
        self.generating = False
        self.generate_btn.configure(state=tk.NORMAL, bg="#a6e3a1")
        self.progress_var.set(100)
        self.status_var.set(
            f"✅ 完了 — {minutes}分{seconds}秒 / {size_kb:.1f} KB"
        )
        messagebox.showinfo(
            "完了",
            f"音声ファイルを生成しました！\n\n"
            f"📁 {output_path}\n"
            f"⏱️ {minutes}分{seconds}秒\n"
            f"📦 {size_kb:.1f} KB"
        )

    def _on_error(self, error_msg):
        """エラー処理"""
        self.generating = False
        self.generate_btn.configure(state=tk.NORMAL, bg="#a6e3a1")
        self.progress_var.set(0)
        self.status_var.set(f"❌ エラーが発生しました")
        messagebox.showerror("エラー", f"音声生成中にエラーが発生しました:\n\n{error_msg}")


def main():
    root = tk.Tk()
    app = TTSApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
