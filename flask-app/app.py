import os
from flask import Flask, jsonify, request

app = Flask(__name__)


@app.route("/")
def index():
    return jsonify({
        "message": "Hello from Flask behind Nginx!",
        "host": request.host,
        "forwarded_for": request.headers.get("X-Forwarded-For", "direct"),
        "real_ip": request.headers.get("X-Real-IP", "unknown"),
    })


@app.route("/health")
def health():
    return jsonify({"status": "healthy"}), 200


@app.route("/api/data")
def data():
    return jsonify({
        "service": "flask-app",
        "version": "1.0.0",
        "environment": os.getenv("FLASK_ENV", "production"),
        "items": ["item-1", "item-2", "item-3"],
    })


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
