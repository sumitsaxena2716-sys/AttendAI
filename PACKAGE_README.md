# AttendAI Backend Package

This archive contains the Flask application, Python modules, database schema and migrations, tests, and developer tools. It intentionally does not contain the frontend templates/ or static/ directories; those are supplied in the separate AttendAI Frontend ZIP.

## Combine the packages

Extract both ZIPs into the same project root. The final root must contain app.py, config.py, modules/, database/, tests/, templates/, and static/. Do not extract the Frontend ZIP inside a backend subfolder.

See README.md and INSTALL.txt for environment setup, migration guidance, tests, and runtime limitations. The .env.example file contains placeholders only. Copy it to .env and set local secrets; never distribute .env.
