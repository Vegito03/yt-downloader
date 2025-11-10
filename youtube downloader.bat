@echo off
echo Checking yt-dlp version...
yt-dlp --version

echo Attempting to update yt-dlp (if needed)...
pip install --upgrade yt-dlp

echo Running your Python server script...
python app.py

echo All done!
pause
