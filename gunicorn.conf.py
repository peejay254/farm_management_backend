"""gunicorn -c gunicorn.conf.py run:app"""
import multiprocessing

bind = "127.0.0.1:8000"
workers = max(2, min(multiprocessing.cpu_count() * 2 + 1, 8))
timeout = 90                 # report exports
graceful_timeout = 30
max_requests = 2000          # recycle workers periodically
max_requests_jitter = 200
accesslog = "-"
errorlog = "-"
