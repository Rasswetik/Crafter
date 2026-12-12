"""Render-compatible listener and one-process SQLite/Portal rate limiter."""
import os
bind = os.getenv('BIND_HOST', '0.0.0.0') + ':' + os.getenv('PORT', '10000')
workers = 1
threads = 12
timeout = 120
accesslog = '-'
errorlog = '-'
access_log_format = '%(h)s "%(r)s" %(s)s %(b)s %(L)ss "%(a)s"'
