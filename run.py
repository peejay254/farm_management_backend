import os
from app import create_app

app = create_app()

if __name__ == "__main__":
    # Development server only. In production use:  gunicorn -w 4 -b 0.0.0.0:8000 run:app
    app.run(host=os.getenv("FLASK_HOST", "127.0.0.1"), port=int(os.getenv("PORT", "5000")), debug=False)
