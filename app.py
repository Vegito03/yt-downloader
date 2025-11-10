# ============================
# app.py (Backend)
# ============================

from flask import Flask, request, jsonify, render_template, send_from_directory
from flask_cors import CORS
import yt_dlp
import os
import threading
import time
import re
import json

app = Flask(__name__, template_folder='templates')
CORS(app)

DOWNLOAD_DIR = "downloads"
if not os.path.exists(DOWNLOAD_DIR):
    os.makedirs(DOWNLOAD_DIR)

download_progress = {}
download_history = []

HISTORY_FILE = 'history.json'

def save_history():
    with open(HISTORY_FILE, 'w') as f:
        json.dump(download_history, f)

def load_history():
    global download_history
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, 'r') as f:
            download_history[:] = json.load(f)

load_history()

def get_formats(url):
    try:
        ydl_opts = {
            'dumpjson': True,
            'quiet': True,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            formats = info.get('formats', [])

        processed_formats = []
        for f in formats:
            if not f.get('url'):
                continue
            if f.get('ext') == 'mhtml' or f.get('protocol') == 'm3u8_native':
                continue
            if f.get('vcodec') == 'none':  # skip audio-only
                continue
            if 'storyboard' in f.get('format_note', '').lower():
                continue

            processed_formats.append({
                'format_id': f['format_id'],
                'ext': f['ext'],
                'resolution': f.get('resolution') or f.get('height', 'unknown'),
                'filesize': f.get('filesize', 'unknown'),
                'vcodec': f.get('vcodec', 'unknown'),
                'acodec': f.get('acodec', 'unknown')
            })
        return processed_formats
    except Exception as e:
        raise Exception(str(e))

def download_with_progress(url, format_string, download_id):
    def progress_hook(d):
        status = d.get('status')
        if status == 'downloading':
            percent_str = re.sub(r'\x1b\[[0-9;]*m', '', d.get('_percent_str', '0%')).strip('%')
            try:
                progress = float(percent_str)
            except:
                progress = 0.0

            download_progress[download_id] = {
                'status': 'downloading',
                'progress': progress,
                'speed': d.get('_speed_str', 'N/A'),
                'eta': d.get('_eta_str', 'N/A'),
                'message': f"Downloading: {progress:.1f}% ({d.get('_speed_str', '')})"
            }

        elif status == 'postprocessing':
            download_progress[download_id] = {
                'status': 'merging',
                'progress': 95.0,
                'message': 'Merging video and audio...'
            }

    download_progress[download_id] = {
        'status': 'starting',
        'progress': 0.0,
        'message': 'Initializing download...'
    }

    ydl_opts = {
        'format': format_string,
        'outtmpl': f'{DOWNLOAD_DIR}/%(title)s.%(ext)s',
        'progress_hooks': [progress_hook],
        'merge_output_format': 'mp4',
        'quiet': True,
        'no_color': True,
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
            info_dict = ydl.extract_info(url, download=False)
            download_progress[download_id] = {
                'status': 'completed',
                'progress': 100.0,
                'message': 'Download completed!'
            }
            download_history.append({
                'title': info_dict.get('title', 'Unknown'),
                'format': format_string,
                'timestamp': time.strftime('%Y-%m-%d %H:%M:%S'),
                'filename': os.path.basename(info_dict.get('_filename', 'unknown'))
            })
            save_history()
    except Exception as e:
        download_progress[download_id] = {
            'status': 'error',
            'message': f'Error: {str(e)}'
        }

@app.route('/')
def home():
    return render_template('index.html')

@app.route('/formats', methods=['POST'])
def get_video_formats():
    url = request.json.get('url')
    try:
        formats = get_formats(url)
        return jsonify({'formats': formats})
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/download', methods=['POST'])
def download_video():
    url = request.json.get('url')
    video_format_id = request.json.get('format_id')
    download_id = str(time.time())

    try:
        ydl_opts = {
            'dumpjson': True,
            'quiet': True,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            formats = info.get('formats', [])

        video_format = next(f for f in formats if f['format_id'] == video_format_id)
        video_ext = video_format.get('ext')

        preferred_audio = next((f for f in formats if f['format_id'] == '140' and f.get('url')), None)
        if not preferred_audio:
            container = 'm4a' if video_ext in ['mp4', 'm4a'] else 'webm'
            preferred_audio = next((f for f in formats if f.get('vcodec') == 'none' and f.get('acodec') != 'none' and f.get('ext') == container and f.get('url')), None)

        audio_format_id = preferred_audio['format_id'] if preferred_audio else 'bestaudio'
        full_format = f"{video_format_id}+{audio_format_id}"

    except Exception as e:
        print("Format pairing failed:", e)
        full_format = f"{video_format_id}+bestaudio"

    thread = threading.Thread(target=download_with_progress, args=(url, full_format, download_id))
    thread.start()

    return jsonify({'download_id': download_id})

@app.route('/progress/<download_id>')
def get_progress(download_id):
    return jsonify(download_progress.get(download_id, {'status': 'error', 'message': 'Download not found'}))

@app.route('/downloads/<path:filename>')
def download_file(filename):
    return send_from_directory(DOWNLOAD_DIR, filename)

@app.route('/history')
def get_history():
    return jsonify(download_history[::-1])

@app.route('/clear-history', methods=['DELETE'])
def clear_history():
    global download_history
    download_history = []
    save_history()
    return jsonify({'message': 'Download history cleared!'})

if __name__ == '__main__':
    app.run(debug=True, port=5000)
