"""Container and hosted-demo WSGI settings."""

import os

bind = f"0.0.0.0:{int(os.environ.get('PORT', '5000'))}"
workers = 2
threads = 4
accesslog = "-"
errorlog = "-"
