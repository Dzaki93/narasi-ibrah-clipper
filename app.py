from flask import Flask, render_template, request, send_from_directory, jsonify
import yt_dlp
import subprocess
import os
import uuid

app = Flask(__name__)
OUTPUT_DIR = "outputs"
os.makedirs(OUTPUT_DIR, exist_ok=True)

def download_youtube_video(url, job_id):
    output_path = os.path.join(OUTPUT_DIR, f"{job_id}_source.mp4")
    ydl_opts = {
        'format': 'ba[ext=m4a]+bv[height<=720][ext=mp4]/ba+bv[height<=720]/b[height<=720]/b',
        'outtmpl': output_path,
        'merge_output_format': 'mp4',
        'noplaylist': True,
        'retries': 10,
        'fragment_retries': 10,
        'socket_timeout': 30,
        'nocheckcertificate': True,
        'http_headers': {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        }
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([url])
    return output_path

def create_clip_with_watermark(source_path, start_sec, duration, output_path):
    # Format 9:16 (1080x1920) dengan background blur agar tidak ada orang yang terpotong
    vf_filter = (
        "[0:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20:5[bg];"
        "[0:v]scale=1080:1920:force_original_aspect_ratio=decrease[fg];"
        "[bg][fg]overlay=(W-w)/2:(H-h)/2,"
        "drawtext=text='NarasiIbrah':fontcolor=white@0.95:fontsize=48:"
        "x=(w-text_w)/2:y=220:shadowcolor=black@0.7:shadowx=2:shadowy=2"
    )
    cmd = [
        "ffmpeg", "-y",
        "-ss", str(start_sec),
        "-i", source_path,
        "-t", str(duration),
        "-filter_complex", vf_filter,
        "-c:v", "libx264", "-preset", "fast", "-crf", "22",
        "-c:a", "aac", "-b:a", "192k",
        output_path
    ]
    subprocess.run(cmd, check=True)

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/process", methods=["POST"])
def process_video():
    data = request.json
    url = data.get("url", "").strip()
    clip_count = int(data.get("clip_count", 3))
    
    if not url:
        return jsonify({"error": "Masukkan link YouTube yang valid terlebih dahulu."}), 400

    job_id = str(uuid.uuid4())[:6]
    try:
        source_path = download_youtube_video(url, job_id)
        
        probe_cmd = [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", source_path
        ]
        total_duration = float(subprocess.check_output(probe_cmd).decode().strip())
        
        clip_duration = 60
        if total_duration < clip_duration:
            return jsonify({"error": "Durasi video YouTube kurang dari 60 detik."}), 400

        # Bagi titik potong secara merata di sepanjang durasi podcast
        usable_duration = total_duration - clip_duration
        step = usable_duration / max(1, clip_count)
        
        results = []
        for i in range(clip_count):
            start_time = int(i * step)
            out_name = f"NarasiIbrah_{job_id}_part{i+1}.mp4"
            out_path = os.path.join(OUTPUT_DIR, out_name)
            create_clip_with_watermark(source_path, start_time, clip_duration, out_path)
            results.append({
                "name": out_name,
                "url": f"/download/{out_name}",
                "start": f"{start_time // 60:02d}:{start_time % 60:02d}"
            })

        return jsonify({"status": "success", "clips": results})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/download/<filename>")
def download_file(filename):
    return send_from_directory(OUTPUT_DIR, filename, as_attachment=True)

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)
