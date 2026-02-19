"""
医師・患者スクリプト → MP3 音声合成プログラム

診察スクリプトを話者ごとに異なるボイスで読み上げ、
1つのMP3ファイルとして出力するスクリプトです。

エンジン: Google Cloud Text-to-Speech

使い方:
  python generate_dialogue.py
  python generate_dialogue.py --output my_output.mp3   # 出力ファイル名を指定
  python generate_dialogue.py --pause 1000             # セリフ間の無音を 1000ms に変更

前提条件:
  - pip install google-cloud-texttospeech pydub
  - ffmpeg がシステムにインストールされていること
  - GOOGLE_APPLICATION_CREDENTIALS を設定 (またはデフォルト認証)
"""

import argparse
import io
import re
import sys
from pathlib import Path

from pydub import AudioSegment


# ──────────────────────────────────────────────
# スクリプト解析
# ──────────────────────────────────────────────

def parse_script(script_path: str) -> list[dict]:
    """
    テキストファイルを読み込み、話者とセリフのリストを返す。

    期待するフォーマット:
        医師： セリフ
        患者： セリフ

    Returns:
        [{"speaker": "医師", "text": "..."}, ...]
    """
    lines: list[dict] = []
    pattern = re.compile(r"^(医師|患者)[：:]\s*(.+)$")

    with open(script_path, "r", encoding="utf-8") as f:
        for raw_line in f:
            raw_line = raw_line.strip()
            if not raw_line:
                continue
            match = pattern.match(raw_line)
            if match:
                speaker = match.group(1)
                text = match.group(2)
                lines.append({"speaker": speaker, "text": text})
            else:
                # 前のセリフの続き（改行されたテキスト）と見なす
                if lines:
                    lines[-1]["text"] += raw_line

    return lines


# ──────────────────────────────────────────────
# Google Cloud TTS
# ──────────────────────────────────────────────

# ボイス設定
# 利用可能な日本語ボイス一覧:
#   ja-JP-Neural2-B (女性), ja-JP-Neural2-C (男性), ja-JP-Neural2-D (男性)
#   ja-JP-Wavenet-A (女性), ja-JP-Wavenet-B (女性), ja-JP-Wavenet-C (男性), ja-JP-Wavenet-D (男性)
#   ja-JP-Standard-A (女性), ja-JP-Standard-B (女性), ja-JP-Standard-C (男性), ja-JP-Standard-D (男性)
VOICE_CONFIG = {
    "医師": {
        "language_code": "ja-JP",
        "name": "ja-JP-Neural2-C",  # 男性ボイス（落ち着いたトーン）
    },
    "患者": {
        "language_code": "ja-JP",
        "name": "ja-JP-Neural2-B",  # 女性ボイス（柔らかい声色）
    },
}


def synthesize(text: str, voice_config: dict) -> AudioSegment:
    """Google Cloud TTS で音声を合成し AudioSegment として返す"""
    from google.cloud import texttospeech

    client = texttospeech.TextToSpeechClient()

    synthesis_input = texttospeech.SynthesisInput(text=text)
    voice = texttospeech.VoiceSelectionParams(
        language_code=voice_config["language_code"],
        name=voice_config["name"],
    )
    audio_config = texttospeech.AudioConfig(
        audio_encoding=texttospeech.AudioEncoding.MP3,
        speaking_rate=0.95,  # 少しゆっくりめ
    )

    response = client.synthesize_speech(
        input=synthesis_input,
        voice=voice,
        audio_config=audio_config,
    )

    return AudioSegment.from_file(
        io.BytesIO(response.audio_content), format="mp3"
    )


def generate_audio(dialogue: list[dict], pause_ms: int) -> AudioSegment:
    """全セリフを合成・結合する"""
    combined = AudioSegment.empty()
    silence = AudioSegment.silent(duration=pause_ms)
    total = len(dialogue)

    for i, line in enumerate(dialogue, 1):
        speaker = line["speaker"]
        text = line["text"]
        voice_cfg = VOICE_CONFIG.get(speaker, VOICE_CONFIG["医師"])

        print(f"  [{i}/{total}] {speaker} ({voice_cfg['name']}): {text[:40]}...")
        segment = synthesize(text, voice_cfg)

        if len(combined) > 0:
            combined += silence
        combined += segment

    return combined


# ──────────────────────────────────────────────
# メイン処理
# ──────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="医師・患者の診察スクリプトを音声ファイル(MP3)に変換します"
    )
    parser.add_argument(
        "--script",
        type=str,
        default="script.txt",
        help="入力スクリプトファイル (デフォルト: script.txt)",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="dialogue_output.mp3",
        help="出力 MP3 ファイル名 (デフォルト: dialogue_output.mp3)",
    )
    parser.add_argument(
        "--pause",
        type=int,
        default=700,
        help="セリフ間の無音時間 (ミリ秒, デフォルト: 700)",
    )

    args = parser.parse_args()

    # スクリプト読み込み
    script_path = Path(args.script)
    if not script_path.exists():
        print(f"エラー: スクリプトファイルが見つかりません: {script_path}")
        sys.exit(1)

    print(f"📄 スクリプト読み込み: {script_path}")
    dialogue = parse_script(str(script_path))
    print(f"   → {len(dialogue)} 行のセリフを検出\n")

    if not dialogue:
        print("エラー: セリフが見つかりませんでした。フォーマットを確認してください。")
        sys.exit(1)

    # 音声合成
    print(f"🎙️  エンジン: Google Cloud Text-to-Speech")
    print(f"⏸️  セリフ間の無音: {args.pause}ms\n")

    combined_audio = generate_audio(dialogue, args.pause)

    # MP3 出力
    output_path = Path(args.output)
    combined_audio.export(str(output_path), format="mp3", bitrate="192k")

    duration_sec = len(combined_audio) / 1000
    minutes = int(duration_sec // 60)
    seconds = int(duration_sec % 60)

    print(f"\n✅ 完了!")
    print(f"   📁 出力ファイル: {output_path}")
    print(f"   ⏱️  再生時間: {minutes}分{seconds}秒")
    print(f"   📦 ファイルサイズ: {output_path.stat().st_size / 1024:.1f} KB")


if __name__ == "__main__":
    main()
