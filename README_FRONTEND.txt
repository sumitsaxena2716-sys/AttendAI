AttendAI Frontend Package

Contents:
- templates/: Flask/Jinja2 HTML templates (admin, student, teacher, shared pages)
- static/css/: stylesheets
- static/js/: browser-side JavaScript
- static/images/: image assets (currently favicon.svg)

Important integration note:
This frontend is designed to run inside the AttendAI Flask application.
Keep the original folder names and paths exactly as provided:
  templates/
  static/
Do not rename these folders to assets/ or move their contents.
The Flask backend renders templates and serves files from static/.

No separate assets/ folder exists in the supplied project, and none has been added.
